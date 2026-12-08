from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from backend.app.core.settings import get_settings
from backend.app.core.operation_audit import audit_context
from backend.app.integrations.amap import AmapError, proxy_sdk_resource
from backend.app.services.route_planning import Mode, plan_route, search_places


PoiId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128,
                                         pattern=r"^[A-Za-z0-9_-]+$")]


class RoutesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin_id: PoiId
    destination_id: PoiId
    mode: Mode

    @model_validator(mode="after")
    def validate_distinct_ids(self) -> "RoutesRequest":
        if self.origin_id == self.destination_id:
            raise ValueError("起点和终点不能是同一个地点。")
        return self


def create_router(require_user: Callable) -> APIRouter:
    router = APIRouter(tags=["route-planning"], dependencies=[Depends(require_user)])

    @router.get("/route-planning/config")
    async def config():
        settings = get_settings()
        return {
            "configured": bool(settings.AMAP_API_KEY and settings.AMAP_JS_API_KEY and settings.AMAP_SECURITY_JS_CODE),
            "js_api_key": settings.AMAP_JS_API_KEY,
            "service_host": "/_AMapService",
        }

    @router.get("/route-planning/places")
    async def places(keywords: Annotated[str, Query(min_length=1, max_length=100)]):
        keywords = keywords.strip()
        context = audit_context.get()
        if context is not None:
            context["parameters"] = {"keywords": keywords}
        if not keywords:
            raise HTTPException(422, "请输入要搜索的地点。")
        try:
            return {"places": await search_places(get_settings().AMAP_API_KEY, keywords)}
        except AmapError as error:
            raise HTTPException(error.status, str(error)) from None

    @router.post("/route-planning/routes")
    async def routes(payload: RoutesRequest):
        context = audit_context.get()
        if context is not None:
            context["parameters"] = payload.model_dump()
        try:
            result = await plan_route(get_settings().AMAP_API_KEY, payload.mode, payload.origin_id, payload.destination_id)
            if context is not None:
                context["output"] = {key: result[key] for key in ("origin", "destination", "mode") if key in result}
                context["output"]["route_count"] = len(result.get("routes", []))
            return result
        except AmapError as error:
            raise HTTPException(error.status, str(error)) from None

    @router.get("/route-planning/map-proxy/{path:path}")
    @router.get("/_AMapService/{path:path}")
    async def map_proxy(path: str, request: Request):
        settings = get_settings()
        try:
            body, content_type = await proxy_sdk_resource(
                path, request.query_params.multi_items(), settings.AMAP_JS_API_KEY, settings.AMAP_SECURITY_JS_CODE,
            )
        except AmapError as error:
            raise HTTPException(error.status, str(error)) from None
        return Response(body, media_type=content_type, headers={"X-Content-Type-Options": "nosniff"})

    return router
