import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Gmail: phần tên 6-30 ký tự, chỉ gồm chữ cái, số và dấu chấm; không bắt đầu/kết thúc bằng dấu chấm,
# không có hai dấu chấm liên tiếp.
_GMAIL_LOCAL_RE = re.compile(r"^[a-z0-9]+(\.[a-z0-9]+)*$")


def _normalize_email(v: str) -> str:
    v = v.strip().lower()
    if not _EMAIL_RE.match(v):
        raise ValueError("Email không hợp lệ")
    return v


def _normalize_gmail(v: str) -> str:
    v = v.strip().lower()
    local, sep, domain = v.partition("@")
    if not sep or domain != "gmail.com":
        raise ValueError("Email phải có đuôi @gmail.com")
    if not 6 <= len(local) <= 30 or not _GMAIL_LOCAL_RE.match(local):
        raise ValueError(
            "Địa chỉ Gmail không hợp lệ (6-30 ký tự, chỉ gồm chữ cái, số và dấu chấm, "
            "không bắt đầu/kết thúc bằng dấu chấm)"
        )
    return v


class RegisterIn(BaseModel):
    """Bệnh nhân tự đăng ký: họ tên + Gmail + mật khẩu."""

    full_name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=6, max_length=72)

    @field_validator("full_name")
    @classmethod
    def _check_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Họ tên quá ngắn")
        return v

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _normalize_gmail(v)


class AdminCreateUserIn(BaseModel):
    """Admin tạo tài khoản (bác sĩ/admin): không bắt buộc Gmail."""

    full_name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=6, max_length=72)
    role: Literal["patient", "doctor", "admin"] = "patient"

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _normalize_email(v)


class LoginIn(BaseModel):
    email: str
    password: str


class UpdateProfileIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    is_verified: bool
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class InternalAccountIn(BaseModel):
    """Doctor Service nhờ Auth tạo tài khoản đăng nhập cho bác sĩ mới (role luôn là doctor)."""

    email: str
    password: str = Field(min_length=6, max_length=72)
    full_name: str = Field(min_length=2, max_length=120)

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _normalize_email(v)


class RegisterOut(BaseModel):
    email: str
    verification_required: bool = True
    otp_expires_in: int      # giây
    resend_after: int        # giây phải đợi trước khi được gửi lại mã


class VerifyEmailIn(BaseModel):
    email: str
    code: str = Field(pattern=r"^\d{6}$")

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _normalize_email(v)


class ResendOtpIn(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _normalize_email(v)


class MessageOut(BaseModel):
    message: str
    resend_after: int = 0
