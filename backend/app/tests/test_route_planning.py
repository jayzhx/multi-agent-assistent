import asyncio
import json
import unittest
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient


ROUTER = "backend.app.api.route_planning"
CONFIG = SimpleNamespace(
    AMAP_API_KEY="server-key",
    AMAP_JS_API_KEY="public-key",
    AMAP_SECURITY_JS_CODE="private-js-code",
)
ORIGIN = {"id": "POI1", "name": "起点", "address": [], "city": [], "location": "120.1,30.1"}
DESTINATION = {"id": "POI2", "name": "终点", "address": "终点路", "city": "杭州市", "location": "120.3,30.3"}
PATH = "120.1,30.1;120.2,30.2"
PATH_END = "120.2,30.2;120.3,30.3"
STEP = {"instruction": "沿道路直行", "distance": "320", "duration": "160", "polyline": PATH}


def tool_result(payload):
    return {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False}


def require_user(request: Request):
    if request.cookies.get("auth_token") != "test-login":
        raise HTTPException(status_code=401)


class RoutePlanningTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(ROUTER), "路线规划路由尚未实现")
        from backend.app.api.route_planning import create_router

        app = FastAPI()
        app.include_router(create_router(require_user))
        self.client = TestClient(app, cookies={"auth_token": "test-login"})
        self.addCleanup(self.client.close)
        settings = patch(f"{ROUTER}.get_settings", return_value=CONFIG)
        settings.start()
        self.addCleanup(settings.stop)

    def post_route(self, mode="walking", **overrides):
        return self.client.post("/route-planning/routes", json={
            "origin_id": "POI1", "destination_id": "POI2", "mode": mode, **overrides,
        })

    def mock_amap(self, http_handler, **overrides):
        async def rpc(connection, method, params):
            self.assertEqual(method, "tools/call")
            self.assertEqual(connection["transport"], "streamable_http")
            self.assertEqual(connection["auth_type"], "none")
            self.assertEqual(httpx.URL(connection["url"]).host, "mcp.amap.com")
            self.assertEqual(httpx.URL(connection["url"]).params["key"], CONFIG.AMAP_API_KEY)
            name, arguments = params["name"], params["arguments"]
            if name in overrides:
                return await overrides[name](arguments)
            if name == "maps_text_search":
                self.assertEqual(arguments, {"keywords": "西湖"})
                return tool_result({"pois": [
                    {"id": "POI1", "name": "西湖", "address": []},
                    {"id": "POI1", "name": "重复地点"},
                    {"name": "缺少编号"},
                ]})
            if name == "maps_search_detail":
                return tool_result({"POI1": ORIGIN, "POI2": DESTINATION}[arguments["id"]])
            self.assertEqual((name, arguments), ("maps_regeocode", {"location": "120.1,30.1"}))
            return tool_result({"province": "浙江省", "city": "杭州市", "district": "西湖区"})

        client_type = httpx.AsyncClient

        def http_client(**kwargs):
            return client_type(transport=httpx.MockTransport(http_handler), **kwargs)

        for mock in (
            patch("backend.app.integrations.amap.mcp_rpc", side_effect=rpc),
            patch("backend.app.integrations.amap.httpx.AsyncClient", side_effect=http_client),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def unexpected_http(self, request):
        self.fail("本用例不应向高德 Web 服务发送请求")

    def test_all_endpoints_require_login(self):
        self.client.cookies.clear()
        for endpoint in ("config", "places?keywords=西湖", "map-proxy/v4/map/styles"):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.client.get(f"/route-planning/{endpoint}").status_code, 401)
        self.assertEqual(self.client.get("/_AMapService/v3/vectormap").status_code, 401)
        self.assertEqual(self.post_route().status_code, 401)

    def test_configuration_contains_only_public_credentials(self):
        response = self.client.get("/route-planning/config")
        self.assertEqual(response.json(), {
            "configured": True, "js_api_key": "public-key",
            "service_host": "/_AMapService",
        })
        with patch(f"{ROUTER}.get_settings", return_value=SimpleNamespace(
            AMAP_API_KEY="", AMAP_JS_API_KEY="public-key", AMAP_SECURITY_JS_CODE="",
        )):
            self.assertFalse(self.client.get("/route-planning/config").json()["configured"])
            self.assertEqual(self.client.get("/route-planning/places?keywords=西湖").status_code, 503)

    def test_places_trim_keywords_and_accept_search_without_city(self):
        self.mock_amap(self.unexpected_http)
        response = self.client.get("/route-planning/places", params={"keywords": " 西湖 "})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"places": [
            {"id": "POI1", "name": "西湖", "address": "", "city": ""},
        ]})

    def test_invalid_inputs_fail_before_upstream_requests(self):
        for query in (" ", "x" * 101):
            self.assertEqual(self.client.get("/route-planning/places", params={"keywords": query}).status_code, 422)
        for values in ({"mode": "flying"}, {"origin_id": "  "}, {"origin_id": "http://remote"},
                       {"destination_id": "POI1"}, {"origin_id": "x" * 129}):
            with self.subTest(values=values):
                self.assertEqual(self.post_route(**values).status_code, 422)

    def test_routes_normalize_all_four_rest_modes(self):
        def upstream(request):
            self.assertEqual(request.url.host, "restapi.amap.com")
            self.assertEqual(request.url.params["key"], CONFIG.AMAP_API_KEY)
            self.assertEqual(request.url.params["origin"], "120.1,30.1")
            self.assertEqual(request.url.params["destination"], "120.3,30.3")
            path = {"distance": "640", "duration": "320", "steps": [STEP]}
            match request.url.path:
                case "/v3/direction/driving":
                    path.update(strategy="速度优先", tolls="12.5")
                case "/v3/direction/walking":
                    pass
                case "/v4/direction/bicycling":
                    return httpx.Response(200, json={"errcode": 0, "data": {"paths": [path]}})
                case "/v3/direction/transit/integrated":
                    self.assertEqual((request.url.params["city"], request.url.params["cityd"]), ("杭州市", "杭州市"))
                    transit = {
                        "cost": "2", "duration": "780", "distance": "1450", "walking_distance": "320",
                        "segments": [{"walking": {"steps": [STEP]}, "bus": {"buslines": [{
                            "name": "1路", "distance": "1130", "duration": "620", "via_num": "2",
                            "polyline": PATH_END,
                            "departure_stop": {"name": "起点站"}, "arrival_stop": {"name": "终点站"},
                        }]}}, {"bus": {"buslines": [{"name": "2号线", "distance": "0", "duration": "0"}]}}],
                    }
                    return httpx.Response(200, json={"status": "1", "route": {"transits": [transit]}})
                case _:
                    self.fail("调用了未预期的路线接口")
            return httpx.Response(200, json={"status": "1", "route": {"paths": [path]}})

        self.mock_amap(upstream)
        for mode, distance, duration, cost in (
            ("driving", 640, 320, 12.5), ("walking", 640, 320, None),
            ("bicycling", 640, 320, None), ("transit", 1450, 780, 2),
        ):
            with self.subTest(mode=mode):
                response = self.post_route(mode)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["mode"], mode)
                self.assertEqual(result["origin"], {
                    "id": "POI1", "name": "起点", "address": "", "city": "杭州市", "location": [120.1, 30.1],
                })
                self.assertEqual(result["destination"]["location"], [120.3, 30.3])
                route, = result["routes"]
                self.assertTrue(route["id"])
                self.assertTrue(route["label"])
                self.assertEqual((route["distance"], route["duration"], route["cost"]), (distance, duration, cost))
                self.assertEqual(route["steps"][0], {
                    "instruction": "沿道路直行", "distance": 320, "duration": 160,
                    "type": "walking" if mode == "transit" else mode, "line_name": None, "stops": None,
                })
                self.assertEqual(route["segments"][0]["path"], [[120.1, 30.1], [120.2, 30.2]])
                if mode == "transit":
                    self.assertEqual((route["walking_distance"], route["transfer_count"]), (320, 1))
                    self.assertEqual((route["steps"][1]["line_name"], route["steps"][1]["stops"]), ("1路", 2))
                    self.assertEqual(route["segments"][1], {"type": "transit", "path": [[120.2, 30.2], [120.3, 30.3]]})
                    self.assertEqual(len(route["segments"]), 2)
                else:
                    self.assertIsNone(route["transfer_count"])

    def test_real_empty_routes_are_preserved(self):
        self.mock_amap(lambda request: httpx.Response(200, json={
            "status": "1", "count": "0", "route": {"paths": []},
        }))
        response = self.post_route()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["routes"], [])

    def test_same_resolved_coordinate_is_invalid(self):
        async def detail(arguments):
            return tool_result({**ORIGIN, "id": arguments["id"], "city": "杭州市"})

        self.mock_amap(self.unexpected_http, maps_search_detail=detail)
        self.assertEqual(self.post_route().status_code, 422)

    def test_missing_detail_returns_not_found(self):
        async def detail(arguments):
            return tool_result({})

        self.mock_amap(self.unexpected_http, maps_search_detail=detail)
        self.assertEqual(self.post_route().status_code, 404)

    def test_upstream_failure_and_timeout_do_not_disclose_credentials(self):
        async def upstream(arguments):
            if arguments["keywords"] == "timeout":
                raise asyncio.TimeoutError("raw server-key timeout")
            if arguments["keywords"] == "quota":
                return tool_result({"status": "0", "infocode": "10003", "info": "raw server-key quota"})
            raise httpx.ConnectError("raw server-key connection error")

        self.mock_amap(self.unexpected_http, maps_text_search=upstream)
        for keyword, status in (("timeout", 504), ("quota", 503), ("failure", 502)):
            with self.subTest(keyword=keyword):
                response = self.client.get("/route-planning/places", params={"keywords": keyword})
                self.assertEqual(response.status_code, status)
                self.assertNotIn("server-key", response.text)
                self.assertNotIn("raw", response.text)

    def test_web_bad_key_is_a_safe_configuration_error(self):
        self.mock_amap(lambda request: httpx.Response(200, json={
            "status": "0", "infocode": "10001", "info": "raw server-key failure",
        }))
        response = self.post_route()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("server-key", response.text)
        self.assertNotIn("raw", response.text)

    def test_map_proxy_replaces_credentials_and_forwards_selected_response_headers(self):
        def upstream(request):
            self.assertEqual((request.url.host, request.url.path), ("webapi.amap.com", "/v4/map/styles"))
            self.assertEqual(request.url.params.get_list("style"), ["first", "second"])
            self.assertEqual(request.url.params.get_list("key"), ["public-key"])
            self.assertEqual(request.url.params.get_list("jscode"), ["private-js-code"])
            self.assertNotIn("KEY", request.url.params)
            for header in ("cookie", "authorization", "referer"):
                self.assertNotIn(header, request.headers)
            return httpx.Response(200, content=b'{"styles":[]}', headers={
                "content-type": "application/json", "set-cookie": "private=ignore",
            })

        self.mock_amap(upstream)
        response = self.client.get(
            "/route-planning/map-proxy/v4/map/styles?style=first&style=second&key=fake&KEY=fake&jscode=fake",
            headers={"Authorization": "Bearer local-only", "Referer": "https://local.test"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"styles": []})
        self.assertNotIn("set-cookie", response.headers)

    def test_amap_sdk_proxy_alias_replaces_credentials_and_requires_login(self):
        def upstream(request):
            self.assertEqual((request.url.host, request.url.path), ("fmap01.amap.com", "/v3/vectormap"))
            self.assertEqual(request.url.params.get_list("key"), ["public-key"])
            self.assertEqual(request.url.params.get_list("jscode"), ["private-js-code"])
            self.assertEqual(request.url.params.get_list("x"), ["1", "2"])
            for header in ("cookie", "authorization", "referer"):
                self.assertNotIn(header, request.headers)
            return httpx.Response(200, content=b"\x12\x01\x80", headers={"content-type": "application/octet-stream"})

        self.mock_amap(upstream)
        response = self.client.get(
            "/_AMapService/v3/vectormap?x=1&x=2&key=forged&jscode=forged",
            headers={"Authorization": "Bearer local-only", "Referer": "https://local.test"},
        )
        self.assertEqual((response.status_code, response.content), (200, b"\x12\x01\x80"))

    def test_map_proxy_does_not_follow_redirects_or_relay_remote_errors(self):
        def upstream(request):
            if request.url.host != "webapi.amap.com":
                self.fail("高德代理不得重定向")
            if request.url.params.get("style") == "echo":
                return httpx.Response(200, json={"private": "private-js-code"})
            return httpx.Response(302, text="server-key private-js-code", headers={
                "Location": "https://remote.test", "Content-Type": "text/html",
            })

        self.mock_amap(upstream)
        for path in ("https://remote.test/v4/map/styles", "v3/direction/driving", "v4/map/styles/extra"):
            self.assertEqual(self.client.get(f"/route-planning/map-proxy/{path}").status_code, 404)
        for query in ("", "?style=echo"):
            response = self.client.get("/route-planning/map-proxy/v4/map/styles" + query)
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("location", response.headers)
            self.assertNotIn("private-js-code", response.text)

    def test_map_proxy_routes_sdk_init_and_tiles_to_their_official_hosts(self):
        def upstream(request):
            self.assertEqual(request.url.params["key"], "public-key")
            self.assertEqual(request.url.params["jscode"], "private-js-code")
            if request.url.path == "/v3/log/init":
                self.assertEqual(request.url.host, "restapi.amap.com")
                return httpx.Response(200, content=b'sdk_init({"status":"1"});',
                                      headers={"content-type": "application/octet-stream"})
            self.assertEqual((request.url.host, request.url.path), ("fmap01.amap.com", "/v3/vectormap"))
            return httpx.Response(200, content=b"\x12\x01\x80", headers={"content-type": "application/octet-stream"})

        self.mock_amap(upstream)
        init = self.client.get("/route-planning/map-proxy/v3/log/init?callback=sdk_init")
        tile = self.client.get("/route-planning/map-proxy/v3/vectormap?x=1&y=2&zoom=3")
        self.assertEqual((init.status_code, init.headers["content-type"]), (200, "application/javascript"))
        self.assertEqual((tile.status_code, tile.content), (200, b"\x12\x01\x80"))
        self.assertEqual(self.client.get(
            "/route-planning/map-proxy/v3/log/init", params={"callback": "alert(1)//"},
        ).status_code, 422)

    def test_map_proxy_accepts_verified_amap_jsonp_style_wrapper(self):
        def upstream(request):
            self.assertEqual((request.url.host, request.url.path), ("webapi.amap.com", "/style2"))
            self.assertEqual(request.url.params["callback"], "AMap._jsonp_1")
            return httpx.Response(200, content=b'AMap._jsonp_1&&AMap._jsonp_1({"data":{"content":"{}"},"errcode":0});',
                                  headers={"content-type": "application/javascript"})

        self.mock_amap(upstream)
        response = self.client.get(
            "/route-planning/map-proxy/style2?name=normal&callback=AMap._jsonp_1",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/javascript")
        self.assertIn(b"AMap._jsonp_1&&AMap._jsonp_1(", response.content)

    def test_map_proxy_does_not_relay_server_authentication_diagnostics(self):
        self.mock_amap(lambda request: httpx.Response(200, json={
            "status": "0", "infocode": "10007", "sec_code": "derived-security-code",
        }))
        response = self.client.get("/route-planning/map-proxy/v3/vectormap")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("derived-security-code", response.text)
