from datetime import datetime, timedelta

import pytest
from conftest import expire_resend_cooldown, login, register, register_and_verify
from sqlalchemy import select

from app import mailer
from app.database import SessionLocal
from app.models import EmailOtp, User

EMAIL = "an.nguyen@gmail.com"
PATIENT = {"email": "An.Nguyen@Gmail.com", "password": "secret123", "full_name": "Nguyen Van An"}


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


# ------------------------------------------------------------------ đăng ký + OTP
def test_register_sends_otp_and_account_is_unverified(client, outbox):
    r = client.post("/auth/register", json=PATIENT)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == EMAIL and body["verification_required"] is True  # email được chuẩn hóa
    assert body["otp_expires_in"] > 0 and body["resend_after"] > 0
    assert "password" not in body and "password_hash" not in body
    assert len(outbox) == 1 and outbox[0]["to"] == EMAIL
    assert len(outbox[0]["code"]) == 6 and outbox[0]["code"].isdigit()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == EMAIL))
        assert user is not None
        assert user.is_verified is False and user.role == "patient"
        otp_row = db.scalar(select(EmailOtp).where(EmailOtp.user_id == user.id))
        assert otp_row is not None
        assert outbox[0]["code"] not in otp_row.code_hash  # mã không được lưu rõ


def test_login_blocked_until_verified(client, outbox):
    r = client.post("/auth/login", json={"email": EMAIL, "password": "secret123"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"
    # sai mật khẩu vẫn là 401 (không lộ trạng thái tài khoản)
    assert client.post("/auth/login", json={"email": EMAIL, "password": "sai-mat-khau"}).status_code == 401


def test_wrong_code_rejected_and_counts_attempts(client, outbox):
    r = client.post("/auth/verify-email", json={"email": EMAIL, "code": "000000"})
    assert r.status_code == 400 and "còn 4 lần" in r.json()["detail"]
    assert client.post("/auth/verify-email", json={"email": EMAIL, "code": "12ab56"}).status_code == 422


def test_resend_cooldown_and_old_code_invalidated(client, outbox):
    assert client.post("/auth/resend-otp", json={"email": EMAIL}).status_code == 429  # vừa gửi xong
    expire_resend_cooldown(EMAIL)
    r = client.post("/auth/resend-otp", json={"email": EMAIL})
    assert r.status_code == 200 and len(outbox) == 1
    new_code = outbox[0]["code"]
    # mã cũ không còn dùng được (nếu trùng ngẫu nhiên thì bỏ qua kiểm tra này)
    old = "000000" if new_code != "000000" else "111111"
    assert client.post("/auth/verify-email", json={"email": EMAIL, "code": old}).status_code == 400


def test_verify_success_activates_and_returns_token(client, outbox):
    expire_resend_cooldown(EMAIL)
    client.post("/auth/resend-otp", json={"email": EMAIL})
    r = client.post("/auth/verify-email", json={"email": EMAIL, "code": outbox[-1]["code"]})
    assert r.status_code == 200
    data = r.json()
    assert data["access_token"] and data["user"]["is_verified"] is True and data["user"]["role"] == "patient"
    h = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.get("/auth/me", headers=h).json()["email"] == EMAIL
    # mã đã dùng xong thì vô hiệu
    assert client.post("/auth/verify-email", json={"email": EMAIL, "code": outbox[-1]["code"]}).status_code == 400


def test_register_duplicate_verified_email_conflict(client, outbox):
    assert register(client, EMAIL).status_code == 409
    assert outbox == []  # không gửi mail cho email đã có chủ


def test_resend_is_generic_for_unknown_or_verified_email(client, outbox):
    for email in ("khongtontai99@gmail.com", EMAIL):
        r = client.post("/auth/resend-otp", json={"email": email})
        assert r.status_code == 200
    assert outbox == []  # không gửi gì, cũng không lộ email nào đã đăng ký


def test_too_many_wrong_codes_locks_the_code(client, outbox):
    email = "lock.test1@gmail.com"
    assert register(client, email).status_code == 201
    code = outbox[-1]["code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert client.post("/auth/verify-email", json={"email": email, "code": wrong}).status_code == 400
    r = client.post("/auth/verify-email", json={"email": email, "code": code})  # đúng mã nhưng đã bị khóa
    assert r.status_code == 429
    expire_resend_cooldown(email)
    assert client.post("/auth/resend-otp", json={"email": email}).status_code == 200
    assert client.post("/auth/verify-email", json={"email": email, "code": outbox[-1]["code"]}).status_code == 200


def test_expired_code_rejected(client, outbox):
    email = "expired.test1@gmail.com"
    assert register(client, email).status_code == 201
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        row = db.scalar(select(EmailOtp).where(EmailOtp.user_id == user.id))
        assert row is not None
        row.expires_at = datetime.now() - timedelta(seconds=1)
        db.commit()
    r = client.post("/auth/verify-email", json={"email": email, "code": outbox[-1]["code"]})
    assert r.status_code == 400 and "hết hạn" in r.json()["detail"]


def test_reregister_unverified_email_overwrites_and_sends_new_code(client, outbox):
    email = "retry.reg1@gmail.com"
    assert register(client, email, password="oldpass123", name="Ten Cu").status_code == 201
    assert register(client, email, password="newpass123", name="Ten Moi").status_code == 429  # chưa hết cooldown
    expire_resend_cooldown(email)
    assert register(client, email, password="newpass123", name="Ten Moi").status_code == 201
    assert len(outbox) == 2
    r = client.post("/auth/verify-email", json={"email": email, "code": outbox[-1]["code"]})
    assert r.status_code == 200 and r.json()["user"]["full_name"] == "Ten Moi"
    assert client.post("/auth/login", json={"email": email, "password": "oldpass123"}).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": "newpass123"}).status_code == 200


def test_mail_failure_returns_503_but_can_resend_immediately(client, monkeypatch):
    email = "mail.fail1@gmail.com"

    def boom(to, name, code):
        raise mailer.MailError("smtp down")

    monkeypatch.setattr(mailer, "send_otp_email", boom)
    assert register(client, email).status_code == 503
    sent = []
    monkeypatch.setattr(mailer, "send_otp_email", lambda to, name, code: sent.append(code))
    assert client.post("/auth/resend-otp", json={"email": email}).status_code == 200  # không phải chờ cooldown
    assert client.post("/auth/verify-email", json={"email": email, "code": sent[-1]}).status_code == 200


# ------------------------------------------------------------------ validate dữ liệu đăng ký
def test_register_validation(client, outbox):
    bad = {**PATIENT, "email": "khong-hop-le"}
    assert client.post("/auth/register", json=bad).status_code == 422
    short = {**PATIENT, "email": "newuser1@gmail.com", "password": "123"}
    assert client.post("/auth/register", json=short).status_code == 422
    assert outbox == []


@pytest.mark.parametrize(
    "email",
    [
        "someone@yahoo.com",         # sai đuôi
        "someone@gmail.com.vn",      # đuôi giả
        "someone@mail.gmail.com",    # subdomain
        "abc@gmail.com",             # phần tên quá ngắn (< 6)
        ".someone@gmail.com",        # bắt đầu bằng dấu chấm
        "some..one@gmail.com",       # hai dấu chấm liền nhau
        "some+tag@gmail.com",        # Gmail không cho dấu +
        "some one@gmail.com",        # có khoảng trắng
        "a" * 31 + "@gmail.com",     # quá dài
    ],
)
def test_register_rejects_non_gmail_or_invalid_gmail(client, outbox, email):
    assert register(client, email).status_code == 422, email
    assert outbox == []  # email sai thì không gửi OTP


def test_register_ignores_phone_and_response_has_no_phone(client, outbox):
    body = {"email": "no.phone.user@gmail.com", "password": "secret123", "full_name": "  Tran   Thi  B ", "phone": "0900000000"}
    r = client.post("/auth/register", json=body)
    assert r.status_code == 201 and "phone" not in r.json()
    done = client.post("/auth/verify-email", json={"email": "no.phone.user@gmail.com", "code": outbox[-1]["code"]}).json()
    assert done["user"]["full_name"] == "Tran Thi B"  # khoảng trắng thừa được gọn lại
    assert "phone" not in done["user"]


# ------------------------------------------------------------------ các chức năng khác
def test_login_wrong_password(client):
    r = client.post("/auth/login", json={"email": EMAIL, "password": "sai-mat-khau"})
    assert r.status_code == 401


def test_me_requires_token(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401


def test_me_and_update_profile(client):
    h = login(client, EMAIL, "secret123")
    assert client.get("/auth/me", headers=h).json()["email"] == EMAIL
    r = client.put("/auth/me", json={"full_name": "Nguyen Van B"}, headers=h)
    assert r.status_code == 200 and r.json()["full_name"] == "Nguyen Van B"


def test_patient_cannot_list_users(client):
    h = login(client, EMAIL, "secret123")
    assert client.get("/auth/users", headers=h).status_code == 403


def test_admin_can_list_and_create_doctor_account(client):
    admin = login(client, "admin@medicare.vn", "Admin@123")
    r = client.post(
        "/auth/users",
        json={"email": "bs@example.com", "password": "doctor123", "full_name": "BS Test", "role": "doctor"},
        headers=admin,
    )
    assert r.status_code == 201 and r.json()["role"] == "doctor" and r.json()["is_verified"] is True
    login(client, "bs@example.com", "doctor123")  # tài khoản admin tạo dùng được ngay, không cần OTP
    users = client.get("/auth/users", headers=admin).json()
    assert {u["email"] for u in users} >= {"admin@medicare.vn", "bs@example.com", EMAIL}


# ------------------------------------------------------------------ endpoint nội bộ cho Doctor Service
INTERNAL = {"X-Internal-Key": "test-internal"}


def test_internal_endpoints_require_internal_key(client):
    body = {"email": "bs.noi.bo@example.com", "password": "doctor123", "full_name": "BS Noi Bo"}
    assert client.post("/internal/users", json=body).status_code == 403
    assert client.post("/internal/users", json=body, headers={"X-Internal-Key": "sai"}).status_code == 403
    assert client.delete("/internal/users/999").status_code == 403


def test_internal_create_doctor_account_then_login_and_rollback(client):
    body = {"email": "BS.Noi.Bo2@Example.com", "password": "doctor123", "full_name": "BS Noi Bo 2"}
    r = client.post("/internal/users", json=body, headers=INTERNAL)
    assert r.status_code == 201
    user = r.json()
    assert user["role"] == "doctor" and user["is_verified"] is True and user["email"] == "bs.noi.bo2@example.com"
    login(client, "bs.noi.bo2@example.com", "doctor123")  # dùng được ngay, không cần OTP
    assert client.post("/internal/users", json=body, headers=INTERNAL).status_code == 409  # trùng email

    assert client.delete(f"/internal/users/{user['id']}", headers=INTERNAL).status_code == 204
    assert client.delete(f"/internal/users/{user['id']}", headers=INTERNAL).status_code == 204  # idempotent
    assert client.post("/auth/login", json={"email": "bs.noi.bo2@example.com", "password": "doctor123"}).status_code == 401


def test_internal_delete_refuses_non_doctor_accounts(client):
    admin_id = client.get("/auth/me", headers=login(client, "admin@medicare.vn", "Admin@123")).json()["id"]
    assert client.delete(f"/internal/users/{admin_id}", headers=INTERNAL).status_code == 403