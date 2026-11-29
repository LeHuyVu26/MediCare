from datetime import date, timedelta

from conftest import INTERNAL, token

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
