import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./payment_dev.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me-dev-secret-change-me")
JWT_ALGORITHM = "HS256"
INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "dev-internal-key")
APPOINTMENT_SERVICE_URL = os.getenv("APPOINTMENT_SERVICE_URL", "http://appointment-service:8000")

# mock  : trang thanh toán giả lập ngay trong hệ thống (demo không cần tài khoản cổng thanh toán)
# vnpay : tích hợp VNPay Sandbox thật (cần VNPAY_TMN_CODE + VNPAY_HASH_SECRET)
PAYMENT_MODE = os.getenv("PAYMENT_MODE", "mock").lower()

# URL công khai của hệ thống (ngrok) - dùng làm vnp_ReturnUrl
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8080").rstrip("/")

VNPAY_TMN_CODE = os.getenv("VNPAY_TMN_CODE", "")
VNPAY_HASH_SECRET = os.getenv("VNPAY_HASH_SECRET", "")
VNPAY_URL = os.getenv("VNPAY_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")

HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))
ENABLE_WORKER = os.getenv("ENABLE_WORKER", "true").lower() == "true"
WORKER_INTERVAL_SECONDS = int(os.getenv("WORKER_INTERVAL_SECONDS", "30"))
