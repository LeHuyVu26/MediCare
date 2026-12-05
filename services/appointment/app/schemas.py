from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AppointmentCreate(BaseModel):
    slot_id: int
    reason: str | None = Field(default=None, max_length=500)


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    patient_name: str
    doctor_id: int
    doctor_name: str
    specialty_name: str
    slot_id: int
    start_time: datetime
    end_time: datetime
    reason: str | None
    fee: int
    status: str
    payment_id: int | None
    created_at: datetime
    expires_at: datetime | None
    payment_url: str | None = None  # chỉ có khi vừa tạo / yêu cầu thanh toán lại


class PaymentResultIn(BaseModel):
    payment_id: int
    status: Literal["SUCCESS", "FAILED"]
