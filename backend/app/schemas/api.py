from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BookingAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["select", "update_draft", "submit"]
    search_id: str | None = None
    candidate_id: str | None = None
    draft_id: str | None = None
    revision: int | None = Field(default=None, ge=1)
    details: dict | None = None


class ChatMessage(BaseModel):
    message: str = ""
    booking_action: BookingAction | None = None


class ApprovalDecision(BaseModel):
    decision: str


class AuthPayload(BaseModel):
    username: str
    password: str


class RegisterPayload(AuthPayload):
    pass


class ProfileUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str = Field(min_length=1, max_length=80)


class PasswordChangePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=6)


class OrderUpdatePayload(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    new_flight_id: int | None = None
    new_train_id: int | None = None
    draft_id: str | None = None
    draft_revision: int | None = None
    passengers: list[str] | None = None
    room_count: int | None = Field(default=None, ge=1, le=99)
    adult_count: int | None = Field(default=None, ge=1, le=99)
    child_count: int | None = Field(default=None, ge=0, le=99)
    guest_names: list[str] | None = None
    participant_count: int = 1


class ApprovalBookingDatesPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_date: date
    end_date: date
    tool_index: int = Field(default=0, ge=0)
    request_id: str | None = None
