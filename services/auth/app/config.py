import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./auth_dev.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me-dev-secret-change-me")
JWT_ALGORITHM = "HS256"
INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "dev-internal-key")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "120"))

# Tài khoản mặc định (seed khi khởi động)
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@medicare.vn")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@123")
SEED_DEMO_DATA = os.getenv("SEED_DEMO_DATA", "true").lower() == "true"

# --- Xác minh email bằng OTP
OTP_EXPIRE_MINUTES = int(os.getenv("OTP_EXPIRE_MINUTES", "10"))     # mã có hiệu lực bao lâu
OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))          # số lần nhập sai tối đa / mã
OTP_RESEND_SECONDS = int(os.getenv("OTP_RESEND_SECONDS", "60"))     # khoảng cách tối thiểu giữa 2 lần gửi

# --- Gửi email (Gmail SMTP + App Password)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))                      # 587 = STARTTLS, 465 = SSL
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").replace(" ", "")     # App Password hay bị dán kèm khoảng trắng
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
# smtp   : gửi mail thật
# console: không gửi, chỉ ghi mã OTP vào log (dùng khi dev/test, chưa có tài khoản SMTP)
# để trống -> tự chọn: có SMTP_USER + SMTP_PASSWORD thì "smtp", ngược lại "console"
EMAIL_MODE = os.getenv("EMAIL_MODE", "").lower() or ("smtp" if SMTP_USER and SMTP_PASSWORD else "console")