import copy
import json
import unittest
from uuid import uuid4
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend.app.core.auth_manager import create_auth_token, create_user, get_user_from_token
from backend.app.db.database import get_connection
from backend.app.tests.test_travel_planning import CANDIDATES, DRAFT, REQUEST, ROUTE


PLAN = {
    "request": REQUEST,
    "title": DRAFT["title"], "summary": DRAFT["summary"], "transport": DRAFT["transport"],
    "transport_options": DRAFT["transport_options"],
    "days": [{"day": 1, "title": "公园与博物馆", "dining": "市民中心附近用餐。", "lodging": "当天往返。",
              "stops": [{"place": CANDIDATES[0], "visit_minutes": 90, "note": "登高看城市。"},
                        {"place": CANDIDATES[1], "visit_minutes": 120, "note": "了解深圳历史。"}],
              "legs": [{"origin": CANDIDATES[0], "destination": CANDIDATES[1], "mode": "transit",
                        "status": "ready", "route": ROUTE, "message": ""}]}],
    "budget": {**DRAFT["budget"], "total": 490, "per_person": 245, "over_budget": 0},
    "tips": DRAFT["tips"], "sources": ["深圳攻略"],
}


def require_user(request: Request):
    # 使用真实签名 Cookie 和账号查询，避免导入主应用触发无关初始化。
    user = get_user_from_token(request.cookies.get("auth_token"))
    if user is None:
        raise HTTPException(401, "请先登录。")
    return user


class SavedTravelPlanTests(unittest.TestCase):
    def setUp(self):
        from backend.app.api.travel_planning import create_router
        self.users = []
        self.addCleanup(self.cleanup_users)
        for label in ("owner", "other"):
            self.users.append(create_user(f"saved-plan-{label}-{uuid4().hex}", "saved-plan-password"))
        app = FastAPI()
        app.include_router(create_router(require_user))
        self.client = TestClient(app, cookies={"auth_token": create_auth_token(self.users[0]["id"])})
        self.other_client = TestClient(app, cookies={"auth_token": create_auth_token(self.users[1]["id"])})
        self.addCleanup(self.client.close)
        self.addCleanup(self.other_client.close)

    def cleanup_users(self):
        if self.users:
            with get_connection() as connection:
                connection.execute("DELETE FROM travel.users WHERE id = ANY(%s)",
                                   ([user["id"] for user in self.users],))

    def save(self, plan=None, save_key=None, client=None):
        return (client or self.client).post("/travel-planning/saved-plans", json={
            "save_key": save_key or str(uuid4()), "plan": plan if plan is not None else copy.deepcopy(PLAN),
        })

    def saved(self, **kwargs):
        response = self.save(**kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_generation_does_not_create_saved_plan(self):
        with patch("backend.app.api.travel_planning.generate_plan", new_callable=AsyncMock, return_value=PLAN):
            generated = self.client.post("/travel-planning/plans", json=REQUEST)
        self.assertEqual(generated.status_code, 200, generated.text)
        response = self.client.get("/travel-planning/saved-plans")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"plans": [], "pagination": {"page": 1, "page_size": 10, "total": 0}})

    def test_save_keeps_complete_snapshot_and_projects_list_metadata(self):
        plan = copy.deepcopy(PLAN)
        plan["days"][0]["legs"][0]["route"]["segments"] = [
            {"type": "transit", "path": [[114.05, 22.55], [114.06, 22.54]]},
        ]
        plan["days"][0]["legs"][0]["route"]["steps"] = [{
            "instruction": "乘坐公交", "distance": 1500, "duration": None,
            "type": "transit", "line_name": "测试线路", "stops": 1,
        }]
        plan["days"][0]["stops"][0]["place"]["verified_source"] = {"provider": "amap"}
        plan["sources"].append("公共交通参考")
        saved = self.saved(plan=plan)
        self.assertEqual(saved["plan"], plan)
        self.assertIsInstance(saved["id"], int)
        self.assertTrue(saved["created_time"])
        detail = self.client.get(f"/travel-planning/saved-plans/{saved['id']}")
        self.assertEqual(detail.json(), saved)
        result = self.client.get("/travel-planning/saved-plans").json()
        self.assertEqual(result["plans"], [{
            "id": saved["id"], "title": "深圳城市漫游", "origin": "广州", "destination": "深圳",
            "days": 1, "traveler_count": 2, "total": 490, "created_time": saved["created_time"],
        }])
        self.assertIsInstance(result["plans"][0]["total"], (int, float))
        self.assertEqual(result["pagination"], {"page": 1, "page_size": 10, "total": 1})

    def test_repeated_save_is_idempotent(self):
        key = str(uuid4())
        first = self.saved(save_key=key)
        self.assertEqual(self.saved(save_key=key), first)
        with get_connection() as connection:
            count = connection.execute("SELECT count(*) FROM travel.saved_travel_plans WHERE user_id=%s",
                                       (self.users[0]["id"],)).fetchone()[0]
        self.assertEqual(count, 1)

    def test_reused_key_cannot_overwrite_snapshot(self):
        key = str(uuid4())
        first = self.saved(save_key=key)
        changed = copy.deepcopy(PLAN)
        changed["title"] = "重新生成的新方案"
        response = self.save(plan=changed, save_key=key)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.client.get(f"/travel-planning/saved-plans/{first['id']}").json(), first)
        self.assertEqual(self.client.get("/travel-planning/saved-plans").json()["pagination"]["total"], 1)

    def test_new_key_keeps_old_snapshot_unchanged(self):
        first = self.saved()
        changed = copy.deepcopy(PLAN)
        changed["title"] = "重新生成的新方案"
        second = self.saved(plan=changed)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.client.get(f"/travel-planning/saved-plans/{first['id']}").json(), first)

    def test_other_users_are_isolated_and_may_use_same_key(self):
        key = str(uuid4())
        first = self.saved(save_key=key)
        self.assertEqual(self.other_client.get("/travel-planning/saved-plans").json()["plans"], [])
        response = self.other_client.get(f"/travel-planning/saved-plans/{first['id']}")
        self.assertEqual(response.status_code, 404, response.text)
        second = self.saved(save_key=key, client=self.other_client)
        self.assertNotEqual(first["id"], second["id"])
        own_list = self.client.get("/travel-planning/saved-plans").json()["plans"]
        self.assertEqual([plan["id"] for plan in own_list], [first["id"]])

    def test_saved_endpoints_require_real_login(self):
        self.client.cookies.clear()
        for method, path, payload in (
            ("post", "/travel-planning/saved-plans", {"save_key": str(uuid4()), "plan": PLAN}),
            ("get", "/travel-planning/saved-plans", None),
            ("get", "/travel-planning/saved-plans/1", None),
        ):
            response = self.client.request(method, path, json=payload)
            self.assertEqual(response.status_code, 401, response.text)

    def test_payload_cannot_select_another_owner(self):
        response = self.client.post("/travel-planning/saved-plans", json={
            "save_key": str(uuid4()), "plan": PLAN, "user_id": self.users[1]["id"],
        })
        self.assertEqual(response.status_code, 422, response.text)

    def test_malformed_snapshots_are_rejected_without_insert(self):
        mutations = [
            lambda plan: plan.clear(),
            lambda plan: plan.update(title="   "),
            lambda plan: plan.update(days=[]),
            lambda plan: plan["request"].update(days=2),
            lambda plan: plan["budget"].update(total=-1),
            lambda plan: plan["budget"].update(total="not-a-number"),
            lambda plan: plan["days"][0]["stops"][0]["place"].update(location=[190, 23]),
            lambda plan: plan["days"][0]["legs"][0].update(route={}),
            lambda plan: plan["days"][0]["legs"][0].update(route=None),
            lambda plan: plan["days"][0]["legs"][0]["route"].update(steps=[{}]),
        ]
        for mutate in mutations:
            plan = copy.deepcopy(PLAN)
            mutate(plan)
            response = self.save(plan=plan)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.client.get("/travel-planning/saved-plans").json()["plans"], [])

    def test_nonfinite_numbers_anywhere_in_snapshot_are_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            plan = copy.deepcopy(PLAN)
            plan["days"][0]["stops"][0]["place"]["provider_metadata"] = {"value": value}
            response = self.client.post("/travel-planning/saved-plans", content=json.dumps({
                "save_key": str(uuid4()), "plan": plan,
            }), headers={"content-type": "application/json"})
            self.assertEqual(response.status_code, 422, response.text)

    def test_unavailable_routes_are_saved_without_losing_stops(self):
        plan = copy.deepcopy(PLAN)
        plan["days"][0]["legs"][0].update(status="unavailable", route=None, message="路线暂不可用。")
        self.assertEqual(self.saved(plan=plan)["plan"], plan)

    def test_pagination_orders_newest_first_and_reports_total(self):
        first = self.saved()
        second = self.saved()
        response = self.client.get("/travel-planning/saved-plans?page=2&page_size=1")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([plan["id"] for plan in response.json()["plans"]], [first["id"]])
        self.assertEqual(response.json()["pagination"], {"page": 2, "page_size": 1, "total": 2})
        newest = self.client.get("/travel-planning/saved-plans?page_size=1").json()["plans"]
        self.assertEqual([plan["id"] for plan in newest], [second["id"]])
        self.assertEqual(self.client.get("/travel-planning/saved-plans?page=3&page_size=1").json()["plans"], [])

    def test_invalid_keys_pagination_and_missing_detail_are_rejected(self):
        response = self.client.post("/travel-planning/saved-plans", json={"save_key": "invalid", "plan": PLAN})
        self.assertEqual(response.status_code, 422, response.text)
        for query in ("page=0", "page_size=0", "page_size=101"):
            self.assertEqual(self.client.get(f"/travel-planning/saved-plans?{query}").status_code, 422)
        self.assertEqual(self.client.get("/travel-planning/saved-plans/9223372036854775807").status_code, 404)


if __name__ == "__main__":
    unittest.main()
