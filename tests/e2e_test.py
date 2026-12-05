"""Kiểm thử end-to-end qua API Gateway (cần `docker compose up -d` trước, PAYMENT_MODE=mock)."""
import os
import sys
import time
import uuid
from datetime import date, timedelta

import httpx

BASE = os.getenv("BASE_URL", "http://localhost:8080").rstrip("/")
client = httpx.Client(base_url=BASE, timeout=15, follow_redirects=False, headers={"ngrok-skip-browser-warning": "1"})
passed = failed = 0


def check(name: str, condition: bool, extra: str = "") -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✅ {name}")
    else:
        failed += 1
        print(f"  ❌ {name} {extra}")


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def login(email: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, f"Đăng nhập {email} thất bại: {r.text}"
    return r.json()["access_token"]


def main() -> int:
    print(f"E2E trên {BASE}")

    print("\n[1] Auth")
    # Đăng ký cần OTP gửi về Gmail thật nên e2e chỉ kiểm tra phần validate (không gửi mail tới địa chỉ lạ)
    bad = {"password": "secret123", "full_name": "E2E"}
    check("đăng ký email không phải @gmail.com -> 422", client.post("/api/auth/register", json={**bad, "email": "x.user@yahoo.com"}).status_code == 422)
    check("đăng ký Gmail sai định dạng -> 422", client.post("/api/auth/register", json={**bad, "email": "ab@gmail.com"}).status_code == 422)
    check("mã OTP sai định dạng -> 422", client.post("/api/auth/verify-email", json={"email": "nobody123@gmail.com", "code": "abc"}).status_code == 422)
    check("mã OTP cho email chưa đăng ký -> 400", client.post("/api/auth/verify-email", json={"email": "nobody123@gmail.com", "code": "123456"}).status_code == 400)
    admin = auth(login("admin@gmail.com", "admin123"))
    email = f"e2e{uuid.uuid4().hex[:10]}@gmail.com"
    r = client.post("/api/auth/users", json={"email": email, "password": "secret123", "full_name": "E2E Patient", "role": "patient"}, headers=admin)
    check("admin tạo bệnh nhân (đã xác minh sẵn)", r.status_code == 201 and r.json()["is_verified"], r.text)
    check("đăng ký trùng email đã xác minh -> 409", client.post("/api/auth/register", json={**bad, "email": email}).status_code == 409)
    patient = auth(login(email, "secret123"))
    check("GET /auth/me", client.get("/api/auth/me", headers=patient).json()["email"] == email)
    check("không token -> 401", client.get("/api/appointments").status_code == 401)
    check("bệnh nhân không xem được danh sách user -> 403", client.get("/api/auth/users", headers=patient).status_code == 403)

    print("\n[2] Doctor Service")
    doctors = client.get("/api/doctors").json()
    check("có danh sách bác sĩ (seed)", len(doctors) > 0)
    check("lọc theo chuyên khoa", len(client.get(f"/api/doctors?specialty_id={doctors[0]['specialty']['id']}").json()) > 0)
    doctor = doctors[0]
    day = (date.today() + timedelta(days=2)).isoformat()
    client.post(f"/api/doctors/{doctor['id']}/slots/generate", json={"day": day, "start": "07:00", "end": "08:00", "duration_minutes": 30}, headers=admin)
    slots = client.get(f"/api/doctors/{doctor['id']}/slots?day={day}").json()
    check("có slot trống", len(slots) > 0)
    slot_id = slots[0]["id"]

    print("\n[3] Đặt lịch + thanh toán (mock)")
    r = client.post("/api/appointments", json={"slot_id": slot_id, "reason": "Khám e2e"}, headers=patient)
    check("đặt lịch -> 201 PENDING_PAYMENT", r.status_code == 201 and r.json()["status"] == "PENDING_PAYMENT", r.text)
    appt = r.json()
    check("có payment_url", bool(appt.get("payment_url")))
    other = auth(login("patient@gmail.com", "patient123"))
    r2 = client.post("/api/appointments", json={"slot_id": slot_id}, headers=other)
    check("đặt trùng slot -> 409", r2.status_code == 409, r2.text)
    txn = appt["payment_url"].rsplit("/", 1)[-1]
    r = client.get(f"/api/payments/mock/confirm/{txn}?result=success")
    check("thanh toán thành công -> redirect", r.status_code == 303 and "payment=success" in r.headers["location"], r.text)
    time.sleep(0.5)
    got = client.get(f"/api/appointments/{appt['id']}", headers=patient).json()
    check("lịch hẹn -> CONFIRMED", got["status"] == "CONFIRMED", str(got))
    pays = client.get("/api/payments/me", headers=patient).json()
    check("giao dịch SUCCESS", any(p["appointment_id"] == appt["id"] and p["status"] == "SUCCESS" for p in pays))
    check("bệnh nhân khác không xem được lịch này", client.get(f"/api/appointments/{appt['id']}", headers=other).status_code == 404)

    print("\n[4] Hủy lịch -> nhả slot")
    r = client.post(f"/api/appointments/{appt['id']}/cancel", headers=patient)
    check("hủy lịch -> CANCELLED", r.status_code == 200 and r.json()["status"] == "CANCELLED", r.text)
    time.sleep(0.5)
    again = [s["id"] for s in client.get(f"/api/doctors/{doctor['id']}/slots?day={day}").json()]
    check("slot được nhả, đặt lại được", slot_id in again)
    pays = client.get("/api/payments/me", headers=patient).json()
    check("giao dịch được hoàn (REFUNDED)", any(p["appointment_id"] == appt["id"] and p["status"] == "REFUNDED" for p in pays))

    print("\n[4b] Bác sĩ chỉ xem thanh toán của mình")
    doc = auth(login("doctor@gmail.com", "doctor123"))
    r = client.get("/api/payments/doctor", headers=doc)
    own_appts = {a["id"] for a in client.get("/api/appointments", headers=doc).json()}
    check("bác sĩ xem được /payments/doctor", r.status_code == 200, r.text)
    check("chỉ gồm giao dịch của lịch khám của chính bác sĩ", r.status_code == 200 and {p["appointment_id"] for p in r.json()} <= own_appts)
    check("không lộ txn_ref cho bác sĩ", r.status_code == 200 and all("txn_ref" not in p for p in r.json()))
    check("bác sĩ không xem được toàn bộ giao dịch (/payments) -> 403", client.get("/api/payments", headers=doc).status_code == 403)
    check("bệnh nhân không gọi được /payments/doctor -> 403", client.get("/api/payments/doctor", headers=patient).status_code == 403)

    print("\n[5] Bảo mật")
    check("/internal không truy cập được từ ngoài", client.post("/api/payments/internal/payments").status_code in (401, 403, 404, 405))
    check("/metrics không lộ qua gateway", client.get("/api/metrics").status_code == 404)

    print(f"\nKết quả: {passed} đạt, {failed} lỗi")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())