# 🩺 MediCare – Hệ thống đặt lịch khám bệnh (Microservices)

Đồ án cuối kỳ môn **Kiến Trúc Hướng Dịch Vụ (504070)** – HK1/2026-2027.

Bệnh nhân tìm bác sĩ, đặt lịch và thanh toán trực tuyến. Hệ thống gồm 4 microservice (Auth, Doctor, Appointment, Payment), mỗi service dùng **database PostgreSQL riêng**, giao tiếp qua **REST API**, tích hợp **cổng thanh toán bên thứ 3 (VNPay Sandbox)**, đóng gói bằng **Docker Compose**, giám sát bằng **Prometheus + Grafana**, public ra Internet qua **ngrok**.

- Ngôn ngữ/Framework: **Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16**
- Gateway + giao diện web: **Nginx**
- Tài liệu phân tích thiết kế (Use Case, ERD, sơ đồ kiến trúc, sequence): [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

---

## 1. Kiến trúc tổng quan

```
 Trình duyệt ──► ngrok ──► Gateway (Nginx :8080) ──┬─► Auth Service        ──► auth_db
                                 │  (+ Web UI)      ├─► Doctor Service      ──► doctor_db
                                 │                  ├─► Appointment Service ──► appointment_db
                                 │                  └─► Payment Service     ──► payment_db ──► VNPay Sandbox
 Prometheus ──scrape /metrics──► 4 service ◄── Grafana (dashboard)
```

| Service | Trách nhiệm | Dữ liệu |
|---|---|---|
| Auth | Đăng ký/đăng nhập, JWT, phân quyền (patient/doctor/admin) | `users` |
| Doctor | Chuyên khoa, hồ sơ bác sĩ, lịch làm việc, giữ/nhả slot nguyên tử | `specialties`, `doctors`, `time_slots` |
| Appointment | Điều phối đặt lịch, trạng thái lịch, hết hạn thanh toán, hủy/hoàn thành | `appointments` |
| Payment | Tạo giao dịch, tích hợp VNPay/mock, xác minh chữ ký, hoàn tiền | `payments` |

Chi tiết trách nhiệm, luồng nghiệp vụ, xử lý lỗi và ERD: xem [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 2. Yêu cầu cài đặt

- **Docker Desktop** (hoặc Docker Engine + Compose v2) – bắt buộc
- **ngrok** (https://ngrok.com/download, tài khoản miễn phí) – để public ra Internet
- Python 3.12 *(chỉ cần nếu muốn chạy test trên máy, không cần để chạy hệ thống)*

---

## 3. Chạy nhanh (3 bước)

```bash
# 1. (tuỳ chọn) tạo file cấu hình – không có file này hệ thống vẫn chạy với giá trị mặc định
cp .env.example .env

# 2. Build & khởi chạy toàn bộ hệ thống
docker compose up -d --build

# 3. Kiểm tra các container đã healthy
docker compose ps
```

Lần đầu build mất vài phút. Sau khi các service `healthy`, mở:

| Thành phần | URL | Ghi chú |
|---|---|---|
| **Web ứng dụng** | http://localhost:8080 | Giao diện + API Gateway |
| Swagger Auth | http://localhost:8001/docs | Chỉ để dev/demo API |
| Swagger Doctor | http://localhost:8002/docs | |
| Swagger Appointment | http://localhost:8003/docs | |
| Swagger Payment | http://localhost:8004/docs | |
| **Prometheus** | http://localhost:9090 | Targets: Status → Targets |
| **Grafana** | http://localhost:3000 | `admin` / `admin123` → dashboard *MediCare - Giám sát hệ thống* |

Dừng hệ thống: `docker compose down` (thêm `-v` để xóa luôn dữ liệu).

### Tài khoản demo (seed tự động)
| Vai trò | Email | Mật khẩu |
|---|---|---|
| Quản trị viên | admin@gmail.com | admin123 |
| Bác sĩ (gắn với *BS. Nguyễn Văn An*) | doctor@gmail.com | doctor123 |
| Bệnh nhân | patient@gmail.com | patient123 |

### Đăng ký tài khoản & xác minh email (OTP)
Bệnh nhân đăng ký bằng **họ tên + Gmail (`@gmail.com`) + mật khẩu**. Sau khi đăng ký, hệ thống gửi **mã OTP 6 số** về Gmail đó; nhập đúng mã thì tài khoản mới được kích hoạt (và đăng nhập luôn). Chưa xác minh thì không đăng nhập được.

- Mã có hiệu lực **10 phút**, tối đa **5 lần nhập sai** (sau đó phải gửi lại), gửi lại mã cách nhau **60 giây**; mã được lưu dạng HMAC, không lưu rõ.
- Email đã đăng ký nhưng chưa xác minh được phép đăng ký lại (ghi đè mật khẩu, gửi mã mới) → người nhập nhầm email không bị "khóa" địa chỉ đó.
- Tài khoản do admin tạo (bác sĩ/admin) và 3 tài khoản demo mặc định **không cần OTP**.

**Gửi mail thật bằng Gmail** (làm 1 lần):
1. Dùng một tài khoản Gmail làm "hộp thư gửi", bật *Xác minh 2 bước* tại https://myaccount.google.com/security.
2. Tạo **App Password** tại https://myaccount.google.com/apppasswords (16 ký tự).
3. Trong `.env`: `SMTP_USER=<gmail-gửi>@gmail.com` và `SMTP_PASSWORD=<app-password>`, rồi `docker compose up -d`.

Nếu **không** điền `SMTP_USER/SMTP_PASSWORD`, hệ thống chạy chế độ `console`: không gửi mail, mã OTP được in ra log (`docker compose logs auth-service | grep OTP`) — tiện khi dev/test.

Dữ liệu mẫu gồm 5 chuyên khoa, 6 bác sĩ và lịch làm việc 8 ngày tới (nghỉ Chủ nhật). Tắt bằng `SEED_DEMO_DATA=false` trong `.env`.

---

## 4. Truy cập từ Internet bằng ngrok

Chỉ cần public **Gateway (cổng 8080)** – mọi service khác nằm sau gateway.

```bash
# bật terminal ở folder chứa ngrok.exe
ngrok config add-authtoken <TOKEN_CỦA_BẠN> #chỉ lần đầu
ngrok http 8080
```

ngrok in ra URL dạng `https://xxxx.ngrok-free.app` → mở URL này trên bất kỳ thiết bị nào để dùng hệ thống.

- Chế độ `mock` (mặc định): chạy ngay, không cần cấu hình gì thêm (link thanh toán là đường dẫn tương đối nên tự dùng đúng domain).
- Chế độ `vnpay`: **bắt buộc** đặt `PUBLIC_BASE_URL=https://xxxx.ngrok-free.app` trong `.env` rồi `docker compose up -d` lại (xem mục 5).

---

## 5. Cổng thanh toán

### 5.1 Mock (mặc định) – `PAYMENT_MODE=mock`
Hệ thống có trang thanh toán giả lập với 2 nút **Thành công / Thất bại**. Toàn bộ luồng (tạo giao dịch → callback → xác nhận lịch → đồng bộ trạng thái) chạy giống hệt thật, phù hợp để demo và chạy e2e test.

### 5.2 VNPay Sandbox (tích hợp bên thứ 3 thật) – `PAYMENT_MODE=vnpay`
1. Đăng ký tài khoản sandbox: https://sandbox.vnpayment.vn/devreg/ → nhận email chứa **TmnCode** và **HashSecret**.
2. Sửa `.env`:
   ```env
   PAYMENT_MODE=vnpay
   VNPAY_TMN_CODE=<TmnCode>
   VNPAY_HASH_SECRET=<HashSecret>
   PUBLIC_BASE_URL=https://xxxx.ngrok-free.app
   ```
3. Chạy ngrok (mục 4), rồi `docker compose up -d`.
4. Trong trang quản lý sandbox của VNPay, cấu hình **IPN URL** = `https://xxxx.ngrok-free.app/api/payments/vnpay/ipn`.
5. Đặt lịch → được chuyển sang VNPay → thanh toán bằng thẻ test (ngân hàng **NCB**, số thẻ `9704198526191432198`, tên `NGUYEN VAN A`, ngày phát hành `07/15`, OTP `123456`). *Thông tin thẻ test có thể thay đổi, xem trang hướng dẫn của VNPay.*

Hệ thống luôn **xác minh chữ ký HMAC-SHA512** và **số tiền** của mọi callback (return + IPN), xử lý idempotent.

---

## 6. Hướng dẫn sử dụng & kịch bản demo (≈ 8 phút)

1. **Kiến trúc** (1') – mở `docs/ARCHITECTURE.md`: sơ đồ kiến trúc, ERD từng service, vì sao mỗi service một DB.
2. **Hệ thống chạy** (1') – `docker compose ps` (tất cả healthy) và mở URL ngrok trên điện thoại.
3. **Bệnh nhân** (3'): đăng ký bằng Gmail → nhập OTP nhận được trong hộp thư → chọn chuyên khoa *Tim mạch* → *Xem lịch* → chọn ngày & giờ → **Đặt lịch & thanh toán** → bấm *Thanh toán thành công* → lịch chuyển `CONFIRMED`.
4. **Đặt trùng slot** (30") – đăng nhập tài khoản bệnh nhân thứ hai, đặt đúng slot đó → báo lỗi 409 (chống double-booking).
5. **Hủy lịch** (30") – hủy lịch đã xác nhận → slot được nhả, giao dịch `REFUNDED`.
6. **Bác sĩ/Admin** (1') – bác sĩ thấy lịch của mình, bấm *Hoàn thành* và xem *Thanh toán* của riêng mình; admin tạo bác sĩ/lịch làm việc ở tab *Quản trị*.
7. **Giám sát** (1') – Grafana: request rate, độ trễ p95, lỗi 5xx, số lịch hẹn/giao dịch theo trạng thái, doanh thu. Chạy `python tests/e2e_test.py` rồi xem biểu đồ nhảy lên.
8. **Chịu lỗi** (tuỳ chọn) – `docker compose stop payment-service` rồi đặt lịch → hệ thống trả lỗi rõ ràng và tự hủy lịch/nhả slot (bù trừ); `docker compose start payment-service` để khôi phục.

---

## 7. Danh sách API (qua Gateway `/api`)

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| POST | `/auth/register` | công khai | Đăng ký bệnh nhân (họ tên, Gmail, mật khẩu) → gửi OTP về email |
| POST | `/auth/verify-email` | công khai | Nhập OTP 6 số → kích hoạt tài khoản + nhận JWT |
| POST | `/auth/resend-otp` | công khai | Gửi lại mã OTP (cách nhau ≥ 60 giây) |
| POST | `/auth/login` | công khai | Đăng nhập, nhận JWT |
| GET/PUT | `/auth/me` | đăng nhập | Xem/sửa hồ sơ |
| GET/POST | `/auth/users` | admin | Danh sách / tạo tài khoản (doctor, admin) |
| GET | `/specialties` · `/doctors?specialty_id=&q=` · `/doctors/{id}` | công khai | Tra cứu chuyên khoa, bác sĩ |
| POST | `/specialties` · `/doctors` · PUT `/doctors/{id}` | admin | Quản lý chuyên khoa, bác sĩ. `POST /doctors` nhận thêm `email` + `password` → Doctor Service gọi Auth Service tạo tài khoản rồi gắn `user_id` |
| GET | `/doctors/{id}/slots?day=YYYY-MM-DD&only_available=true` | công khai | Khung giờ của bác sĩ |
| POST | `/doctors/{id}/slots` · `/slots/generate` · DELETE `/slots/{sid}` | admin / bác sĩ chủ | Quản lý lịch làm việc (bác sĩ chỉ tạo/xóa cho chính mình, tab *Đăng ký lịch*; không tạo được lịch trong quá khứ) |
| POST | `/appointments` | patient | Đặt lịch (giữ chỗ + tạo thanh toán) |
| GET | `/appointments?status=` | đăng nhập | Lịch hẹn (theo vai trò) |
| GET | `/appointments/{id}` | chủ lịch/bác sĩ/admin | Chi tiết |
| POST | `/appointments/{id}/pay` | patient | Lấy lại link thanh toán |
| POST | `/appointments/{id}/cancel` | patient/doctor/admin | Hủy lịch (bệnh nhân bị giới hạn trước giờ khám 2 giờ; bác sĩ chỉ hủy lịch của mình, không bị giới hạn) |
| POST | `/appointments/{id}/complete` | doctor/admin | Hoàn thành khám |
| GET | `/payments/me` · `/payments/doctor` · `/payments` · `/payments/{id}` | chủ giao dịch / bác sĩ (giao dịch của lịch khám của mình) / admin | Giao dịch: `/payments/me` của bệnh nhân, `/payments/doctor` của bác sĩ, `/payments` toàn bộ (admin), `/payments/{id}` chi tiết (chủ/admin) |
| GET | `/payments/vnpay/return` · `/payments/vnpay/ipn` | công khai (xác minh chữ ký) | Callback VNPay |

Mã lỗi: `400` dữ liệu/nghiệp vụ không hợp lệ · `401` chưa xác thực · `403` không đủ quyền · `404` không tìm thấy · `409` xung đột (slot đã đặt, sai trạng thái) · `422` sai định dạng · `429` vượt giới hạn tốc độ · `502/503/504` lỗi từ service phụ thuộc.

Ví dụ nhanh bằng curl:
```bash
TOKEN=$(curl -s localhost:8080/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"patient@gmail.com","password":"patient123"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8080/api/doctors | head -c 400
curl -s localhost:8080/api/appointments -H "Authorization: Bearer $TOKEN"
```

---

## 8. Kiểm thử

```bash
# Unit/integration test từng service (không cần Docker, dùng SQLite + service giả)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
./scripts/run_tests.sh                                  # hoặc: cd services/auth && pytest

# End-to-end trên hệ thống đang chạy (qua gateway, PAYMENT_MODE=mock)
python tests/e2e_test.py
BASE_URL=https://xxxx.ngrok-free.app python tests/e2e_test.py
```

Phạm vi test: xác thực/phân quyền, validate dữ liệu, chống đặt trùng slot, luồng đặt lịch + thanh toán, bù trừ khi Payment lỗi, hết hạn thanh toán, hủy/hoàn tiền, quy tắc hủy trước giờ khám, idempotency của callback, retry khi service phụ thuộc chết, chữ ký VNPay (đúng/giả mạo).

---

## 9. Giám sát (Prometheus + Grafana)

- Mỗi service expose `/metrics` (thư viện `prometheus-fastapi-instrumentator`) gồm request count, latency histogram, trạng thái HTTP… cùng **chỉ số nghiệp vụ riêng**:
  - `medicare_appointments_total{status}` – số lần lịch hẹn chuyển trạng thái
  - `medicare_payments_total{status}` và `medicare_payment_amount_vnd_total`
- Prometheus (`monitoring/prometheus.yml`) scrape 4 service mỗi 5 giây.
- Grafana tự nạp datasource + dashboard (provisioning) – không cần cấu hình tay. Dashboard gồm: trạng thái UP từng service, tổng request, bộ nhớ, request rate, tỷ lệ lỗi 5xx, độ trễ p95, top endpoint, lịch hẹn/giao dịch theo trạng thái, doanh thu.

---

## 10. Cấu trúc thư mục

```
medicare/
├── docker-compose.yml        # 4 DB + 4 service + gateway + prometheus + grafana
├── .env.example              # cấu hình (JWT secret, VNPay, public URL, quy tắc nghiệp vụ)
├── gateway/                  # nginx.conf (routing, rate limit), proxy_params.conf
├── frontend/index.html       # giao diện web (vanilla JS) do gateway phục vụ
├── services/
│   ├── auth/ doctor/ appointment/ payment/
│   │   ├── Dockerfile · requirements.txt · pytest.ini
│   │   ├── app/  (config · database · models · schemas · security · main …)
│   │   └── tests/
├── monitoring/               # prometheus.yml + grafana provisioning + dashboard JSON
├── docs/ARCHITECTURE.md      # Use Case, kiến trúc, sequence, ERD, RBAC
├── tests/e2e_test.py         # test end-to-end qua gateway
└── scripts/run_tests.sh
```

---

## 11. Đối chiếu phiếu chấm (rubric)

| Tiêu chí | Đáp ứng ở đâu |
|---|---|
| Phân tích & thiết kế (1.5) | `docs/ARCHITECTURE.md`: Use Case, quy tắc nghiệp vụ, ERD 4 database, sequence, state diagram |
| Kiến trúc Microservices (1.5) | 4 service tách trách nhiệm + gateway; DB riêng; giao tiếp REST; sơ đồ kiến trúc |
| Chức năng & nghiệp vụ (1.5) | Tìm bác sĩ, xem slot, đặt/hủy/hoàn thành lịch, thanh toán, hoàn tiền, hết hạn, phân vai trò |
| Giao tiếp & tích hợp (1.0) | REST giữa service, retry/timeout, bù trừ; tích hợp VNPay (return + IPN); mã lỗi chuẩn |
| Dữ liệu & bảo mật (1.0) | DB per service, tham chiếu mềm; JWT + RBAC; bcrypt; xác minh email bằng OTP (HMAC, hết hạn, giới hạn số lần thử); khóa nội bộ `/internal`; HMAC VNPay; rate limit login |
| Đóng gói & triển khai (1.0) | Docker + Compose, healthcheck, `depends_on`; ngrok truy cập Internet |
| Giám sát (1.0) | Prometheus + Grafana dashboard có chỉ số kỹ thuật & nghiệp vụ |
| Kiểm thử & chất lượng mã (0.5) | pytest cho 4 service + e2e; cấu trúc module rõ ràng (config/models/schemas/security/main) |
| Báo cáo, Demo, Hỏi đáp (1.0) | Tài liệu này + kịch bản demo (mục 6) + mục 12 chuẩn bị câu hỏi |

---

## 12. Gợi ý trả lời câu hỏi phản biện

- **Vì sao mỗi service một database?** Độc lập triển khai/mở rộng, tránh coupling qua schema; đổi lại phải xử lý nhất quán bằng API + bù trừ.
- **Chống đặt trùng slot thế nào?** `UPDATE time_slots SET is_booked=true WHERE id=? AND is_booked=false` – thao tác nguyên tử ở DB, chỉ một request thành công.
- **Nếu Payment chết giữa chừng?** Khi tạo giao dịch lỗi → bù trừ ngay (nhả slot, hủy lịch). Khi đã thu tiền mà Appointment chết → Payment đánh dấu `notified=false` và worker gửi lại; nếu lịch đã hết hạn → tự hoàn tiền.
- **Vì sao service tự xác minh JWT thay vì gọi Auth?** Stateless, nhanh, Auth chết không kéo cả hệ thống chết. Nhược điểm: khó thu hồi token ngay (khắc phục bằng thời hạn ngắn).
- **Hướng nâng cao:** thay REST đồng bộ bằng message broker (RabbitMQ/Kafka) + outbox pattern; circuit breaker; JWT bất đối xứng (RS256) + refresh token; tracing (OpenTelemetry/Jaeger); CI/CD; Alembic migration.

---

## 13. Xử lý sự cố

| Vấn đề | Cách xử lý |
|---|---|
| Cổng 8080/3000/9090/800x bị chiếm | Đổi cổng bên trái trong `ports:` của `docker-compose.yml` |
| Service `unhealthy` / restart liên tục | `docker compose logs <tên-service>`; thường do DB chưa sẵn sàng – chờ thêm hoặc `docker compose up -d` lại |
| Đổi `POSTGRES_PASSWORD` rồi không kết nối được | Volume cũ giữ mật khẩu cũ: `docker compose down -v` rồi chạy lại |
| Thanh toán VNPay báo sai chữ ký | Kiểm tra `VNPAY_TMN_CODE`/`VNPAY_HASH_SECRET`, đảm bảo không có khoảng trắng thừa |
| VNPay không quay về hệ thống | `PUBLIC_BASE_URL` phải đúng URL ngrok hiện tại (ngrok miễn phí đổi URL mỗi lần chạy) |
| Không nhận được mail OTP | Kiểm tra mục Spam; `docker compose logs auth-service` xem lỗi SMTP (sai App Password / chưa bật 2FA); chưa cấu hình SMTP thì mã nằm trong log (`grep OTP`) |
| Hết slot trống khi demo | Đăng nhập admin → tab *Quản trị* → *Tạo lịch làm việc*, hoặc `docker compose down -v` để seed lại |
| Dashboard Grafana trống | Chạy `python tests/e2e_test.py` để sinh lưu lượng; kiểm tra Prometheus → Targets đều UP |