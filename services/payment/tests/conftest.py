import os
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite:///./test_payment.db"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-1234"
os.environ["INTERNAL_API_KEY"] = "test-internal"
os.environ["PAYMENT_MODE"] = "mock"
os.environ["VNPAY_TMN_CODE"] = "TESTCODE"
os.environ["VNPAY_HASH_SECRET"] = "TESTSECRET"
os.environ["ENABLE_WORKER"] = "false"
if os.path.exists("test_payment.db"):
    os.remove("test_payment.db")

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import service  # noqa: E402
from app.main import app  # noqa: E402

INTERNAL = {"X-Internal-Key": "test-internal"}


def token(user_id: int, role: str) -> dict:
    payload = {"sub": str(user_id), "role": role, "email": "t@t.vn", "name": "T",
               "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    return {"Authorization": "Bearer " + jwt.encode(payload, os.environ["JWT_SECRET"], algorithm="HS256")}


class FakeResponse:
    def __init__(self, status_code=200, data=None):
        self.status_code, self._data = status_code, data or {"accepted": True}

    def json(self):
        return self._data


@pytest.fixture()
def appointment_service(monkeypatch):
    """Giả lập Appointment Service. calls ghi lại các thông báo đã gửi."""
    state = {"calls": [], "response": FakeResponse()}

    def fake_post(url, json=None, headers=None, timeout=None):
        state["calls"].append((url, json))
        if isinstance(state["response"], Exception):
            raise state["response"]
        return state["response"]

    monkeypatch.setattr(service.httpx, "post", fake_post)
    return state


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
