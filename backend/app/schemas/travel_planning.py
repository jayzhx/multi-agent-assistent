import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class TravelPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    origin: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=100)
    days: int = Field(ge=1, le=14, strict=True)
    traveler_count: int = Field(ge=1, le=99, strict=True)
    budget: float = Field(gt=0, allow_inf_nan=False)


class StopDraft(BaseModel):
    poi_id: str = Field(min_length=1, max_length=128)
    visit_minutes: int = Field(ge=15, le=480)
    note: Text


class DayDraft(BaseModel):
    day: int = Field(ge=1, le=14)
    title: Text
    stops: list[StopDraft] = Field(min_length=1, max_length=3)
    dining: Text
    lodging: Text


class BudgetDraft(BaseModel):
    intercity: Amount
    local_transport: Amount
    lodging: Amount
    dining: Amount
    tickets: Amount
    reserve: Amount


class TransportOption(BaseModel):
    mode: Literal["flight", "high_speed_rail"]
    recommended: bool = False
    advice: Text


class PlanDraft(BaseModel):
    title: Text
    summary: Text
    transport: Text
    transport_options: list[TransportOption] = Field(default_factory=list, max_length=2)
    days: list[DayDraft] = Field(min_length=1, max_length=14)
    budget: BudgetDraft
    tips: list[Text] = Field(default_factory=list, max_length=10)


def _validate_coordinate(value: list[float]) -> list[float]:
    if not (-180 <= value[0] <= 180 and -90 <= value[1] <= 90):
        raise ValueError("地点坐标超出范围")
    return value


Coordinate = Annotated[list[float], Field(min_length=2, max_length=2), AfterValidator(_validate_coordinate)]
RouteMode = Literal["driving", "transit", "walking", "bicycling"]


class SnapshotPart(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True, allow_inf_nan=False)


class PlaceSnapshot(SnapshotPart):
    id: Text
    name: Text
    address: str
    city: str
    location: Coordinate


class RouteStepSnapshot(SnapshotPart):
    instruction: str
    distance: Amount
    duration: Amount | None
    type: RouteMode
    line_name: str | None
    stops: Annotated[int, Field(ge=0)] | None


class RouteSegmentSnapshot(SnapshotPart):
    type: RouteMode
    path: list[Coordinate]


class RouteSnapshot(SnapshotPart):
    id: Text
    label: Text
    distance: Amount
    duration: Amount
    cost: Amount | None
    walking_distance: Amount | None
    transfer_count: Annotated[int, Field(ge=0)] | None
    steps: list[RouteStepSnapshot]
    segments: list[RouteSegmentSnapshot]


class LegSnapshot(SnapshotPart):
    origin: PlaceSnapshot
    destination: PlaceSnapshot
    mode: RouteMode
    status: Literal["ready", "unavailable"]
    route: RouteSnapshot | None
    message: str

    @model_validator(mode="after")
    def validate_route_status(self):
        if (self.status == "ready") != (self.route is not None):
            raise ValueError("路线状态与路线内容不匹配")
        return self


class StopSnapshot(SnapshotPart):
    place: PlaceSnapshot
    visit_minutes: int = Field(ge=15, le=480)
    note: Text


class DaySnapshot(SnapshotPart):
    day: int = Field(ge=1, le=14)
    title: Text
    stops: list[StopSnapshot] = Field(min_length=1, max_length=3)
    legs: list[LegSnapshot]
    dining: Text
    lodging: Text

    @model_validator(mode="after")
    def validate_legs(self):
        if len(self.legs) != len(self.stops) - 1:
            raise ValueError("景点与路线数量不匹配")
        return self


class BudgetSnapshot(BudgetDraft, SnapshotPart):
    total: Amount
    per_person: Amount
    over_budget: Amount


class TravelPlanSnapshot(SnapshotPart):
    request: TravelPlanRequest
    title: Text
    summary: Text
    transport: Text
    transport_options: list[TransportOption] = Field(max_length=2)
    days: list[DaySnapshot] = Field(min_length=1, max_length=14)
    budget: BudgetSnapshot
    tips: list[str]
    sources: list[str]

    @model_validator(mode="after")
    def validate_days(self):
        if [day.day for day in self.days] != list(range(1, self.request.days + 1)):
            raise ValueError("方案天数与请求不匹配")
        return self


class SaveTravelPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    save_key: UUID
    plan: dict

    @field_validator("plan")
    @classmethod
    def validate_snapshot(cls, value: dict) -> dict:
        # 校验已知结构并保留原始快照，避免丢失路线及扩展来源字段。
        json.dumps(value, allow_nan=False)
        TravelPlanSnapshot.model_validate(value)
        return value
