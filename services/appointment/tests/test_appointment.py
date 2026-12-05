from datetime import datetime, timedelta

from conftest import INTERNAL, token

from app.database import SessionLocal
from app.models import Appointment, Status
from app.service import expire_overdue

PATIENT, OTHER, DOCTOR, ADMIN = token(3, "patient"), token(4, "patient"), token(2, "doctor"), token(1, "admin")
P7 = token(7, "patient")


def book(client, slot=1, headers=PATIENT):
    return client.post("/appointments", json={"slot_id": slot, "reason": "Đau đầu"}, headers=headers)


def test_requires_patient_role(client, fake):
    assert client.post("/appointments", json={"slot_id": 1}).status_code == 401
    assert client.post("/appointments", json={"slot_id": 1}, headers=DOCTOR).status_code == 403


def test_book_creates_pending_with_payment_url(client, fake):
    r = book(client, slot=101)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "PENDING_PAYMENT" and body["fee"] == 300000
    assert body["payment_url"] and body["payment_id"]
    assert body["doctor_name"] == "BS. Test" and body["expires_at"]


def test_double_booking_same_slot_conflict(client, fake):
    assert book(client, slot=102).status_code == 201
    assert book(client, slot=102, headers=OTHER).status_code == 409


def test_unknown_slot_returns_404(client, fake):
    assert book(client, slot=404).status_code == 404


def test_payment_failure_triggers_compensation(client, fake):
    fake.payment_fails = True
    r = book(client, slot=103)
    assert r.status_code == 502
    assert 103 in fake.released  # slot đã được nhả (bù trừ)
    mine = client.get("/appointments?status=CANCELLED", headers=PATIENT).json()
    assert any(a["slot_id"] == 103 for a in mine)


def test_payment_result_confirms_and_is_idempotent(client, fake):
    appt = book(client, slot=104, headers=OTHER).json()
    url = f"/internal/appointments/{appt['id']}/payment-result"
    body = {"payment_id": 77, "status": "SUCCESS"}
    assert client.post(url, json=body).status_code == 403  # thiếu khóa nội bộ
    assert client.post(url, json=body, headers=INTERNAL).json() == {"accepted": True}
    assert client.post(url, json=body, headers=INTERNAL).json() == {"accepted": True}  # IPN gửi lặp
    got = client.get(f"/appointments/{appt['id']}", headers=OTHER).json()
    assert got["status"] == "CONFIRMED" and got["expires_at"] is None


def test_failed_payment_keeps_pending_and_can_pay_again(client, fake):
    appt = book(client, slot=105, headers=OTHER).json()
    url = f"/internal/appointments/{appt['id']}/payment-result"
    client.post(url, json={"payment_id": 1, "status": "FAILED"}, headers=INTERNAL)
    assert client.get(f"/appointments/{appt['id']}", headers=OTHER).json()["status"] == "PENDING_PAYMENT"
    r = client.post(f"/appointments/{appt['id']}/pay", headers=OTHER)
    assert r.status_code == 200 and r.json()["payment_url"]


def test_late_payment_is_rejected_after_cancel(client, fake):
    appt = book(client, slot=106, headers=OTHER).json()
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=OTHER).json()["status"] == "CANCELLED"
    r = client.post(f"/internal/appointments/{appt['id']}/payment-result",
                    json={"payment_id": 1, "status": "SUCCESS"}, headers=INTERNAL)
    assert r.json()["accepted"] is False  # Payment Service sẽ hoàn tiền


def test_cancel_releases_slot_and_voids_payment(client, fake):
    appt = book(client, slot=107, headers=OTHER).json()
    r = client.post(f"/appointments/{appt['id']}/cancel", headers=OTHER)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert 107 in fake.released and appt["id"] in fake.voided
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=OTHER).status_code == 409  # hủy lần 2


def test_cannot_cancel_confirmed_close_to_start_but_admin_can(client, fake):
    fake.hours_ahead = 1  # chỉ còn 1 giờ nữa là khám (< 2 giờ)
    appt = book(client, slot=108, headers=OTHER).json()
    client.post(f"/internal/appointments/{appt['id']}/payment-result",
                json={"payment_id": 1, "status": "SUCCESS"}, headers=INTERNAL)
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=OTHER).status_code == 409
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=ADMIN).status_code == 200


def test_doctor_can_cancel_own_confirmed_appointment_even_close_to_start(client, fake):
    fake.hours_ahead = 1  # bệnh nhân bị chặn (< 2 giờ), bác sĩ thì không
    appt = book(client, slot=111, headers=OTHER).json()
    client.post(f"/internal/appointments/{appt['id']}/payment-result",
                json={"payment_id": 1, "status": "SUCCESS"}, headers=INTERNAL)
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=token(55, "doctor")).status_code == 404  # bác sĩ khác
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=OTHER).status_code == 409                # bệnh nhân bị chặn
    r = client.post(f"/appointments/{appt['id']}/cancel", headers=DOCTOR)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert 111 in fake.released and appt["id"] in fake.voided  # nhả slot + hoàn tiền
    assert client.post(f"/appointments/{appt['id']}/cancel", headers=DOCTOR).status_code == 409  # hủy lần 2


def test_visibility_rules(client, fake):
    appt = book(client, slot=109, headers=P7).json()
    assert client.get(f"/appointments/{appt['id']}", headers=OTHER).status_code == 404   # bệnh nhân khác
    assert client.get(f"/appointments/{appt['id']}", headers=DOCTOR).status_code == 200  # đúng bác sĩ (user_id=2)
    assert client.get(f"/appointments/{appt['id']}", headers=token(55, "doctor")).status_code == 404
    assert client.get(f"/appointments/{appt['id']}", headers=ADMIN).status_code == 200
    assert all(a["patient_id"] == 4 for a in client.get("/appointments", headers=OTHER).json())


def test_doctor_completes_only_confirmed(client, fake):
    appt = book(client, slot=110, headers=P7).json()
    assert client.post(f"/appointments/{appt['id']}/complete", headers=DOCTOR).status_code == 409
    client.post(f"/internal/appointments/{appt['id']}/payment-result",
                json={"payment_id": 1, "status": "SUCCESS"}, headers=INTERNAL)
    r = client.post(f"/appointments/{appt['id']}/complete", headers=DOCTOR)
    assert r.status_code == 200 and r.json()["status"] == "COMPLETED"
    assert client.post(f"/appointments/{appt['id']}/complete", headers=PATIENT).status_code == 403


def test_max_pending_limit(client, fake):
    who = token(500, "patient")
    for i in range(3):
        assert book(client, slot=200 + i, headers=who).status_code == 201
    assert book(client, slot=210, headers=who).status_code == 400


def test_expiry_worker_logic(client, fake):
    appt = book(client, slot=120, headers=token(600, "patient")).json()
    with SessionLocal() as db:
        row = db.get(Appointment, appt["id"])
        assert row is not None
        row.expires_at = datetime.now() - timedelta(minutes=1)
        db.commit()
        assert expire_overdue(db) >= 1
        db.refresh(row)
        assert row.status == Status.EXPIRED and row.needs_cleanup is True

def test_internal_appointments_by_doctor(client, fake):
    mine = book(client, slot=700, headers=token(700, "patient", "Bệnh nhân")).json()
    r = client.get("/internal/appointments/by-doctor/2", headers=INTERNAL)
    assert r.status_code == 200
    assert any(a["id"] == mine["id"] and a["patient_name"] == "Bệnh nhân 700" for a in r.json())
    assert client.get("/internal/appointments/by-doctor/999", headers=INTERNAL).json() == []
    assert client.get("/internal/appointments/by-doctor/2").status_code == 403  # thiếu X-Internal-Key