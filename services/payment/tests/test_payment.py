import httpx
from conftest import INTERNAL, FakeResponse, token

from app import vnpay
from app.database import SessionLocal
from app.models import Payment
from app.service import retry_notifications


def create(client, appt_id, user_id=3, amount=300000):
    return client.post(
        "/internal/payments",
        json={"appointment_id": appt_id, "user_id": user_id, "amount": amount, "description": "Thanh toan"},
        headers=INTERNAL,
    )


def txn_of(payment_url):
    return payment_url.rsplit("/", 1)[-1]


def service_path(payment_url):
    """Gateway bỏ tiền tố /api trước khi chuyển tới service."""
    return payment_url.replace("/api", "", 1)


def test_internal_requires_key(client):
    r = client.post("/internal/payments", json={"appointment_id": 1, "user_id": 1, "amount": 1000, "description": "x"})
    assert r.status_code == 403


def test_create_payment_returns_mock_url(client):
    r = create(client, 1)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "PENDING" and body["amount"] == 300000
    assert body["payment_url"].startswith("/api/payments/mock/pay/MC1T")
    page = client.get(service_path(body["payment_url"]))
    assert page.status_code == 200 and "300.000" in page.text


def test_mock_success_flow_notifies_appointment(client, appointment_service):
    url = create(client, 2).json()["payment_url"]
    r = client.get(f"/payments/mock/confirm/{txn_of(url)}?result=success", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/?payment=success&appointment=2"
    assert appointment_service["calls"][-1][1]["status"] == "SUCCESS"
    assert "/internal/appointments/2/payment-result" in appointment_service["calls"][-1][0]
    mine = client.get("/payments/me", headers=token(3, "patient")).json()
    assert any(p["appointment_id"] == 2 and p["status"] == "SUCCESS" for p in mine)


def test_confirm_is_idempotent(client, appointment_service):
    url = create(client, 3).json()["payment_url"]
    path = f"/payments/mock/confirm/{txn_of(url)}?result=success"
    client.get(path, follow_redirects=False)
    n = len(appointment_service["calls"])
    client.get(path, follow_redirects=False)
    assert len(appointment_service["calls"]) == n  # không báo lặp


def test_failed_payment_can_be_retried(client, appointment_service):
    first = create(client, 4).json()["payment_url"]
    r = client.get(f"/payments/mock/confirm/{txn_of(first)}?result=failed", follow_redirects=False)
    assert r.headers["location"] == "/?payment=failed&appointment=4"
    second = create(client, 4)  # thanh toán lại
    assert second.status_code == 201 and second.json()["status"] == "PENDING"


def test_cannot_pay_twice_after_success(client, appointment_service):
    url = create(client, 5).json()["payment_url"]
    client.get(f"/payments/mock/confirm/{txn_of(url)}?result=success", follow_redirects=False)
    assert create(client, 5).status_code == 409


def test_appointment_rejects_late_payment_then_refund(client, appointment_service):
    appointment_service["response"] = FakeResponse(200, {"accepted": False})
    url = create(client, 6).json()["payment_url"]
    r = client.get(f"/payments/mock/confirm/{txn_of(url)}?result=success", follow_redirects=False)
    assert r.headers["location"] == "/?payment=refunded&appointment=6"


def test_unreachable_appointment_service_is_retried_later(client, appointment_service):
    appointment_service["response"] = httpx.ConnectError("down")
    url = create(client, 7).json()["payment_url"]
    client.get(f"/payments/mock/confirm/{txn_of(url)}?result=success", follow_redirects=False)
    with SessionLocal() as db:
        assert db.query(Payment).filter_by(appointment_id=7).one().notified is False
    appointment_service["response"] = FakeResponse()  # service hồi phục
    with SessionLocal() as db:
        assert retry_notifications(db) >= 1
        assert db.query(Payment).filter_by(appointment_id=7).one().notified is True


def test_void_pending_and_refund_success(client, appointment_service):
    create(client, 8)
    assert client.post("/internal/payments/8/void", headers=INTERNAL).json()["status"] == "CANCELLED"
    url = create(client, 9).json()["payment_url"]
    client.get(f"/payments/mock/confirm/{txn_of(url)}?result=success", follow_redirects=False)
    assert client.post("/internal/payments/9/void", headers=INTERNAL).json()["status"] == "REFUNDED"
    assert client.post("/internal/payments/9999/void", headers=INTERNAL).status_code == 404


def test_payment_access_control(client, appointment_service):
    create(client, 10, user_id=3)
    mine = client.get("/payments/me", headers=token(3, "patient")).json()
    pid = next(p["id"] for p in mine if p["appointment_id"] == 10)
    assert client.get(f"/payments/{pid}", headers=token(4, "patient")).status_code == 404
    assert client.get(f"/payments/{pid}", headers=token(1, "admin")).status_code == 200
    assert client.get("/payments", headers=token(3, "patient")).status_code == 403
    assert client.get("/payments", headers=token(1, "admin")).status_code == 200


def test_vnpay_signature_roundtrip_and_tamper_detection():
    url = vnpay.build_payment_url("MC1T123", 300000, "Thanh toan lich kham #1")
    from urllib.parse import parse_qsl, urlparse

    params = dict(parse_qsl(urlparse(url).query))
    assert params["vnp_Amount"] == "30000000" and params["vnp_TmnCode"] == "TESTCODE"
    assert vnpay.verify(params) is True
    params["vnp_Amount"] = "100"
    assert vnpay.verify(params) is False  # sửa số tiền -> chữ ký sai


def test_vnpay_return_rejects_invalid_signature(client):
    r = client.get("/payments/vnpay/return?vnp_TxnRef=MC1T1&vnp_Amount=100&vnp_SecureHash=bad", follow_redirects=False)
    assert r.headers["location"] == "/?payment=invalid"
    ipn = client.get("/payments/vnpay/ipn?vnp_TxnRef=MC1T1&vnp_Amount=100&vnp_SecureHash=bad").json()
    assert ipn["RspCode"] == "97"


# ---------------------------------------------------------------- lịch sử thanh toán của bác sĩ
def _fake_appointments_of_doctors(monkeypatch, mapping):
    """Giả lập Appointment Service: {doctor_user_id: [(appointment_id, tên bệnh nhân), ...]}."""
    from app import service

    def fake_get(url, headers=None, timeout=None):
        assert headers == {"X-Internal-Key": "test-internal"}
        doctor_user_id = int(url.rsplit("/", 1)[-1])
        data = [{"id": i, "patient_name": n} for i, n in mapping.get(doctor_user_id, [])]
        response = FakeResponse(200)
        response.json = lambda: data  # FakeResponse biến list rỗng thành dict mặc định nên gán trực tiếp
        return response

    monkeypatch.setattr(service.httpx, "get", fake_get)


def test_doctor_sees_only_own_payments(client, monkeypatch):
    create(client, 20, user_id=3)
    create(client, 21, user_id=4)
    create(client, 22, user_id=5)  # lịch của bác sĩ khác
    _fake_appointments_of_doctors(monkeypatch, {2: [(20, "BN A"), (21, "BN B")], 9: [(22, "BN C")]})

    mine = client.get("/payments/doctor", headers=token(2, "doctor")).json()
    assert {p["appointment_id"] for p in mine} == {20, 21}
    assert {p["patient_name"] for p in mine} == {"BN A", "BN B"}
    # không lộ khóa link thanh toán / mã giao dịch cổng / id bệnh nhân
    assert all({"txn_ref", "provider_txn_no", "user_id"}.isdisjoint(p) for p in mine)

    other = client.get("/payments/doctor", headers=token(9, "doctor")).json()
    assert {p["appointment_id"] for p in other} == {22}


def test_doctor_payments_status_filter_and_empty(client, monkeypatch, appointment_service):
    url = create(client, 23, user_id=3).json()["payment_url"]
    client.get(f"/payments/mock/confirm/{txn_of(url)}?result=success", follow_redirects=False)
    create(client, 24, user_id=3)  # còn PENDING
    _fake_appointments_of_doctors(monkeypatch, {2: [(23, "BN A"), (24, "BN A")]})

    ok = client.get("/payments/doctor?status=success", headers=token(2, "doctor")).json()
    assert [p["appointment_id"] for p in ok] == [23]
    assert client.get("/payments/doctor", headers=token(77, "doctor")).json() == []  # bác sĩ chưa có lịch nào


def test_doctor_payments_requires_doctor_role(client, monkeypatch):
    _fake_appointments_of_doctors(monkeypatch, {})
    assert client.get("/payments/doctor").status_code == 401
    assert client.get("/payments/doctor", headers=token(3, "patient")).status_code == 403
    assert client.get("/payments/doctor", headers=token(1, "admin")).status_code == 403
    # bác sĩ không xem được chi tiết giao dịch của người khác bằng /payments/{id}
    create(client, 25, user_id=3)
    pid = next(p["id"] for p in client.get("/payments/me", headers=token(3, "patient")).json() if p["appointment_id"] == 25)
    assert client.get(f"/payments/{pid}", headers=token(2, "doctor")).status_code == 404
    assert client.get("/payments", headers=token(2, "doctor")).status_code == 403


def test_doctor_payments_when_appointment_service_down(client, monkeypatch):
    from app import service

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(service.httpx, "get", boom)
    assert client.get("/payments/doctor", headers=token(2, "doctor")).status_code == 503