import asyncio
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException

from backend.app.integrations.amap import AmapError
from backend.app.schemas.travel_planning import TravelPlanRequest
from backend.app.services.travel_planning import generate_plan, supported_cities


def create_router(require_user: Callable) -> APIRouter:
    router = APIRouter(prefix="/travel-planning", tags=["travel-planning"], dependencies=[Depends(require_user)])

    @router.get("/cities")
    async def cities():
        return {"cities": await asyncio.to_thread(supported_cities)}

    @router.post("/plans")
    async def plans(payload: TravelPlanRequest):
        try:
            return await generate_plan(payload)
        except AmapError as error:
            raise HTTPException(error.status, str(error)) from None

    return router
