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


class DoctorPaymentOut(BaseModel):
    """Giao dịch hiển thị cho bác sĩ. Cố ý KHÔNG có txn_ref / provider_txn_no / user_id:
    txn_ref là khóa của link thanh toán (mock), không được lộ cho người không phải chủ giao dịch."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    appointment_id: int
    patient_name: str | None = None
    amount: int
    description: str
    status: str
    method: str
    created_at: datetime
    paid_at: datetime | None