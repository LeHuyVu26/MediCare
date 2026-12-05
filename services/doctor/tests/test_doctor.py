from datetime import date, timedelta

import pytest
from conftest import INTERNAL, token

from app import auth_client

ADMIN, PATIENT = token(1, "admin"), token(3, "patient")
TOMORROW = (date.today() + timedelta(days=1)).isoformat()
ctx = {}


def test_admin_creates_specialty_and_doctor(client):
    r = client.post("/specialties", json={"name": "Tim mạch"}, headers=ADMIN)
    assert r.status_code == 201
    ctx["sp"] = r.json()["id"]
    assert client.post("/specialties", json={"name": "Tim mạch"}, headers=ADMIN).status_code == 409

    r = client.post(
        "/doctors",
        json={"full_name": "BS. Test", "specialty_id": ctx["sp"], "consultation_fee": 300000, "user_id": 2},
        headers=ADMIN,
    )
    assert r.status_code == 201
    ctx["doc"] = r.json()["id"]
    assert r.json()["specialty"]["name"] == "Tim mạch"


def test_patient_cannot_create_doctor_or_slots(client):
    body = {"full_name": "BS. X", "specialty_id": ctx["sp"]}
    assert client.post("/doctors", json=body, headers=PATIENT).status_code == 403
    assert client.post("/doctors", json=body).status_code == 401
    r = client.post(f"/doctors/{ctx['doc']}/slots/generate", json={"day": TOMORROW}, headers=PATIENT)
    assert r.status_code == 403


def test_search_doctors(client):
    assert len(client.get("/doctors").json()) == 1
    assert len(client.get(f"/doctors?specialty_id={ctx['sp']}").json()) == 1
    assert client.get("/doctors?q=khong-co").json() == []
    assert client.get("/doctors/9999").status_code == 404


def test_generate_slots_and_list(client):
    r = client.post(
        f"/doctors/{ctx['doc']}/slots/generate",
        json={"day": TOMORROW, "start": "08:00", "end": "10:00", "duration_minutes": 30},
        headers=ADMIN,
    )
    assert r.status_code == 201 and len(r.json()) == 4
    # sinh lại không tạo trùng
    again = client.post(
        f"/doctors/{ctx['doc']}/slots/generate",
        json={"day": TOMORROW, "start": "08:00", "end": "10:00", "duration_minutes": 30},
        headers=ADMIN,
    )
    assert again.json() == []
    slots = client.get(f"/doctors/{ctx['doc']}/slots?day={TOMORROW}").json()
    assert len(slots) == 4
    ctx["slot"] = slots[0]["id"]


def test_doctor_owner_can_manage_own_slots_but_not_others(client):
    own = token(2, "doctor")   # user_id=2 được gắn với bác sĩ này
    other = token(99, "doctor")
    body = {"day": TOMORROW, "start": "14:00", "end": "15:00", "duration_minutes": 30}
    assert client.post(f"/doctors/{ctx['doc']}/slots/generate", json=body, headers=own).status_code == 201
    assert client.post(f"/doctors/{ctx['doc']}/slots/generate", json=body, headers=other).status_code == 403


def test_internal_endpoints_require_key(client):
    assert client.post(f"/internal/slots/{ctx['slot']}/reserve").status_code == 403
    assert client.post(f"/internal/slots/{ctx['slot']}/reserve", headers={"X-Internal-Key": "sai"}).status_code == 403


def test_reserve_is_atomic_no_double_booking(client):
    r1 = client.post(f"/internal/slots/{ctx['slot']}/reserve", headers=INTERNAL)
    assert r1.status_code == 200
    info = r1.json()
    assert info["doctor_name"] == "BS. Test" and info["consultation_fee"] == 300000 and info["doctor_user_id"] == 2
    r2 = client.post(f"/internal/slots/{ctx['slot']}/reserve", headers=INTERNAL)
    assert r2.status_code == 409
    # slot đã đặt không còn trong danh sách trống
    ids = [s["id"] for s in client.get(f"/doctors/{ctx['doc']}/slots?day={TOMORROW}").json()]
    assert ctx["slot"] not in ids


def test_booked_slot_cannot_be_deleted_then_release(client):
    h = token(1, "admin")
    assert client.delete(f"/doctors/{ctx['doc']}/slots/{ctx['slot']}", headers=h).status_code == 409
    assert client.post(f"/internal/slots/{ctx['slot']}/release", headers=INTERNAL).status_code == 200
    # nhả xong có thể đặt lại
    assert client.post(f"/internal/slots/{ctx['slot']}/reserve", headers=INTERNAL).status_code == 200


def test_reserve_unknown_slot(client):
    assert client.post("/internal/slots/999999/reserve", headers=INTERNAL).status_code == 404


# ------------------------------------------------------------------ thêm bác sĩ kèm tài khoản (gọi Auth Service)
@pytest.fixture()
def fake_auth(monkeypatch):
    calls = {"created": [], "deleted": []}

    def create(email, password, full_name):
        calls["created"].append((email, password, full_name))
        return 77

    monkeypatch.setattr(auth_client, "create_doctor_account", create)
    monkeypatch.setattr(auth_client, "delete_account", lambda uid: calls["deleted"].append(uid))
    return calls


def test_create_doctor_with_account_links_user_id(client, fake_auth):
    body = {"full_name": "BS. Co Tai Khoan", "specialty_id": ctx["sp"], "consultation_fee": 250000,
            "email": "BS.Moi@Example.com", "password": "doctor123"}
    r = client.post("/doctors", json=body, headers=ADMIN)
    assert r.status_code == 201
    assert r.json()["user_id"] == 77
    assert "email" not in r.json() and "password" not in r.json()
    assert fake_auth["created"] == [("bs.moi@example.com", "doctor123", "BS. Co Tai Khoan")]
    assert fake_auth["deleted"] == []


def test_create_doctor_account_conflict_creates_no_doctor(client, monkeypatch):
    def conflict(email, password, full_name):
        raise auth_client.AccountError(409, "Email này đã được dùng cho một tài khoản khác")

    monkeypatch.setattr(auth_client, "create_doctor_account", conflict)
    before = len(client.get("/doctors").json())
    body = {"full_name": "BS. Trung Email", "specialty_id": ctx["sp"], "email": "dup@example.com", "password": "doctor123"}
    r = client.post("/doctors", json=body, headers=ADMIN)
    assert r.status_code == 409
    assert len(client.get("/doctors").json()) == before


def test_create_doctor_unknown_specialty_does_not_create_account(client, fake_auth):
    body = {"full_name": "BS. Sai CK", "specialty_id": 9999, "email": "x.y@example.com", "password": "doctor123"}
    assert client.post("/doctors", json=body, headers=ADMIN).status_code == 404
    assert fake_auth["created"] == []  # kiểm tra chuyên khoa trước nên không để lại tài khoản mồ côi


def test_create_doctor_rolls_back_account_when_saving_profile_fails(client, fake_auth, monkeypatch):
    from sqlalchemy.orm import Session

    def boom(self):
        raise RuntimeError("db down")

    monkeypatch.setattr(Session, "commit", boom)
    body = {"full_name": "BS. Loi DB", "specialty_id": ctx["sp"], "email": "loi.db@example.com", "password": "doctor123"}
    with pytest.raises(RuntimeError):
        client.post("/doctors", json=body, headers=ADMIN)
    assert fake_auth["deleted"] == [77]  # bù trừ: xóa tài khoản vừa tạo


@pytest.mark.parametrize(
    "extra",
    [
        {"email": "a@example.com"},                                    # có email nhưng thiếu mật khẩu
        {"password": "doctor123"},                                     # có mật khẩu nhưng thiếu email
        {"email": "khong-hop-le", "password": "doctor123"},            # email sai định dạng
        {"email": "a@example.com", "password": "123"},                 # mật khẩu quá ngắn
        {"email": "a@example.com", "password": "doctor123", "user_id": 2},  # vừa tạo mới vừa gắn id có sẵn
    ],
)
def test_create_doctor_account_validation(client, fake_auth, extra):
    body = {"full_name": "BS. Validate", "specialty_id": ctx["sp"], **extra}
    assert client.post("/doctors", json=body, headers=ADMIN).status_code == 422
    assert fake_auth["created"] == []


# ------------------------------------------------------------------ bác sĩ tự đăng ký lịch làm việc
def test_doctor_registers_own_slots_and_sees_booked_ones(client):
    owner, other = token(2, "doctor"), token(9, "doctor")
    day = (date.today() + timedelta(days=6)).isoformat()
    body = {"day": day, "start": "09:00", "end": "10:00", "duration_minutes": 30}
    r = client.post(f"/doctors/{ctx['doc']}/slots/generate", json=body, headers=owner)
    assert r.status_code == 201 and len(r.json()) == 2
    assert client.post(f"/doctors/{ctx['doc']}/slots/generate", json=body, headers=other).status_code == 403  # chỉ cho bản thân
    assert client.post(f"/doctors/{ctx['doc']}/slots/generate", json=body, headers=owner).json() == []        # tạo lại: không trùng
    first = r.json()[0]["id"]
    assert client.post(f"/internal/slots/{first}/reserve", headers=INTERNAL).status_code == 200
    everything = client.get(f"/doctors/{ctx['doc']}/slots", params={"day": day, "only_available": "false"}).json()
    assert [s["is_booked"] for s in everything] == [True, False]  # bác sĩ xem được cả slot đã có người đặt
    assert client.delete(f"/doctors/{ctx['doc']}/slots/{first}", headers=owner).status_code == 409  # slot đã đặt không xóa được


def test_cannot_register_slots_in_the_past(client):
    owner = token(2, "doctor")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    for headers in (owner, ADMIN):
        r = client.post(f"/doctors/{ctx['doc']}/slots/generate", json={"day": yesterday}, headers=headers)
        assert r.status_code == 400
    past = (date.today() - timedelta(days=1))
    from datetime import datetime, time
    slot = {"start_time": datetime.combine(past, time(9, 0)).isoformat(), "end_time": datetime.combine(past, time(9, 30)).isoformat()}
    assert client.post(f"/doctors/{ctx['doc']}/slots", json=[slot], headers=owner).status_code == 400