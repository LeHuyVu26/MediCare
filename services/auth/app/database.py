"""Kết nối CSDL riêng của service (PostgreSQL trong Docker, SQLite khi chạy test)."""
import logging
import time

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

logger = logging.getLogger(__name__)

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(retries: int = 30, delay: float = 2.0) -> None:
    """Tạo bảng; thử lại nếu CSDL chưa sẵn sàng."""
    from . import models  # noqa: F401  (đảm bảo models được đăng ký với Base)

    for attempt in range(1, retries + 1):
        try:
            Base.metadata.create_all(bind=engine)
            return
        except OperationalError:
            if attempt == retries:
                raise
            logger.warning("CSDL chưa sẵn sàng, thử lại (%s/%s)...", attempt, retries)
            time.sleep(delay)


def ensure_schema() -> None:
    """Migration nhẹ: DB tạo từ phiên bản cũ chưa có cột users.is_verified -> thêm cột,
    coi các tài khoản đã có là đã xác minh (không khóa người dùng cũ)."""
    columns = {c["name"] for c in inspect(engine).get_columns("users")}
    if "is_verified" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN is_verified BOOLEAN NOT NULL DEFAULT TRUE"))
        logger.info("Đã thêm cột users.is_verified (tài khoản cũ được coi là đã xác minh)")
