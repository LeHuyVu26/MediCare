"""Gửi email xác minh (OTP) qua SMTP của Gmail."""
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from .config import (
    EMAIL_MODE,
    OTP_EXPIRE_MINUTES,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USER,
)

logger = logging.getLogger(__name__)


class MailError(Exception):
    """Không gửi được email (SMTP lỗi/chưa cấu hình)."""


def send_otp_email(to: str, name: str, code: str) -> None:
    if EMAIL_MODE == "console":
        logger.warning("[EMAIL_MODE=console] Mã OTP của %s là %s (không gửi email thật)", to, code)
        return
    if not (SMTP_USER and SMTP_PASSWORD):
        raise MailError("Chưa cấu hình SMTP_USER / SMTP_PASSWORD")

    msg = EmailMessage()
    msg["Subject"] = f"[MediCare] Mã xác minh email: {code}"
    msg["From"] = formataddr(("MediCare", SMTP_FROM))
    msg["To"] = to
    msg.set_content(
        f"Xin chào {name},\n\nMã xác minh email MediCare của bạn là: {code}\n"
        f"Mã có hiệu lực trong {OTP_EXPIRE_MINUTES} phút. Tuyệt đối không chia sẻ mã này cho ai.\n\n"
        "Nếu bạn không đăng ký tài khoản MediCare, hãy bỏ qua email này."
    )
    msg.add_alternative(
        f"""<div style="font-family:system-ui,sans-serif;max-width:420px;margin:auto">
<h2 style="color:#0f766e">MediCare</h2>
<p>Xin chào <b>{escape(name)}</b>,</p>
<p>Mã xác minh email của bạn là:</p>
<p style="font-size:32px;font-weight:700;letter-spacing:8px;background:#f1f5f9;padding:12px;text-align:center;border-radius:8px">{code}</p>
<p>Mã có hiệu lực trong {OTP_EXPIRE_MINUTES} phút. Tuyệt đối không chia sẻ mã này cho ai.</p>
<p style="color:#64748b;font-size:13px">Nếu bạn không đăng ký tài khoản MediCare, hãy bỏ qua email này.</p></div>""",
        subtype="html",
    )
    try:
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=10, context=ssl.create_default_context()) as smtp:
                smtp.login(SMTP_USER, SMTP_PASSWORD)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(SMTP_USER, SMTP_PASSWORD)
                smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        logger.error("Gửi email tới %s thất bại: %s", to, exc)
        raise MailError(str(exc)) from exc
