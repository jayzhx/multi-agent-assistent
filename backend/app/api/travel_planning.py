import asyncio
from collections.abc import Callable

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from pydantic import ValidationError

from backend.app.db.saved_travel_plans import get_saved_travel_plan, list_saved_travel_plans, save_travel_plan
from backend.app.integrations.amap import AmapError
from backend.app.core.operation_audit import audit_context
from backend.app.schemas.travel_planning import SaveTravelPlanRequest, TravelPlanRequest
from backend.app.services.travel_planning import generate_plan, supported_cities


def create_router(require_user: Callable) -> APIRouter:
    router = APIRouter(prefix="/travel-planning", tags=["travel-planning"], dependencies=[Depends(require_user)])

    @router.get("/cities")
    async def cities():
        return {"cities": await asyncio.to_thread(supported_cities)}

    @router.post("/plans")
    async def plans(payload: TravelPlanRequest):
        context = audit_context.get()
        if context is not None:
            context["parameters"] = payload.model_dump()
            context["summary"] = f"生成旅行方案 · {payload.origin} → {payload.destination}（{payload.days}天）"
        try:
            result = await generate_plan(payload)
            if context is not None:
                context["output"] = {"title": result.get("title", "")}
            return result
        except AmapError as error:
            raise HTTPException(error.status, str(error)) from None

    @router.post("/saved-plans")
    def save_plan(payload: dict = Body(...), current_user: dict = Depends(require_user)):
        try:
            request = SaveTravelPlanRequest.model_validate(payload)
        except ValidationError as error:
            # 非有限数字不能进入错误响应的 JSON，校验详情只返回字段路径与原因。
            raise HTTPException(422, error.errors(include_input=False, include_context=False)) from None
        try:
            return save_travel_plan(current_user["id"], request.save_key, request.plan)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/saved-plans")
    def saved_plans(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
                    current_user: dict = Depends(require_user)):
        return list_saved_travel_plans(current_user["id"], page, page_size)

    @router.get("/saved-plans/{plan_id}")
    def saved_plan(plan_id: int = Path(ge=1, le=9223372036854775807),
                   current_user: dict = Depends(require_user)):
        plan = get_saved_travel_plan(current_user["id"], plan_id)
        if plan is None:
            raise HTTPException(404, "保存的方案不存在。")
        return plan

    return router
