from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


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
