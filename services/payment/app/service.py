"""Xử lý kết quả thanh toán + đồng bộ sang Appointment Service (có worker gửi lại khi lỗi)."""
import logging
import threading
import time
from datetime import datetime

import httpx
from fastapi import HTTPException
from prometheus_client import Counter
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import APPOINTMENT_SERVICE_URL, HTTP_TIMEOUT, INTERNAL_API_KEY, WORKER_INTERVAL_SECONDS
from .database import SessionLocal
from .models import Payment, PaymentStatus

logger = logging.getLogger(__name__)

PAYMENTS_TOTAL = Counter("medicare_payments_total", "Số giao dịch theo trạng thái", ["status"])
PAYMENT_AMOUNT_TOTAL = Counter("medicare_payment_amount_vnd_total", "Tổng tiền thanh toán thành công (VND)")
for _s in PaymentStatus.ALL:
    PAYMENTS_TOTAL.labels(status=_s)


def notify_appointment(db: Session, payment: Payment) -> bool:
    """Báo kết quả cho Appointment Service. Trả về True nếu đã đồng bộ xong."""
    try:
        response = httpx.post(
            f"{APPOINTMENT_SERVICE_URL}/internal/appointments/{payment.appointment_id}/payment-result",
            json={"payment_id": payment.id, "status": payment.status},
            headers={"X-Internal-Key": INTERNAL_API_KEY},
            timeout=HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        logger.warning("Chưa báo được kết quả payment #%s: %s", payment.id, exc)
        return False

    if response.status_code == 404:  # lịch hẹn không còn tồn tại -> hoàn tiền nếu đã thu
        accepted = False
    elif response.status_code >= 400:
        logger.warning("Appointment Service trả %s cho payment #%s", response.status_code, payment.id)
        return False
    else:
        accepted = bool(response.json().get("accepted", True))

    if payment.status == PaymentStatus.SUCCESS and not accepted:
        # Lịch đã hết hạn/bị hủy trước khi tiền về -> tự động hoàn tiền
        payment.status = PaymentStatus.REFUNDED
        PAYMENTS_TOTAL.labels(status=PaymentStatus.REFUNDED).inc()
        logger.info("Payment #%s bị từ chối bởi lịch hẹn -> REFUNDED", payment.id)
    payment.notified = True
    db.commit()
    return True


def doctor_appointments(doctor_user_id: int) -> dict[int, str]:
    """Hỏi Appointment Service: bác sĩ này có những lịch hẹn nào -> {appointment_id: tên bệnh nhân}.

    Payment DB chỉ lưu user_id của bệnh nhân (không có thông tin bác sĩ, vì mỗi service một DB),
    nên quyền xem của bác sĩ được xác định dựa trên danh sách lịch hẹn do Appointment Service sở hữu.
    """
    try:
        response = httpx.get(
            f"{APPOINTMENT_SERVICE_URL}/internal/appointments/by-doctor/{doctor_user_id}",
            headers={"X-Internal-Key": INTERNAL_API_KEY},
            timeout=HTTP_TIMEOUT,
        )
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Dịch vụ lịch hẹn phản hồi quá chậm")
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Dịch vụ lịch hẹn hiện không khả dụng")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Không lấy được danh sách lịch hẹn của bác sĩ")
    return {int(item["id"]): item.get("patient_name") for item in response.json()}


def apply_result(
    db: Session, payment: Payment, success: bool, provider_txn_no: str | None = None, code: str | None = None
) -> Payment:
    """Ghi nhận kết quả từ cổng thanh toán. Idempotent: chỉ xử lý khi đang PENDING."""
    if payment.status != PaymentStatus.PENDING:
        return payment
    payment.status = PaymentStatus.SUCCESS if success else PaymentStatus.FAILED
    payment.provider_txn_no = provider_txn_no
    payment.response_code = code
    payment.paid_at = datetime.now() if success else None
    payment.notified = False
    db.commit()
    PAYMENTS_TOTAL.labels(status=payment.status).inc()
    if success:
        PAYMENT_AMOUNT_TOTAL.inc(payment.amount)
    notify_appointment(db, payment)
    return payment


def retry_notifications(db: Session) -> int:
    pending = db.scalars(
        select(Payment).where(
            Payment.notified.is_(False),
            Payment.status.in_([PaymentStatus.SUCCESS, PaymentStatus.FAILED]),
        )
    ).all()
    return sum(1 for p in pending if notify_appointment(db, p))


def worker_loop() -> None:
    while True:
        time.sleep(WORKER_INTERVAL_SECONDS)
        try:
            with SessionLocal() as db:
                retry_notifications(db)
        except Exception:  # noqa: BLE001
            logger.exception("Worker gặp lỗi")


def start_worker() -> None:
    threading.Thread(target=worker_loop, name="payment-worker", daemon=True).start()