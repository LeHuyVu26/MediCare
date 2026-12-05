import os

os.environ["DATABASE_URL"] = "sqlite:///./test_auth.db"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-1234"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["INTERNAL_API_KEY"] = "test-internal"
os.environ["EMAIL_MODE"] = "console"      # không gửi mail thật khi test
os.environ["OTP_RESEND_SECONDS"] = "60"
os.environ["OTP_MAX_ATTEMPTS"] = "5"
if os.path.exists("test_auth.db"):
    os.remove("test_auth.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import mailer  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # chạy lifespan: tạo bảng + seed admin
        yield c


@pytest.fixture()
def outbox(monkeypatch):
    """Thay hàm gửi mail: gom các email 'đã gửi' vào list để test đọc mã OTP."""
    sent: list[dict] = []
    monkeypatch.setattr(mailer, "send_otp_email", lambda to, name, code: sent.append({"to": to, "name": name, "code": code}))
    return sent


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def register(client, email, password="secret123", name="Nguyen Van An"):
    return client.post("/auth/register", json={"email": email, "password": password, "full_name": name})


def register_and_verify(client, outbox, email, password="secret123", name="Nguyen Van An"):
    assert register(client, email, password, name).status_code == 201
    r = client.post("/auth/verify-email", json={"email": email.lower(), "code": outbox[-1]["code"]})
    assert r.status_code == 200, r.text
    return r.json()


def expire_resend_cooldown(email):
    """Giả lập đã qua thời gian chờ gửi lại."""
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import EmailOtp, User

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        row = db.scalar(select(EmailOtp).where(EmailOtp.user_id == user.id))
        assert row is not None
        row.sent_at = datetime.now() - timedelta(minutes=5)
        db.commit()