"""Sinh / kiểm tra mã OTP xác minh email. Mã không lưu rõ, chỉ lưu HMAC-SHA256."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import JWT_SECRET, OTP_EXPIRE_MINUTES, OTP_RESEND_SECONDS
from .models import EmailOtp, User

_LONG_AGO = datetime(2000, 1, 1)


def _hash(user_id: int, code: str) -> str:
    return hmac.new(JWT_SECRET.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def get_otp(db: Session, user: User) -> EmailOtp | None:
    return db.scalar(select(EmailOtp).where(EmailOtp.user_id == user.id))


def resend_wait_seconds(otp: EmailOtp | None) -> int:
    """Còn phải đợi bao nhiêu giây mới được gửi lại mã (0 = được gửi)."""
    if otp is None:
        return 0
    wait = OTP_RESEND_SECONDS - (datetime.now() - otp.sent_at).total_seconds()
    return max(0, int(wait) + (1 if wait % 1 else 0))


def issue(db: Session, user: User) -> str:
    """Tạo mã mới (vô hiệu mã cũ) và trả về mã rõ để gửi email."""
    code = f"{secrets.randbelow(10**6):06d}"
    now = datetime.now()
    otp = get_otp(db, user)
    if otp is None:
        otp = EmailOtp(user_id=user.id)
        db.add(otp)
    otp.code_hash = _hash(user.id, code)
    otp.expires_at = now + timedelta(minutes=OTP_EXPIRE_MINUTES)
    otp.sent_at = now
    otp.attempts = 0
    db.commit()
    return code


def mark_send_failed(db: Session, user: User) -> None:
    """Gửi mail lỗi -> cho phép gửi lại ngay, không bắt chờ cooldown."""
    otp = get_otp(db, user)
    if otp is not None:
        otp.sent_at = _LONG_AGO
        db.commit()


def matches(user: User, otp: EmailOtp, code: str) -> bool:
    return hmac.compare_digest(otp.code_hash, _hash(user.id, code))
