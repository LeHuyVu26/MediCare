"""Logic nghiệp vụ nền: hết hạn thanh toán, dọn dẹp bù trừ (saga compensation)."""
import logging
import threading
import time
from datetime import datetime

from prometheus_client import Counter
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clients
from .clients import DownstreamError
from .config import WORKER_INTERVAL_SECONDS
from .database import SessionLocal
from .models import Appointment, Status

logger = logging.getLogger(__name__)

APPOINTMENTS_TOTAL = Counter(
    "medicare_appointments_total", "Số lần lịch hẹn chuyển sang một trạng thái", ["status"]
)
for _s in Status.ALL:  # khởi tạo series = 0 để Grafana luôn có dữ liệu
    APPOINTMENTS_TOTAL.labels(status=_s)


def mark(db: Session, appt: Appointment, status: str, needs_cleanup: bool | None = None) -> None:
    appt.status = status
    if needs_cleanup is not None:
        appt.needs_cleanup = needs_cleanup
    db.commit()
    APPOINTMENTS_TOTAL.labels(status=status).inc()


def cleanup_appointment(db: Session, appt: Appointment) -> bool:
    """Nhả slot + hủy/hoàn thanh toán. Lỗi tạm thời -> giữ needs_cleanup để worker thử lại."""
    try:
        clients.release_slot(appt.slot_id)
        if appt.payment_id or appt.fee > 0:
            clients.void_payment(appt.id)
    except DownstreamError as exc:
        logger.warning("Dọn dẹp lịch #%s chưa xong (%s), sẽ thử lại", appt.id, exc.detail)
        return False
    appt.needs_cleanup = False
    db.commit()
    return True


def expire_overdue(db: Session) -> int:
    """Lịch chờ thanh toán quá hạn -> EXPIRED (slot sẽ được nhả ở bước cleanup)."""
    overdue = db.scalars(
        select(Appointment).where(
            Appointment.status == Status.PENDING_PAYMENT, Appointment.expires_at < datetime.now()
        )
    ).all()
    for appt in overdue:
        mark(db, appt, Status.EXPIRED, needs_cleanup=True)
        logger.info("Lịch #%s hết hạn thanh toán", appt.id)
    return len(overdue)


def retry_cleanups(db: Session) -> int:
    pending = db.scalars(select(Appointment).where(Appointment.needs_cleanup.is_(True))).all()
    return sum(1 for appt in pending if cleanup_appointment(db, appt))


def worker_loop() -> None:
    while True:
        time.sleep(WORKER_INTERVAL_SECONDS)
        try:
            with SessionLocal() as db:
                expire_overdue(db)
                retry_cleanups(db)
        except Exception:  # noqa: BLE001 - worker không được chết
            logger.exception("Worker gặp lỗi")


def start_worker() -> None:
    threading.Thread(target=worker_loop, name="appointment-worker", daemon=True).start()
