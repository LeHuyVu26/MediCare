"""MediCare - Appointment Service: điều phối đặt lịch khám.

Luồng đặt lịch (saga đơn giản, đồng bộ qua REST):
  1. Doctor Service  : giữ chỗ slot (atomic)            -> lỗi: 409/404
  2. Appointment DB  : tạo lịch PENDING_PAYMENT
  3. Payment Service : tạo giao dịch + link thanh toán  -> lỗi: bù trừ (nhả slot, hủy lịch)
  4. Payment Service gọi ngược /internal/appointments/{id}/payment-result -> CONFIRMED
Nếu không thanh toán trong PAYMENT_TIMEOUT_MINUTES, worker chuyển lịch sang EXPIRED và nhả slot.
"""
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clients, models, schemas
from .clients import DownstreamError
from .config import (
    CANCEL_BEFORE_HOURS,
    ENABLE_WORKER,
    MAX_PENDING_PER_PATIENT,
    PAYMENT_TIMEOUT_MINUTES,
)
from .database import get_db, init_db
from .models import Appointment, Status
from .security import CurrentUser, get_current_user, require_internal, require_roles
from .service import APPOINTMENTS_TOTAL, cleanup_appointment, mark, start_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [appointment] %(message)s")
logger = logging.getLogger("appointment")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if ENABLE_WORKER:
        start_worker()
    yield


app = FastAPI(
    title="MediCare - Appointment Service",
    version="1.0.0",
    description="Đặt, xem, hủy, hoàn thành lịch khám. Điều phối Doctor Service và Payment Service.",
    lifespan=lifespan,
)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "appointment"}


def _http_error(exc: DownstreamError) -> HTTPException:
    """Chuyển lỗi từ service phụ thuộc thành lỗi HTTP phù hợp cho client."""
    if exc.status_code in (404, 409):
        return HTTPException(status_code=exc.status_code, detail=exc.detail)
    if exc.status_code in (503, 504):
        return HTTPException(status_code=exc.status_code, detail=exc.detail)
    return HTTPException(status_code=502, detail=f"Lỗi từ dịch vụ phụ thuộc: {exc.detail}")


def _get_or_404(db: Session, appointment_id: int) -> Appointment:
    appt = db.get(Appointment, appointment_id)
    if appt is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn")
    return appt


def _ensure_visible(appt: Appointment, user: CurrentUser) -> None:
    allowed = (
        user.role == "admin"
        or (user.role == "patient" and appt.patient_id == user.id)
        or (user.role == "doctor" and appt.doctor_user_id == user.id)
    )
    if not allowed:
        # 404 thay vì 403 để không lộ sự tồn tại của lịch hẹn người khác
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn")


def _to_out(appt: Appointment, payment_url: str | None = None) -> schemas.AppointmentOut:
    out = schemas.AppointmentOut.model_validate(appt)
    out.payment_url = payment_url
    return out


# ------------------------------------------------------------------ public API
@app.post("/appointments", response_model=schemas.AppointmentOut, status_code=201, tags=["appointments"])
def create_appointment(
    body: schemas.AppointmentCreate,
    user: CurrentUser = Depends(require_roles("patient")),
    db: Session = Depends(get_db),
):
    """Đặt lịch: giữ chỗ slot -> tạo lịch chờ thanh toán -> tạo giao dịch thanh toán."""
    pending = db.scalar(
        select(func.count())
        .select_from(Appointment)
        .where(Appointment.patient_id == user.id, Appointment.status == Status.PENDING_PAYMENT)
    ) or 0
    if pending >= MAX_PENDING_PER_PATIENT:
        raise HTTPException(
            status_code=400,
            detail=f"Bạn đang có {pending} lịch chưa thanh toán. Hãy thanh toán hoặc hủy bớt trước khi đặt thêm.",
        )

    # 1) giữ chỗ slot bên Doctor Service
    try:
        slot = clients.reserve_slot(body.slot_id)
    except DownstreamError as exc:
        raise _http_error(exc)

    # 2) tạo lịch hẹn
    fee = int(slot["consultation_fee"])
    appt = Appointment(
        patient_id=user.id,
        patient_name=user.name,
        doctor_id=slot["doctor_id"],
        doctor_user_id=slot.get("doctor_user_id"),
        slot_id=slot["slot_id"],
        doctor_name=slot["doctor_name"],
        specialty_name=slot["specialty_name"],
        start_time=datetime.fromisoformat(slot["start_time"]),
        end_time=datetime.fromisoformat(slot["end_time"]),
        fee=fee,
        reason=body.reason,
        status=Status.PENDING_PAYMENT if fee > 0 else Status.CONFIRMED,
        expires_at=datetime.now() + timedelta(minutes=PAYMENT_TIMEOUT_MINUTES) if fee > 0 else None,
    )
    db.add(appt)
    try:
        db.commit()
    except Exception:
        db.rollback()
        def _safe_release(arg1):
            ...

        _safe_release(slot["slot_id"])
        raise
    APPOINTMENTS_TOTAL.labels(status=appt.status).inc()

    if fee == 0:  # khám miễn phí -> xác nhận ngay
        return _to_out(appt)

    # 3) tạo giao dịch thanh toán; nếu lỗi -> bù trừ
    try:
        payment = clients.create_payment(
            appointment_id=appt.id,
            user_id=user.id,
            amount=fee,
            description=f"Thanh toan lich kham #{appt.id}",
        )
    except DownstreamError as exc:
        logger.error("Tạo thanh toán cho lịch #%s thất bại: %s -> bù trừ", appt.id, exc.detail)
        mark(db, appt, Status.CANCELLED, needs_cleanup=True)
        cleanup_appointment(db, appt)
        raise HTTPException(status_code=502, detail="Không thể tạo giao dịch thanh toán, lịch hẹn đã được hủy. Vui lòng thử lại.")
    appt.payment_id = payment["payment_id"]
    db.commit()
    return _to_out(appt, payment_url=payment["payment_url"])


@app.get("/appointments", response_model=list[schemas.AppointmentOut], tags=["appointments"])
def list_appointments(
    status: str | None = None,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Bệnh nhân: lịch của mình · Bác sĩ: lịch khám của mình · Admin: tất cả."""
    query = select(Appointment).order_by(Appointment.start_time.desc())
    if user.role == "patient":
        query = query.where(Appointment.patient_id == user.id)
    elif user.role == "doctor":
        query = query.where(Appointment.doctor_user_id == user.id)
    if status:
        query = query.where(Appointment.status == status.upper())
    return [_to_out(a) for a in db.scalars(query).all()]


@app.get("/appointments/{appointment_id}", response_model=schemas.AppointmentOut, tags=["appointments"])
def get_appointment(
    appointment_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    appt = _get_or_404(db, appointment_id)
    _ensure_visible(appt, user)
    return _to_out(appt)


@app.post("/appointments/{appointment_id}/pay", response_model=schemas.AppointmentOut, tags=["appointments"])
def pay_again(
    appointment_id: int,
    user: CurrentUser = Depends(require_roles("patient")),
    db: Session = Depends(get_db),
):
    """Lấy (hoặc tạo lại) link thanh toán cho lịch đang chờ thanh toán."""
    appt = _get_or_404(db, appointment_id)
    _ensure_visible(appt, user)
    if appt.status != Status.PENDING_PAYMENT:
        raise HTTPException(status_code=409, detail="Lịch hẹn không ở trạng thái chờ thanh toán")
    try:
        payment = clients.create_payment(
            appointment_id=appt.id, user_id=user.id, amount=appt.fee,
            description=f"Thanh toan lich kham #{appt.id}",
        )
    except DownstreamError as exc:
        raise _http_error(exc)
    appt.payment_id = payment["payment_id"]
    db.commit()
    return _to_out(appt, payment_url=payment["payment_url"])


@app.post("/appointments/{appointment_id}/cancel", response_model=schemas.AppointmentOut, tags=["appointments"])
def cancel_appointment(
    appointment_id: int,
    user: CurrentUser = Depends(require_roles("patient", "doctor", "admin")),
    db: Session = Depends(get_db),
):
    """Hủy lịch. Bệnh nhân chỉ được hủy lịch đã xác nhận trước giờ khám CANCEL_BEFORE_HOURS giờ.

    Bác sĩ (chỉ lịch của mình) và admin không bị giới hạn này, vì bác sĩ có thể có việc đột xuất.
    Hủy xong slot được nhả và khoản thanh toán (nếu có) được hoàn lại.
    """
    appt = _get_or_404(db, appointment_id)
    _ensure_visible(appt, user)
    if appt.status not in (Status.PENDING_PAYMENT, Status.CONFIRMED):
        raise HTTPException(status_code=409, detail=f"Không thể hủy lịch ở trạng thái {appt.status}")
    if (
        appt.status == Status.CONFIRMED
        and user.role == "patient"
        and appt.start_time - datetime.now() < timedelta(hours=CANCEL_BEFORE_HOURS)
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Chỉ được hủy lịch đã xác nhận trước giờ khám ít nhất {CANCEL_BEFORE_HOURS} giờ",
        )
    mark(db, appt, Status.CANCELLED, needs_cleanup=True)
    cleanup_appointment(db, appt)  # nếu lỗi tạm thời, worker sẽ thử lại
    return _to_out(appt)


@app.post("/appointments/{appointment_id}/complete", response_model=schemas.AppointmentOut, tags=["appointments"])
def complete_appointment(
    appointment_id: int,
    user: CurrentUser = Depends(require_roles("doctor", "admin")),
    db: Session = Depends(get_db),
):
    appt = _get_or_404(db, appointment_id)
    _ensure_visible(appt, user)
    if appt.status != Status.CONFIRMED:
        raise HTTPException(status_code=409, detail="Chỉ lịch đã xác nhận mới có thể đánh dấu hoàn thành")
    mark(db, appt, Status.COMPLETED)
    return _to_out(appt)


# ------------------------------------------------------------------ internal API
@app.get(
    "/internal/appointments/by-doctor/{doctor_user_id}",
    tags=["internal"],
    dependencies=[Depends(require_internal)],
)
def appointments_of_doctor(doctor_user_id: int, db: Session = Depends(get_db)):
    """Payment Service gọi để biết bác sĩ (theo user_id) có những lịch hẹn nào -> lọc lịch sử thanh toán của bác sĩ."""
    rows = db.execute(
        select(Appointment.id, Appointment.patient_name).where(Appointment.doctor_user_id == doctor_user_id)
    ).all()
    return [{"id": r.id, "patient_name": r.patient_name} for r in rows]


@app.post(
    "/internal/appointments/{appointment_id}/payment-result",
    tags=["internal"],
    dependencies=[Depends(require_internal)],
)
def payment_result(appointment_id: int, body: schemas.PaymentResultIn, db: Session = Depends(get_db)):
    """Payment Service báo kết quả thanh toán. `accepted=false` => Payment phải hoàn tiền."""
    appt = _get_or_404(db, appointment_id)
    if body.status == "FAILED":
        return {"accepted": True}  # giữ PENDING_PAYMENT để bệnh nhân thanh toán lại trước khi hết hạn
    if appt.status == Status.CONFIRMED:
        return {"accepted": True}  # idempotent (IPN gửi lặp)
    if appt.status == Status.PENDING_PAYMENT:
        appt.payment_id = body.payment_id
        appt.expires_at = None
        mark(db, appt, Status.CONFIRMED)
        return {"accepted": True}
    return {"accepted": False, "reason": f"Lịch hẹn đang ở trạng thái {appt.status}"}