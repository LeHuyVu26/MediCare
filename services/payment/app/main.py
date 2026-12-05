"""MediCare - Payment Service: tạo giao dịch, tích hợp cổng thanh toán (VNPay sandbox / mock), đồng bộ kết quả.

- /internal/*       : chỉ Appointment Service gọi (X-Internal-Key), không công khai qua gateway.
- /payments/vnpay/* : callback công khai từ VNPay (return URL + IPN), luôn kiểm tra chữ ký HMAC.
- /payments/mock/*  : cổng thanh toán giả lập để demo khi chưa có tài khoản VNPay sandbox.
"""
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, schemas, vnpay
from .config import ENABLE_WORKER, PAYMENT_MODE, VNPAY_HASH_SECRET, VNPAY_TMN_CODE
from .database import get_db, init_db
from .models import Payment, PaymentStatus
from .security import CurrentUser, get_current_user, require_internal, require_roles
from .service import PAYMENTS_TOTAL, apply_result, doctor_appointments, start_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [payment] %(message)s")
logger = logging.getLogger("payment")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if PAYMENT_MODE == "vnpay" and not (VNPAY_TMN_CODE and VNPAY_HASH_SECRET):
        logger.error("PAYMENT_MODE=vnpay nhưng thiếu VNPAY_TMN_CODE / VNPAY_HASH_SECRET")
    if ENABLE_WORKER:
        start_worker()
    logger.info("Payment mode: %s", PAYMENT_MODE)
    yield


app = FastAPI(
    title="MediCare - Payment Service",
    version="1.0.0",
    description="Thanh toán trực tuyến (VNPay sandbox hoặc mock) cho lịch khám.",
    lifespan=lifespan,
)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "payment", "mode": PAYMENT_MODE}


def _new_txn_ref(appointment_id: int) -> str:
    return f"MC{appointment_id}T{int(time.time())}"


def _payment_url(payment: Payment) -> str:
    if PAYMENT_MODE == "vnpay":
        if payment.txn_ref is None:
            raise ValueError("VNPay payment requires a transaction reference")
        return vnpay.build_payment_url(payment.txn_ref, payment.amount, payment.description)
    # URL tương đối: trình duyệt tự dùng đúng host đang truy cập (localhost hoặc ngrok)
    return f"/api/payments/mock/pay/{payment.txn_ref}"


def _redirect_to_frontend(payment: Payment | None, outcome: str) -> RedirectResponse:
    suffix = f"&appointment={payment.appointment_id}" if payment else ""
    return RedirectResponse(url=f"/?payment={outcome}{suffix}", status_code=303)


# ------------------------------------------------------------------ internal API
@app.post(
    "/internal/payments",
    response_model=schemas.CreatePaymentOut,
    status_code=201,
    tags=["internal"],
    dependencies=[Depends(require_internal)],
)
def create_payment(body: schemas.CreatePaymentIn, db: Session = Depends(get_db)):
    """Tạo giao dịch cho lịch hẹn (hoặc làm mới link cho giao dịch PENDING/FAILED - get-or-create)."""
    payment = db.scalar(select(Payment).where(Payment.appointment_id == body.appointment_id))
    if payment is None:
        payment = Payment(
            appointment_id=body.appointment_id,
            user_id=body.user_id,
            amount=body.amount,
            description=body.description,
            method=PAYMENT_MODE.upper(),
        )
        db.add(payment)
    elif payment.status in (PaymentStatus.SUCCESS, PaymentStatus.REFUNDED, PaymentStatus.CANCELLED):
        raise HTTPException(status_code=409, detail=f"Giao dịch đang ở trạng thái {payment.status}, không thể thanh toán lại")
    payment.status = PaymentStatus.PENDING
    payment.txn_ref = _new_txn_ref(body.appointment_id)  # mỗi lần thanh toán dùng mã tham chiếu mới
    db.commit()
    return schemas.CreatePaymentOut(
        payment_id=payment.id, status=payment.status, amount=payment.amount, payment_url=_payment_url(payment)
    )


@app.post("/internal/payments/{appointment_id}/void", tags=["internal"], dependencies=[Depends(require_internal)])
def void_payment(appointment_id: int, db: Session = Depends(get_db)):
    """Hủy giao dịch đang chờ (PENDING/FAILED -> CANCELLED) hoặc hoàn tiền (SUCCESS -> REFUNDED). Idempotent."""
    payment = db.scalar(select(Payment).where(Payment.appointment_id == appointment_id))
    if payment is None:
        raise HTTPException(status_code=404, detail="Không có giao dịch cho lịch hẹn này")
    if payment.status in (PaymentStatus.PENDING, PaymentStatus.FAILED):
        payment.status = PaymentStatus.CANCELLED
        payment.txn_ref = None  # vô hiệu hóa link thanh toán cũ
    elif payment.status == PaymentStatus.SUCCESS:
        payment.status = PaymentStatus.REFUNDED
    else:
        return {"payment_id": payment.id, "status": payment.status}
    db.commit()
    PAYMENTS_TOTAL.labels(status=payment.status).inc()
    return {"payment_id": payment.id, "status": payment.status}


# ------------------------------------------------------------------ public API (đã xác thực)
@app.get("/payments/me", response_model=list[schemas.PaymentOut], tags=["payments"])
def my_payments(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc())
    ).all()


@app.get("/payments/doctor", response_model=list[schemas.DoctorPaymentOut], tags=["payments"])
def doctor_payments(
    status: str | None = None,
    user: CurrentUser = Depends(require_roles("doctor")),
    db: Session = Depends(get_db),
):
    """Bác sĩ chỉ xem giao dịch của các lịch khám của CHÍNH MÌNH (admin xem tất cả ở GET /payments)."""
    patients = doctor_appointments(user.id)
    if not patients:
        return []
    query = select(Payment).where(Payment.appointment_id.in_(patients.keys())).order_by(Payment.created_at.desc())
    if status:
        query = query.where(Payment.status == status.upper())
    return [
        schemas.DoctorPaymentOut.model_validate(p).model_copy(update={"patient_name": patients.get(p.appointment_id)})
        for p in db.scalars(query).all()
    ]


@app.get("/payments", response_model=list[schemas.PaymentOut], tags=["admin"])
def all_payments(
    status: str | None = None,
    _: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    query = select(Payment).order_by(Payment.created_at.desc())
    if status:
        query = query.where(Payment.status == status.upper())
    return db.scalars(query).all()


# ------------------------------------------------------------------ VNPay callbacks (công khai)
@app.get("/payments/vnpay/return", tags=["vnpay"])
def vnpay_return(request: Request, db: Session = Depends(get_db)):
    """Trình duyệt người dùng được VNPay chuyển về đây sau khi thanh toán."""
    query = dict(request.query_params)
    if not vnpay.verify(query):
        return _redirect_to_frontend(None, "invalid")
    payment = db.scalar(select(Payment).where(Payment.txn_ref == query.get("vnp_TxnRef")))
    if payment is None or int(query.get("vnp_Amount", "0")) != payment.amount * 100:
        return _redirect_to_frontend(payment, "invalid")
    success = query.get("vnp_ResponseCode") == "00" and query.get("vnp_TransactionStatus", "00") == "00"
    apply_result(db, payment, success, query.get("vnp_TransactionNo"), query.get("vnp_ResponseCode"))
    outcome = {"SUCCESS": "success", "REFUNDED": "refunded"}.get(payment.status, "failed")
    return _redirect_to_frontend(payment, outcome)


@app.get("/payments/vnpay/ipn", tags=["vnpay"])
def vnpay_ipn(request: Request, db: Session = Depends(get_db)):
    """VNPay (server-to-server) thông báo kết quả. Phản hồi theo đặc tả RspCode của VNPay."""
    query = dict(request.query_params)
    if not vnpay.verify(query):
        return JSONResponse({"RspCode": "97", "Message": "Invalid signature"})
    payment = db.scalar(select(Payment).where(Payment.txn_ref == query.get("vnp_TxnRef")))
    if payment is None:
        return JSONResponse({"RspCode": "01", "Message": "Order not found"})
    if int(query.get("vnp_Amount", "0")) != payment.amount * 100:
        return JSONResponse({"RspCode": "04", "Message": "Invalid amount"})
    if payment.status != PaymentStatus.PENDING:
        return JSONResponse({"RspCode": "02", "Message": "Order already confirmed"})
    success = query.get("vnp_ResponseCode") == "00" and query.get("vnp_TransactionStatus", "00") == "00"
    apply_result(db, payment, success, query.get("vnp_TransactionNo"), query.get("vnp_ResponseCode"))
    return JSONResponse({"RspCode": "00", "Message": "Confirm Success"})


# ------------------------------------------------------------------ Mock gateway (demo)
_MOCK_PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Cổng thanh toán giả lập</title>
<style>body{{font-family:system-ui,sans-serif;background:#f1f5f9;display:grid;place-items:center;min-height:100vh;margin:0}}
.card{{background:#fff;padding:32px;border-radius:16px;box-shadow:0 10px 30px #0001;max-width:380px;width:90%;text-align:center}}
h1{{font-size:20px;margin:0 0 4px}} .amt{{font-size:32px;font-weight:700;color:#0f766e;margin:16px 0}}
a{{display:block;padding:12px;border-radius:10px;text-decoration:none;font-weight:600;margin-top:10px;color:#fff}}
.ok{{background:#0f766e}} .no{{background:#b91c1c}} small{{color:#64748b}}</style></head><body><div class="card">
<h1>Cổng thanh toán giả lập</h1><small>(PAYMENT_MODE=mock · dùng để demo)</small>
<p>{description}</p><div class="amt">{amount} đ</div>
<a class="ok" href="/api/payments/mock/confirm/{txn_ref}?result=success">Thanh toán thành công</a>
<a class="no" href="/api/payments/mock/confirm/{txn_ref}?result=failed">Thanh toán thất bại</a>
</div></body></html>"""


def _require_mock() -> None:
    if PAYMENT_MODE != "mock":
        raise HTTPException(status_code=404, detail="Cổng thanh toán giả lập đang tắt")


@app.get("/payments/mock/pay/{txn_ref}", response_class=HTMLResponse, tags=["mock"], dependencies=[Depends(_require_mock)])
def mock_pay_page(txn_ref: str, db: Session = Depends(get_db)):
    payment = db.scalar(select(Payment).where(Payment.txn_ref == txn_ref))
    if payment is None or payment.status != PaymentStatus.PENDING:
        raise HTTPException(status_code=404, detail="Giao dịch không tồn tại hoặc không còn hiệu lực")
    return _MOCK_PAGE.format(
        description=payment.description, amount=f"{payment.amount:,}".replace(",", "."), txn_ref=payment.txn_ref
    )


@app.get("/payments/mock/confirm/{txn_ref}", tags=["mock"], dependencies=[Depends(_require_mock)])
def mock_confirm(txn_ref: str, result: str = "success", db: Session = Depends(get_db)):
    payment = db.scalar(select(Payment).where(Payment.txn_ref == txn_ref))
    if payment is None:
        return _redirect_to_frontend(None, "invalid")
    success = result == "success"
    apply_result(db, payment, success, provider_txn_no=f"MOCK{payment.id}", code="00" if success else "24")
    outcome = {"SUCCESS": "success", "REFUNDED": "refunded"}.get(payment.status, "failed")
    return _redirect_to_frontend(payment, outcome)


# Đặt cuối để "/payments/me" và các route tĩnh không bị "/payments/{id}" bắt nhầm
@app.get("/payments/{payment_id}", response_model=schemas.PaymentOut, tags=["payments"])
def get_payment(payment_id: int, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    payment = db.get(Payment, payment_id)
    if payment is None or (user.role != "admin" and payment.user_id != user.id):
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch")
    return payment