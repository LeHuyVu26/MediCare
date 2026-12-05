import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./appointment_dev.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me-dev-secret-change-me")
JWT_ALGORITHM = "HS256"
INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "dev-internal-key")

DOCTOR_SERVICE_URL = os.getenv("DOCTOR_SERVICE_URL", "http://doctor-service:8000")
PAYMENT_SERVICE_URL = os.getenv("PAYMENT_SERVICE_URL", "http://payment-service:8000")

# Quy tắc nghiệp vụ
PAYMENT_TIMEOUT_MINUTES = int(os.getenv("PAYMENT_TIMEOUT_MINUTES", "15"))   # hết hạn giữ chỗ nếu chưa thanh toán
CANCEL_BEFORE_HOURS = int(os.getenv("CANCEL_BEFORE_HOURS", "2"))           # chỉ được hủy lịch đã xác nhận trước giờ khám N giờ
MAX_PENDING_PER_PATIENT = int(os.getenv("MAX_PENDING_PER_PATIENT", "3"))   # tối đa lịch chờ thanh toán / bệnh nhân

# Giao tiếp giữa các service
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))
HTTP_RETRIES = int(os.getenv("HTTP_RETRIES", "2"))

# Worker nền (hết hạn thanh toán + dọn dẹp bù trừ)
ENABLE_WORKER = os.getenv("ENABLE_WORKER", "true").lower() == "true"
WORKER_INTERVAL_SECONDS = int(os.getenv("WORKER_INTERVAL_SECONDS", "30"))
