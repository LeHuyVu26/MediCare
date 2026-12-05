"""MediCare - Auth Service: đăng ký, đăng nhập, cấp JWT, phân quyền (patient/doctor/admin)."""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Response
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from datetime import datetime

from . import mailer, models, otp, schemas
from .config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    OTP_EXPIRE_MINUTES,
    OTP_MAX_ATTEMPTS,
    OTP_RESEND_SECONDS,
    SEED_DEMO_DATA,
)
from .database import SessionLocal, ensure_schema, get_db, init_db
from .security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_internal,
    require_roles,
    verify_password,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [auth] %(message)s")
logger = logging.getLogger("auth")


def seed_users() -> None:
    """Seed theo thứ tự cố định: admin=id 1, bác sĩ demo=id 2, bệnh nhân demo=id 3."""
    with SessionLocal() as db:
        seeds = [(ADMIN_EMAIL, ADMIN_PASSWORD, "Quản trị viên", "admin")]
        if SEED_DEMO_DATA:
            seeds += [
                ("doctor@gmail.com", "doctor123", "BS. Nguyễn Văn An", "doctor"),
                ("patient@gmail.com", "patient123", "Bệnh Nhân", "patient"),
            ]
        for email, password, name, role in seeds:
            if db.scalar(select(models.User).where(models.User.email == email)) is None:
                db.add(models.User(email=email, password_hash=hash_password(password), full_name=name, role=role, is_verified=True))
                db.commit()
                logger.info("Đã seed tài khoản %s (%s)", email, role)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    ensure_schema()
    seed_users()
    yield


app = FastAPI(
    title="MediCare - Auth Service",
    version="1.0.0",
    description="Xác thực & phân quyền. Cấp JWT (HS256) mà các service khác tự xác minh bằng chung secret.",
    lifespan=lifespan,
)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "auth"}


def _send_otp(db: Session, user: models.User) -> None:
    """Sinh mã mới và gửi email. Gửi lỗi -> 503 (tài khoản vẫn còn, bệnh nhân bấm 'Gửi lại mã')."""
    code = otp.issue(db, user)
    try:
        mailer.send_otp_email(user.email, user.full_name, code)
    except mailer.MailError:
        otp.mark_send_failed(db, user)
        raise HTTPException(
            status_code=503,
            detail="Không gửi được email xác minh. Vui lòng bấm 'Gửi lại mã' sau ít phút.",
        )


@app.post("/auth/register", response_model=schemas.RegisterOut, status_code=201, tags=["auth"])
def register(body: schemas.RegisterIn, db: Session = Depends(get_db)):
    """Bệnh nhân tự đăng ký (role luôn là patient). Tài khoản chưa dùng được cho tới khi xác minh OTP gửi về Gmail.

    Email đã đăng ký nhưng CHƯA xác minh thì được đăng ký lại (ghi đè họ tên/mật khẩu, gửi mã mới),
    để người nhập nhầm hoặc bị người khác dùng trước địa chỉ này không bị khóa mất email.
    """
    user = db.scalar(select(models.User).where(models.User.email == body.email))
    if user is not None:
        if user.is_verified:
            raise HTTPException(status_code=409, detail="Email đã được đăng ký")
        wait = otp.resend_wait_seconds(otp.get_otp(db, user))
        if wait:
            raise HTTPException(status_code=429, detail=f"Vui lòng đợi {wait} giây rồi thử lại")
        user.full_name = body.full_name
        user.password_hash = hash_password(body.password)
        db.commit()
    else:
        user = models.User(
            email=body.email,
            password_hash=hash_password(body.password),
            full_name=body.full_name,
            role="patient",
            is_verified=False,
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="Email đã được đăng ký")
    _send_otp(db, user)
    return schemas.RegisterOut(
        email=user.email, otp_expires_in=OTP_EXPIRE_MINUTES * 60, resend_after=OTP_RESEND_SECONDS
    )


@app.post("/auth/verify-email", response_model=schemas.TokenOut, tags=["auth"])
def verify_email(body: schemas.VerifyEmailIn, db: Session = Depends(get_db)):
    """Nhập mã OTP: đúng -> kích hoạt tài khoản và đăng nhập luôn (trả JWT)."""
    invalid = HTTPException(status_code=400, detail="Mã xác minh không hợp lệ hoặc đã hết hạn")
    user = db.scalar(select(models.User).where(models.User.email == body.email))
    if user is None or user.is_verified or not user.is_active:
        raise invalid
    record = otp.get_otp(db, user)
    if record is None:
        raise invalid
    if record.expires_at < datetime.now():
        raise HTTPException(status_code=400, detail="Mã đã hết hạn, vui lòng bấm 'Gửi lại mã'")
    if record.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Nhập sai quá nhiều lần, vui lòng bấm 'Gửi lại mã' để lấy mã mới")
    if not otp.matches(user, record, body.code):
        record.attempts += 1
        db.commit()
        left = OTP_MAX_ATTEMPTS - record.attempts
        detail = f"Mã xác minh không đúng (còn {left} lần thử)" if left > 0 else "Nhập sai quá nhiều lần, vui lòng bấm 'Gửi lại mã' để lấy mã mới"
        raise HTTPException(status_code=400, detail=detail)
    user.is_verified = True
    db.delete(record)
    db.commit()
    return schemas.TokenOut(
        access_token=create_access_token(user),
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=schemas.UserOut.model_validate(user),
    )


@app.post("/auth/resend-otp", response_model=schemas.MessageOut, tags=["auth"])
def resend_otp(body: schemas.ResendOtpIn, db: Session = Depends(get_db)):
    """Gửi lại mã (mã cũ bị vô hiệu). Luôn trả thông báo chung để không lộ email nào đã đăng ký."""
    generic = schemas.MessageOut(message="Nếu email đang chờ xác minh, một mã mới đã được gửi.", resend_after=OTP_RESEND_SECONDS)
    user = db.scalar(select(models.User).where(models.User.email == body.email))
    if user is None or user.is_verified or not user.is_active:
        return generic
    wait = otp.resend_wait_seconds(otp.get_otp(db, user))
    if wait:
        raise HTTPException(status_code=429, detail=f"Vui lòng đợi {wait} giây rồi gửi lại mã")
    _send_otp(db, user)
    return generic


@app.post("/auth/login", response_model=schemas.TokenOut, tags=["auth"])
def login(body: schemas.LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == body.email.strip().lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng")
    if not user.is_verified:  # kiểm tra SAU khi đúng mật khẩu để không lộ trạng thái tài khoản cho người lạ
        raise HTTPException(
            status_code=403,
            detail={"code": "EMAIL_NOT_VERIFIED", "message": "Email chưa được xác minh. Hãy nhập mã OTP đã gửi về Gmail của bạn."},
        )
    return schemas.TokenOut(
        access_token=create_access_token(user),
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=schemas.UserOut.model_validate(user),
    )


@app.get("/auth/me", response_model=schemas.UserOut, tags=["auth"])
def me(user: models.User = Depends(get_current_user)):
    return user


@app.put("/auth/me", response_model=schemas.UserOut, tags=["auth"])
def update_me(
    body: schemas.UpdateProfileIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.full_name is not None:
        user.full_name = body.full_name.strip()
    db.add(user)
    db.commit()
    return user


@app.get("/auth/users", response_model=list[schemas.UserOut], tags=["admin"])
def list_users(
    role: str | None = None,
    _: models.User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    query = select(models.User).order_by(models.User.id)
    if role:
        query = query.where(models.User.role == role)
    return db.scalars(query).all()


@app.post("/auth/users", response_model=schemas.UserOut, status_code=201, tags=["admin"])
def admin_create_user(
    body: schemas.AdminCreateUserIn,
    _: models.User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Admin tạo tài khoản với role bất kỳ (vd: tài khoản cho bác sĩ)."""
    user = models.User(
        email=body.email,
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
        role=body.role,
        is_verified=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email đã được đăng ký")
    return user


# ------------------------------------------------------------------ nội bộ (service-to-service)
@app.post(
    "/internal/users",
    response_model=schemas.UserOut,
    status_code=201,
    tags=["internal"],
    dependencies=[Depends(require_internal)],
)
def internal_create_doctor_account(body: schemas.InternalAccountIn, db: Session = Depends(get_db)):
    """Doctor Service gọi khi admin thêm bác sĩ: tạo luôn tài khoản đăng nhập (role=doctor, đã xác minh)."""
    user = models.User(
        email=body.email,
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
        role="doctor",
        is_verified=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email đã được đăng ký")
    db.refresh(user)
    return user


@app.delete(
    "/internal/users/{user_id}",
    status_code=204,
    tags=["internal"],
    dependencies=[Depends(require_internal)],
)
def internal_delete_doctor_account(user_id: int, db: Session = Depends(get_db)):
    """Bù trừ (saga): Doctor Service lưu hồ sơ bác sĩ thất bại -> xóa tài khoản vừa tạo. Idempotent; chỉ xóa role doctor."""
    user = db.get(models.User, user_id)
    if user is not None:
        if user.role != "doctor":
            raise HTTPException(status_code=403, detail="Chỉ được xóa tài khoản bác sĩ")
        db.delete(user)
        db.commit()
    return Response(status_code=204)