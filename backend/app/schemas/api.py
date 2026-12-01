from datetime import date

from pydantic import BaseModel


class ChatMessage(BaseModel):
    message: str


class ApprovalDecision(BaseModel):
    decision: str


class AuthPayload(BaseModel):
    username: str
    password: str


class RegisterPayload(AuthPayload):
    passenger_id: str | None = None


class OrderUpdatePayload(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    new_flight_id: int | None = None
    participant_count: int = 1
