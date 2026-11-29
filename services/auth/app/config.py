import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./auth_dev.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me-dev-secret-change-me")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "120"))

# Tài khoản mặc định (seed khi khởi động)
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@medicare.vn")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@123")
SEED_DEMO_DATA = os.getenv("SEED_DEMO_DATA", "true").lower() == "true"
