import os
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite:///./test_appointment.db"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-1234"
os.environ["INTERNAL_API_KEY"] = "test-internal"
os.environ["ENABLE_WORKER"] = "false"
os.environ["HTTP_RETRIES"] = "0"
if os.path.exists("test_appointment.db"):
    os.remove("test_appointment.db")

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import clients  # noqa: E402
from app.main import app  # noqa: E402

INTERNAL = {"X-Internal-Key": "test-internal"}


def token(user_id: int, role: str, name: str = "User") -> dict:
    payload = {"sub": str(user_id), "role": role, "email": f"u{user_id}@t.vn", "name": f"{name} {user_id}",
               "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    return {"Authorization": "Bearer " + jwt.encode(payload, os.environ["JWT_SECRET"], algorithm="HS256")}


class FakeBackends:
    """Thay Doctor/Payment Service bằng bản giả để test cô lập Appointment Service."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.booked: set[int] = set()
        self.released: list[int] = []
        self.voided: list[int] = []
        self.payment_fails = False
        self.hours_ahead = 72  # giờ khám cách hiện tại bao nhiêu giờ

    def reserve(self, slot_id):
        if slot_id in self.booked:
            raise clients.DownstreamError(409, "Khung giờ đã có người đặt")
        if slot_id == 404:
            raise clients.DownstreamError(404, "Không tìm thấy khung giờ")
        self.booked.add(slot_id)
        start = datetime.now() + timedelta(hours=self.hours_ahead)
        return {"slot_id": slot_id, "doctor_id": 1, "doctor_user_id": 2, "doctor_name": "BS. Test",
                "specialty_name": "Tim mạch", "consultation_fee": 300000,
                "start_time": start.isoformat(), "end_time": (start + timedelta(minutes=30)).isoformat()}

    def release(self, slot_id):
        self.booked.discard(slot_id)
        self.released.append(slot_id)
        return {"released": True}

    def create_payment(self, appointment_id, user_id, amount, description):
        if self.payment_fails:
            raise clients.DownstreamError(503, "Payment down")
        return {"payment_id": appointment_id * 10, "status": "PENDING", "amount": amount,
                "payment_url": f"/api/payments/mock/pay/MC{appointment_id}"}

    def void(self, appointment_id):
        self.voided.append(appointment_id)
        return {"status": "CANCELLED"}


@pytest.fixture()
def fake(monkeypatch):
    f = FakeBackends()
    monkeypatch.setattr(clients, "reserve_slot", f.reserve)
    monkeypatch.setattr(clients, "release_slot", f.release)
    monkeypatch.setattr(clients, "create_payment", f.create_payment)
    monkeypatch.setattr(clients, "void_payment", f.void)
    return f


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
