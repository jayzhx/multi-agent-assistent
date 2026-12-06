import asyncio
import copy
import unittest
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient


SERVICE = "backend.app.services.travel_planning"
ROUTER = "backend.app.api.travel_planning"
REQUEST = {"origin": "广州", "destination": "深圳", "days": 1, "traveler_count": 2, "budget": 1000}
CANDIDATES = [
    {"id": "P1", "name": "莲花山公园", "address": "红荔路", "city": "深圳市", "location": [114.05, 22.55]},
    {"id": "P2", "name": "深圳博物馆", "address": "市民中心", "city": "深圳市", "location": [114.06, 22.54]},
]
DRAFT = {
    "title": "深圳城市漫游", "summary": "公园与人文体验。", "transport": "建议乘坐城际列车，车次和价格需按实际日期查询。",
    "transport_options": [
        {"mode": "high_speed_rail", "recommended": True, "advice": "建议查询广州南到深圳北的高铁，按出发日期核实车次。"},
        {"mode": "flight", "recommended": False, "advice": "两地较近，通常优先考虑轨道交通；航班与中转可行性需按日期查询。"},
    ],
    "days": [{"day": 1, "title": "公园与博物馆", "stops": [
        {"poi_id": "P1", "visit_minutes": 90, "note": "登高看城市。"},
        {"poi_id": "P2", "visit_minutes": 120, "note": "了解深圳历史。"},
    ], "dining": "在市民中心附近用餐。", "lodging": "当天往返，无需住宿。"}],
    "budget": {"intercity": 200, "local_transport": 40, "lodging": 0, "dining": 150, "tickets": 0, "reserve": 100},
    "tips": ["开放安排以景区公告为准。"],
}
ROUTE = {"id": "transit-1", "label": "公交方案", "distance": 1500, "duration": 900,
         "cost": 2, "walking_distance": 100, "transfer_count": 0, "steps": [], "segments": []}


def require_user(request: Request):
    if request.cookies.get("auth_token") != "test-login":
        raise HTTPException(401)


class TravelPlanningTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(SERVICE), "旅行推荐服务尚未实现")
        self.assertIsNotNone(find_spec(ROUTER), "旅行推荐路由尚未实现")
        from backend.app.api.travel_planning import create_router
        from backend.app.services.travel_planning import _candidate_places
        self.candidate_lookup = _candidate_places
        app = FastAPI()
        app.include_router(create_router(require_user))
        self.client = TestClient(app, cookies={"auth_token": "test-login"})
        self.addCleanup(self.client.close)
        self.mocks = {}
        for name, value in {
            "available_knowledge_cities": [" 深圳市 ", "深圳", "广州", "", "广州"],
            "search_chunks": [{"content": "莲花山公园和深圳博物馆适合城市观光。", "document_name": "深圳攻略"}],
            "get_settings": SimpleNamespace(AMAP_API_KEY="test-server-key"),
        }.items():
            mock = patch(f"{SERVICE}.{name}", return_value=value)
            self.mocks[name] = mock.start()
            self.addCleanup(mock.stop)
        for name, value in {
            "_candidate_places": CANDIDATES,
            "_generate_draft": DRAFT,
            "plan_route": {"mode": "transit", "origin": CANDIDATES[0], "destination": CANDIDATES[1], "routes": [ROUTE]},
        }.items():
            mock = patch(f"{SERVICE}.{name}", new_callable=AsyncMock, return_value=value)
            self.mocks[name] = mock.start()
            self.addCleanup(mock.stop)

    def post(self, **changes):
        return self.client.post("/travel-planning/plans", json={**REQUEST, **changes})

    def test_authentication_required(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/travel-planning/cities").status_code, 401)
        self.assertEqual(self.post().status_code, 401)
        self.mocks["_generate_draft"].assert_not_called()

    def test_cities_are_normalized_and_deduplicated_from_knowledge(self):
        response = self.client.get("/travel-planning/cities")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"cities": ["广州", "深圳"]})
        self.mocks["available_knowledge_cities"].return_value = []
        self.assertEqual(self.client.get("/travel-planning/cities").json(), {"cities": []})

    def test_unsupported_cities_and_invalid_fields_are_rejected_before_generation(self):
        for changes in ({"origin": "  "}, {"destination": "上海"}, {"days": 0}, {"days": 15},
                        {"days": 1.5}, {"traveler_count": 0}, {"traveler_count": 100},
                        {"budget": 0}, {"budget": -1}, {"extra": "禁止额外字段"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.post(**changes).status_code, 422)
        self.mocks["_generate_draft"].assert_not_called()

    def test_origin_can_be_any_city_and_only_destination_is_knowledge_scoped(self):
        response = self.post(origin="长沙")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["request"]["origin"], "长沙")
        self.assertEqual({option["mode"] for option in response.json()["transport_options"]}, {"flight", "high_speed_rail"})
        self.assertEqual({call.kwargs["city"] for call in self.mocks["search_chunks"].call_args_list}, {"深圳", "深圳市"})

    def test_transport_options_are_structured_and_include_both_modes(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json().get("transport_options"), DRAFT["transport_options"])

    def test_plan_contains_verified_places_routes_and_server_calculated_budget(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["request"], REQUEST)
        self.assertEqual(data["days"][0]["stops"][0]["place"], CANDIDATES[0])
        self.assertEqual(data["days"][0]["legs"][0]["route"], ROUTE)
        self.assertEqual(data["budget"]["total"], 490)
        self.assertEqual(data["budget"]["per_person"], 245)
        self.assertEqual(data["budget"]["over_budget"], 0)
        self.assertIn("估算", " ".join(data["tips"]))
        self.assertNotIn("test-server-key", response.text)

    def test_over_budget_difference_is_reported(self):
        response = self.post(budget=100)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["budget"]["over_budget"], 390)
        self.assertTrue(any("减少" in tip or "调整" in tip for tip in response.json()["tips"]))

    def test_model_invalid_structure_day_count_and_invented_pois_retry_only_once(self):
        for mutate in (
            lambda draft: draft.update(days=[]),
            lambda draft: draft["days"][0]["stops"][0].update(poi_id="INVENTED"),
            lambda draft: draft["budget"].update(dining=-1),
        ):
            draft = copy.deepcopy(DRAFT)
            mutate(draft)
            self.mocks["_generate_draft"].reset_mock()
            self.mocks["_generate_draft"].return_value = draft
            response = self.post()
            self.assertEqual(response.status_code, 502, response.text)
            self.assertEqual(self.mocks["_generate_draft"].await_count, 2)

    def test_retry_can_recover_from_invalid_output(self):
        self.mocks["_generate_draft"].side_effect = [{"title": "不完整结果"}, DRAFT]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.mocks["_generate_draft"].await_count, 2)

    def test_partial_route_failure_keeps_readable_plan(self):
        from backend.app.integrations.amap import AmapError
        self.mocks["plan_route"].side_effect = AmapError(504, "高德超时")
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        leg = response.json()["days"][0]["legs"][0]
        self.assertIsNone(leg["route"])
        self.assertEqual(leg["status"], "unavailable")
        self.assertIn("路线暂不可用", leg["message"])

    def test_no_candidates_or_knowledge_does_not_call_model(self):
        self.mocks["_candidate_places"].return_value = []
        self.assertEqual(self.post().status_code, 422)
        self.mocks["_candidate_places"].return_value = CANDIDATES
        self.mocks["search_chunks"].return_value = []
        self.assertEqual(self.post().status_code, 422)
        self.mocks["_generate_draft"].assert_not_called()

    def test_candidate_lookup_filters_cross_city_and_invalid_places(self):
        # 保留真实函数，仅替换外部的高德调用。
        with patch(f"{SERVICE}._resolve_place", new_callable=AsyncMock) as resolve, \
                patch(f"{SERVICE}.call_tool", new_callable=AsyncMock) as call:
            call.return_value = {"pois": [{"id": "P1"}, {"id": "P1"}, {"id": "P2"}, {"id": "P3"}]}
            resolve.side_effect = [CANDIDATES[0], {**CANDIDATES[1], "city": "广州市"}, ValueError("无效坐标")]
            places = asyncio.run(self.candidate_lookup("test-key", "深圳", 1))
            self.assertEqual(places, [CANDIDATES[0]])

    def test_recommendation_has_own_output_budget_without_changing_chat_settings(self):
        from backend.app.services.travel_planning import _configured_model
        resource = {"enabled": True, "model_id": "test-model", "model": "configured-model", "base_url": "https://example.invalid/v1"}
        with patch("backend.app.admin.storage.get_resource", return_value=resource), \
                patch("langchain_openai.ChatOpenAI") as model, \
                patch(f"{SERVICE}.get_settings", return_value=SimpleNamespace(MAX_TOKENS=1000)):
            _configured_model(3)
            self.assertGreaterEqual(model.call_args.kwargs["max_tokens"], 3000)
            self.assertEqual(model.call_args.kwargs["model"], "configured-model")

    def test_fourteen_days_keep_order_and_reuse_identical_route_queries(self):
        draft = copy.deepcopy(DRAFT)
        draft["days"] = [{**copy.deepcopy(DRAFT["days"][0]), "day": index + 1} for index in range(14)]
        draft["budget"]["lodging"] = 2600
        self.mocks["_generate_draft"].return_value = draft
        response = self.post(days=14, budget=10000)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([day["day"] for day in response.json()["days"]], list(range(1, 15)))
        self.assertEqual(self.mocks["plan_route"].await_count, 1)
        self.assertEqual(response.json()["budget"]["total"], 3090)

    def test_empty_and_timed_out_routes_are_unavailable_without_losing_stops(self):
        for result in ({"routes": []}, TimeoutError()):
            if isinstance(result, Exception):
                self.mocks["plan_route"].side_effect = result
            else:
                self.mocks["plan_route"].return_value = result
            response = self.post()
            self.assertEqual(response.status_code, 200, response.text)
            day = response.json()["days"][0]
            self.assertEqual(len(day["stops"]), 2)
            self.assertEqual(day["legs"][0]["status"], "unavailable")

    def test_knowledge_queries_are_scoped_to_destination_aliases(self):
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual({call.kwargs["city"] for call in self.mocks["search_chunks"].call_args_list}, {"深圳", "深圳市"})


if __name__ == "__main__":
    unittest.main()
