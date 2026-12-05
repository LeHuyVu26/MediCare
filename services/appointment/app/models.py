from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class Status:
    PENDING_PAYMENT = "PENDING_PAYMENT"  # đã giữ chỗ, chờ thanh toán
    CONFIRMED = "CONFIRMED"              # đã thanh toán, lịch được xác nhận
    COMPLETED = "COMPLETED"              # đã khám xong
    CANCELLED = "CANCELLED"              # bệnh nhân/bác sĩ/admin hủy
    EXPIRED = "EXPIRED"                  # quá hạn thanh toán

    ALL = (PENDING_PAYMENT, CONFIRMED, COMPLETED, CANCELLED, EXPIRED)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Các *_id dưới đây là tham chiếu mềm tới dữ liệu của service khác (không có FK xuyên service)
    patient_id: Mapped[int] = mapped_column(index=True)
    patient_name: Mapped[str] = mapped_column(String(120))
    doctor_id: Mapped[int] = mapped_column(index=True)
    doctor_user_id: Mapped[int | None] = mapped_column(index=True, nullable=True)
    slot_id: Mapped[int] = mapped_column(index=True)
    payment_id: Mapped[int | None] = mapped_column(nullable=True)

    # Snapshot thông tin hiển thị tại thời điểm đặt (giảm phụ thuộc runtime vào Doctor Service)
    doctor_name: Mapped[str] = mapped_column(String(120))
    specialty_name: Mapped[str] = mapped_column(String(100))
    start_time: Mapped[datetime]
    end_time: Mapped[datetime]
    fee: Mapped[int] = mapped_column(default=0)

    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=Status.PENDING_PAYMENT, index=True)
    # True = cần nhả slot / hoàn-hủy thanh toán (làm bù trừ nếu service kia tạm thời lỗi)
    needs_cleanup: Mapped[bool] = mapped_column(default=False, index=True)

    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now, onupdate=datetime.now)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)