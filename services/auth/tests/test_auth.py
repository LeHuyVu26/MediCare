from conftest import login

PATIENT = {"email": "An@Example.com", "password": "secret123", "full_name": "Nguyen Van An", "phone": "0900000000"}


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_register_ok_and_role_is_patient(client):
    r = client.post("/auth/register", json=PATIENT)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "an@example.com"  # email được chuẩn hóa
    assert body["role"] == "patient"
    assert "password" not in body and "password_hash" not in body


def test_register_duplicate_email_conflict(client):
    assert client.post("/auth/register", json=PATIENT).status_code == 409


def test_register_validation(client):
    bad = {**PATIENT, "email": "khong-hop-le"}
    assert client.post("/auth/register", json=bad).status_code == 422
    short = {**PATIENT, "email": "x@y.vn", "password": "123"}
    assert client.post("/auth/register", json=short).status_code == 422


def test_login_success_returns_jwt(client):
    r = client.post("/auth/login", json={"email": "an@example.com", "password": "secret123"})
    assert r.status_code == 200
    data = r.json()
    assert data["token_type"] == "bearer" and data["access_token"]
    assert data["user"]["role"] == "patient"


def test_login_wrong_password(client):
    r = client.post("/auth/login", json={"email": "an@example.com", "password": "sai-mat-khau"})
    assert r.status_code == 401


def test_me_requires_token(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401


def test_me_and_update_profile(client):
    h = login(client, "an@example.com", "secret123")
    assert client.get("/auth/me", headers=h).json()["email"] == "an@example.com"
    r = client.put("/auth/me", json={"full_name": "Nguyen Van B"}, headers=h)
    assert r.status_code == 200 and r.json()["full_name"] == "Nguyen Van B"


def test_patient_cannot_list_users(client):
    h = login(client, "an@example.com", "secret123")
    assert client.get("/auth/users", headers=h).status_code == 403


def test_admin_can_list_and_create_doctor_account(client):
    admin = login(client, "admin@medicare.vn", "Admin@123")
    r = client.post(
        "/auth/users",
        json={"email": "bs@example.com", "password": "doctor123", "full_name": "BS Test", "role": "doctor"},
        headers=admin,
    )
    assert r.status_code == 201 and r.json()["role"] == "doctor"
    users = client.get("/auth/users", headers=admin).json()
    assert {u["email"] for u in users} >= {"admin@medicare.vn", "bs@example.com", "an@example.com"}
