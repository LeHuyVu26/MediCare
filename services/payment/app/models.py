from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class PaymentStatus:
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REFUNDED = "REFUNDED"

    ALL = (PENDING, SUCCESS, FAILED, CANCELLED, REFUNDED)


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(unique=True, index=True)  # tham chiếu mềm
    user_id: Mapped[int] = mapped_column(index=True)                      # tham chiếu mềm
    amount: Mapped[int]                                                   # VND
    description: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default=PaymentStatus.PENDING, index=True)
    method: Mapped[str] = mapped_column(String(20), default="MOCK")
    txn_ref: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    provider_txn_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    response_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # False = đã có kết quả nhưng chưa báo được cho Appointment Service (worker sẽ gửi lại)
    notified: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now, onupdate=datetime.now)
    paid_at: Mapped[datetime | None] = mapped_column(nullable=True)
