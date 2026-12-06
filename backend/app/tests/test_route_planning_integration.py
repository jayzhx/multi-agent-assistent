import uuid
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

# 通过项目测试入口在临时数据库验证真实应用挂载，不调用向量或地图服务。
with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.api.main import app

from backend.app.core.auth_manager import create_user, create_auth_token
from backend.app.core.settings import Config
from backend.app.db.database import get_connection


class RoutePlanningIntegrationTests(unittest.TestCase):
    def test_mounted_routes_require_login(self):
        client = TestClient(app)
        for path in (
            "/route-planning/config",
            "/route-planning/places?keywords=深圳",
            "/route-planning/map-proxy/v4/map/styles",
            "/_AMapService/v3/vectormap",
        ):
            self.assertEqual(client.get(path).status_code, 401)
        self.assertEqual(client.post("/route-planning/routes", json={
            "origin_id": "origin", "destination_id": "destination", "mode": "driving",
        }).status_code, 401)

    def test_authenticated_config_does_not_modify_chat_session_or_expose_private_credentials(self):
        user = create_user("route-test-" + uuid.uuid4().hex[:10], "test-password")
        try:
            client = TestClient(app)
            client.cookies.set("auth_token", create_auth_token(user["id"]))
            with patch.multiple(Config, AMAP_API_KEY="server-secret", AMAP_JS_API_KEY="public-js-key", AMAP_SECURITY_JS_CODE="security-secret"):
                response = client.get("/route-planning/config")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {
                "configured": True, "js_api_key": "public-js-key", "service_host": "/_AMapService",
            })
            self.assertNotIn("server-secret", response.text)
            self.assertNotIn("security-secret", response.text)
            self.assertNotIn("set-cookie", response.headers)
        finally:
            with get_connection() as connection:
                connection.execute("DELETE FROM users WHERE id=%s", (user["id"],))
