import os
import time
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite:///./test_doctor.db"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-1234"
os.environ["INTERNAL_API_KEY"] = "test-internal"
os.environ["SEED_DEMO_DATA"] = "false"
if os.path.exists("test_doctor.db"):
    os.remove("test_doctor.db")

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

INTERNAL = {"X-Internal-Key": "test-internal"}


def token(user_id: int, role: str) -> dict:
    payload = {"sub": str(user_id), "role": role, "email": f"u{user_id}@t.vn", "name": f"User {user_id}",
               "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    return {"Authorization": "Bearer " + jwt.encode(payload, os.environ["JWT_SECRET"], algorithm="HS256")}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
