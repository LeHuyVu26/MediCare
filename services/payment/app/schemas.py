from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CreatePaymentIn(BaseModel):
    appointment_id: int
    user_id: int
    amount: int = Field(gt=0)
    description: str = Field(max_length=255)


class CreatePaymentOut(BaseModel):
    payment_id: int
    status: str
    amount: int
    payment_url: str


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    appointment_id: int
    user_id: int
    amount: int
    description: str
    status: str
    method: str
    txn_ref: str | None
    provider_txn_no: str | None
    created_at: datetime
    paid_at: datetime | None
