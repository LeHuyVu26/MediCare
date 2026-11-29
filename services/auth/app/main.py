"""MediCare - Auth Service: đăng ký, đăng nhập, cấp JWT, phân quyền (patient/doctor/admin)."""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, schemas
from .config import ACCESS_TOKEN_EXPIRE_MINUTES, ADMIN_EMAIL, ADMIN_PASSWORD, SEED_DEMO_DATA
from .database import SessionLocal, get_db, init_db
from .security import (
    create_access_token,
    get_current_user,
    hash_password,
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
                ("doctor@medicare.vn", "Doctor@123", "BS. Nguyễn Văn An", "doctor"),
                ("patient@medicare.vn", "Patient@123", "Trần Thị Bệnh Nhân", "patient"),
            ]
        for email, password, name, role in seeds:
            if db.scalar(select(models.User).where(models.User.email == email)) is None:
                db.add(models.User(email=email, password_hash=hash_password(password), full_name=name, role=role))
                db.commit()
                logger.info("Đã seed tài khoản %s (%s)", email, role)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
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


@app.post("/auth/register", response_model=schemas.UserOut, status_code=201, tags=["auth"])
def register(body: schemas.RegisterIn, db: Session = Depends(get_db)):
    """Bệnh nhân tự đăng ký (role luôn là patient)."""
    user = models.User(
        email=body.email,
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
        phone=body.phone,
        role="patient",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email đã được đăng ký")
    return user


@app.post("/auth/login", response_model=schemas.TokenOut, tags=["auth"])
def login(body: schemas.LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == body.email.strip().lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng")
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
    if body.phone is not None:
        user.phone = body.phone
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
        phone=body.phone,
        role=body.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email đã được đăng ký")
    return user
