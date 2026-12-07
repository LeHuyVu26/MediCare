# MediCare – Phân tích & Thiết kế hệ thống

## 1. Yêu cầu

### 1.1 Tác nhân (Actor)
| Actor | Mô tả |
|---|---|
| Bệnh nhân (patient) | Đăng ký, tìm bác sĩ, đặt lịch, thanh toán, hủy lịch |
| Bác sĩ (doctor) | Quản lý lịch làm việc của mình, xem lịch khám, đánh dấu hoàn thành, xem lịch sử thanh toán của lịch khám của mình |
| Quản trị viên (admin) | Quản lý chuyên khoa, bác sĩ, tài khoản, xem toàn bộ lịch hẹn & giao dịch |
| Cổng thanh toán (VNPay / mock) | Hệ thống bên ngoài, trả kết quả thanh toán |
| Gmail SMTP | Hệ thống bên ngoài, gửi email chứa mã OTP xác minh |
| Hệ thống nội bộ (Doctor, Appointment, Payment Service, worker nền) | Actor hệ thống: gọi `/internal/*` giữa các service, tự động hết hạn lịch, gửi lại kết quả |

### 1.2 Use Case

#### 1.2.1 Tổng quát toàn hệ thống

```mermaid
flowchart LR
    P([Bệnh nhân])
    M([Gmail SMTP])
    D([Bác sĩ])
    A([Quản trị viên])
    G([Cổng thanh toán VNPay])
    subgraph SYS["Overview Use Case"]
        UC1(Đăng ký)
        UC14(Xác minh email bằng OTP)
        UC0(Đăng nhập)
        UC2(Tìm bác sĩ theo chuyên khoa, tên)
        UC3(Xem lịch trống của bác sĩ)
        UC4(Đặt lịch khám)
        UC5(Thanh toán trực tuyến)
        UC6(Xem lịch hẹn của mình)
        UC9(Xem lịch khám của mình)
        UC13(Xem tất cả lịch hẹn và giao dịch)
        UC19(Hủy lịch hẹn)
        UC17(Hoàn tiền nếu đã thanh toán)
        UC10(Đánh dấu hoàn thành)
        UC7(Xem lịch sử thanh toán của mình)
        UC15(Xem lịch sử thanh toán của lịch khám của mình)
        UC8(Quản lý lịch làm việc)
        UC11(Quản lý chuyên khoa và bác sĩ)
        UC12(Tạo tài khoản đăng nhập cho bác sĩ)
        UC16(Quản lý tài khoản)
    end
    P --- UC1
    UC1 -. include .-> UC14
    UC14 --- M
    P --- UC0
    D --- UC0
    A --- UC0
    P --- UC2
    P --- UC3
    P --- UC4
    UC4 -. include .-> UC3
    UC4 -. include .-> UC5
    UC5 --- G
    P --- UC6
    D --- UC9
    A --- UC13
    P --- UC19
    D --- UC19
    A --- UC19
    UC17 -. extend .-> UC19
    D --- UC10
    A --- UC10
    P --- UC7
    D --- UC15
    D --- UC8
    A --- UC8
    A --- UC11
    UC11 -. include .-> UC12
    A --- UC16
```

#### 1.2.2 Auth Service

```mermaid
flowchart LR
    P([Bệnh nhân])
    M([Gmail SMTP])
    D([Bác sĩ])
    AD([Quản trị viên])
    subgraph SYS["Auth Service"]
        A1(Đăng ký bằng Gmail)
        A2(Xác minh email bằng OTP)
        A3(Gửi lại mã OTP)
        A4(Đăng nhập)
        A6(Xem danh sách tài khoản)
        A7(Tạo tài khoản bác sĩ / admin)
    end
    P --- A1
    A1 -. include .-> A2
    A2 --- M
    P --- A3
    P --- A4
    D --- A4
    AD --- A4
    AD --- A6
    AD --- A7
```
#### 1.2.3 Doctor Service

```mermaid
flowchart LR
    P([Bệnh nhân / khách])
    D([Bác sĩ])
    AD([Quản trị viên])
    AU([Auth Service])
    subgraph SYS["Doctor Service"]
        B1(Tìm bác sĩ theo chuyên khoa, tên)
        B2(Xem lịch trống của bác sĩ)
        B3(Tạo / sinh hàng loạt / xóa slot của mình)
        B4(Quản lý chuyên khoa)
        B5(Thêm / sửa bác sĩ)
        B6(Tạo tài khoản đăng nhập)
    end
    P --- B1
    P --- B2
    D --- B3
    AD --- B3
    AD --- B4
    AD --- B5
    B5 -. include .-> B6
    B6 --- AU
```

#### 1.2.4 Appointment Service

#### 1.2.4 Appointment Service

```mermaid
flowchart LR
    P([Bệnh nhân])
    DO([Doctor Service])
    PA([Payment Service])
    D([Bác sĩ])
    AD([Quản trị viên])
    subgraph SYS["Appointment Service"]
        C1(Đặt lịch khám)
        C2(Giữ slot)
        C3(Tạo giao dịch thanh toán)
        C4(Thanh toán lại lịch đang chờ)
        C5(Xem lịch hẹn của mình)
        C6(Xem lịch khám của mình)
        C7(Xem tất cả lịch hẹn)
        C8(Hủy lịch)
        C12(Nhả slot và hoàn tiền)
        C9(Đánh dấu hoàn thành)
        C10(Báo kết quả thanh toán)
    end
    P --- C1
    C1 -. include .-> C2
    C2 --- DO
    C1 -. include .-> C3
    C3 --- PA
    P --- C4
    P --- C5
    D --- C6
    AD --- C7
    P --- C8
    D --- C8
    AD --- C8
    C8 -. include .-> C12
    D --- C9
    AD --- C9
    PA --- C10
```

#### 1.2.5 Payment Service

```mermaid
flowchart LR
    P([Bệnh nhân])
    G([Cổng VNPay / mock])
    D([Bác sĩ])
    AD([Quản trị viên])
    AP([Appointment Service])
    subgraph SYS["Payment Service"]
        E1(Thanh toán lịch hẹn)
        E2(Gửi kết quả return / IPN)
        E7(Hoàn tiền)
        E3(Xem lịch sử thanh toán của mình)
        E4(Xem thanh toán của lịch khám của mình)
        E8(Hỏi Appointment danh sách lịch của bác sĩ)
        E5(Xem tất cả giao dịch)
        E6(Tạo / hủy giao dịch)
    end
    P --- E1
    E1 --- G
    G --- E2
    E7 -. extend .-> E2
    P --- E3
    D --- E4
    E4 -. include .-> E8
    AD --- E5
    AP --- E6
    E7 -. extend .-> E6
```

### 1.3 Quy tắc nghiệp vụ chính
1. Một khung giờ (slot) chỉ được đặt bởi **một** bệnh nhân (giữ chỗ nguyên tử ở Doctor Service).
2. Lịch mới ở trạng thái `PENDING_PAYMENT`, hết hạn sau `PAYMENT_TIMEOUT_MINUTES` (15') nếu chưa thanh toán → `EXPIRED`, slot được nhả.
3. Thanh toán thành công → `CONFIRMED`. Thanh toán thất bại → vẫn giữ chỗ, được thanh toán lại trước khi hết hạn.
4. Lịch đã xác nhận chỉ được hủy trước giờ khám ≥ `CANCEL_BEFORE_HOURS` (2 giờ); bác sĩ (lịch của mình) và admin không bị giới hạn. Hủy lịch đã thanh toán → hoàn tiền (`REFUNDED`).
5. Mỗi bệnh nhân tối đa 3 lịch đang chờ thanh toán (chống giữ chỗ ảo).
6. Tiền về sau khi lịch đã hết hạn/bị hủy → Payment Service tự động hoàn tiền.
7. Phí khám = 0 → xác nhận ngay, không qua thanh toán.

## 2. Kiến trúc Microservices

```mermaid
flowchart TB
    U([Trình duyệt / Postman]) -->|HTTPS| N[ngrok]
    N --> GW
    U -->|localhost:8080| GW
    subgraph Docker Compose
      GW["API Gateway + Web UI<br/>(Nginx :80)<br/>rate limit · routing"]
      GW -->|/api/auth| AU[Auth Service<br/>FastAPI]
      GW -->|/api/doctors, /api/specialties| DO[Doctor Service<br/>FastAPI]
      GW -->|/api/appointments| AP[Appointment Service<br/>FastAPI]
      GW -->|/api/payments| PA[Payment Service<br/>FastAPI]
      AU --- AUDB[(auth_db<br/>PostgreSQL)]
      DO --- DODB[(doctor_db<br/>PostgreSQL)]
      AP --- APDB[(appointment_db<br/>PostgreSQL)]
      PA --- PADB[(payment_db<br/>PostgreSQL)]
      AP -- "REST: giữ/nhả slot" --> DO
      AP -- "REST: tạo/hủy giao dịch" --> PA
      PA -- "REST: báo kết quả" --> AP
      PA -- "REST: hỏi lịch của bác sĩ" --> AP
      DO -- "REST: tạo/xóa tài khoản bác sĩ" --> AU
      AU -- "SMTP: gửi OTP" --> SM[Gmail SMTP]
      PR[Prometheus] -. scrape /metrics .-> AU & DO & AP & PA
      GR[Grafana :3000] --> PR
    end
    PA <-->|redirect · return · IPN| VNP[VNPay Sandbox]
```

### 2.1 Trách nhiệm từng service
| Service | Sở hữu dữ liệu | Trách nhiệm | Gọi tới |
|---|---|---|---|
| **Auth** | `users`, `email_otps` | Đăng ký, xác minh OTP, đăng nhập, cấp JWT (HS256), phân quyền, quản lý tài khoản | Gmail SMTP |
| **Doctor** | `specialties`, `doctors`, `time_slots` | Hồ sơ bác sĩ, lịch làm việc, giữ/nhả slot nguyên tử, tạo tài khoản đăng nhập cho bác sĩ | Auth |
| **Appointment** | `appointments` | Điều phối quy trình đặt lịch, trạng thái lịch, hết hạn thanh toán, hủy/hoàn thành | Doctor, Payment |
| **Payment** | `payments` | Tạo giao dịch, tích hợp VNPay/mock, xác minh chữ ký, đồng bộ kết quả, hoàn tiền, lịch sử thanh toán của bác sĩ (hỏi Appointment Service danh sách lịch của bác sĩ rồi lọc) | Appointment, VNPay |
| **Gateway** | – | Điểm vào duy nhất, định tuyến, giới hạn tốc độ, phục vụ giao diện web | tất cả |

### 2.2 Nguyên tắc thiết kế
- **Database per service**: 4 PostgreSQL riêng biệt. Không join chéo DB, không foreign key xuyên service – chỉ lưu ID tham chiếu mềm (`patient_id`, `doctor_id`, `slot_id`, `appointment_id`…).
- **Xác thực stateless**: Auth cấp JWT; các service tự xác minh bằng chung `JWT_SECRET` → không phải gọi Auth cho mỗi request (giảm coupling, tăng độ sẵn sàng).
- **Endpoint nội bộ** `/internal/*` được bảo vệ bằng header `X-Internal-Key` và **không** được Gateway định tuyến ra ngoài.
- **Snapshot dữ liệu hiển thị**: `appointments` lưu sẵn tên bác sĩ, chuyên khoa, giờ khám → danh sách lịch hẹn không phụ thuộc runtime vào Doctor Service.
- **Giao tiếp đồng bộ REST** (đúng yêu cầu đề) + cơ chế **bù trừ (saga compensation)** và **retry nền** để đảm bảo nhất quán cuối cùng (eventual consistency).

### 2.3 Xử lý lỗi & nhất quán dữ liệu
| Tình huống | Cách xử lý |
|---|---|
| Hai người đặt cùng slot | `UPDATE … WHERE is_booked = false` nguyên tử; người thứ hai nhận `409` |
| Payment Service lỗi khi đang đặt lịch | Hủy lịch + nhả slot (bù trừ), trả `502` |
| Doctor/Payment tạm thời không phản hồi khi hủy/hết hạn | Lịch đánh dấu `needs_cleanup`, worker thử lại mỗi 30s |
| Appointment Service chết khi nhận kết quả thanh toán | Payment đánh dấu `notified=false`, worker gửi lại |
| IPN/return gửi trùng | Xử lý idempotent (chỉ xử lý khi `PENDING`) |
| Gửi mail OTP lỗi (SMTP down) | Tài khoản vẫn được tạo ở trạng thái chưa xác minh, trả `503`; bệnh nhân bấm *Gửi lại mã* (không bị cooldown) |
| Nhập sai OTP nhiều lần | Tối đa 5 lần/mã rồi khóa mã (`429`), phải gửi lại để lấy mã mới; gateway giới hạn tốc độ riêng cho 3 endpoint này |
| Appointment Service lỗi khi bác sĩ xem lịch sử thanh toán | Payment trả `503`/`504` (không trả danh sách rỗng, tránh hiểu nhầm là chưa có giao dịch) |
| Chữ ký VNPay sai / số tiền không khớp | Từ chối, không đổi trạng thái |
| Service phụ thuộc timeout / mất kết nối | `504` / `503` kèm thông báo rõ ràng; retry ngắn khi chưa kết nối được |

### 2.4 Kiến trúc chi tiết từng service

#### Auth Service
```mermaid
flowchart LR
    GW[Gateway Nginx] -->|"/api/auth, giới hạn tốc độ"| AU[Auth Service]
    DO[Doctor Service] -->|"/internal/users tạo, xóa"| AU
    AU --- DB[(auth_db)]
    AU -->|gửi OTP| SM[Gmail SMTP]
    PR[Prometheus] -. "/metrics" .-> AU
```

#### Doctor Service
```mermaid
flowchart LR
    GW[Gateway Nginx] -->|"/api/specialties, /api/doctors"| DO[Doctor Service]
    AP[Appointment Service] -->|"reserve, release slot"| DO
    DO -->|"tạo, xóa tài khoản bác sĩ"| AU[Auth Service]
    DO --- DB[(doctor_db)]
    PR[Prometheus] -. "/metrics" .-> DO
```

#### Appointment Service
```mermaid
flowchart LR
    GW[Gateway Nginx] -->|"/api/appointments"| AP[Appointment Service]
    AP -->|"reserve, release slot"| DO[Doctor Service]
    AP -->|"tạo, hủy giao dịch"| PA[Payment Service]
    PA -->|"báo kết quả thanh toán"| AP
    PA -->|"hỏi lịch của bác sĩ"| AP
    AP --- DB[(appointment_db)]
    W[Worker nền 30 giây] -->|"hết hạn lịch, dọn needs_cleanup"| AP
    PR[Prometheus] -. "/metrics" .-> AP
```

#### Payment Service
```mermaid
flowchart LR
    GW[Gateway Nginx] -->|"/api/payments"| PA[Payment Service]
    AP[Appointment Service] -->|"tạo, hủy giao dịch"| PA
    PA -->|"báo kết quả thanh toán"| AP
    PA -->|"hỏi lịch của bác sĩ"| AP
    PA <-->|"redirect, return, IPN"| VNP[VNPay Sandbox]
    PA --- DB[(payment_db)]
    W[Worker nền 30 giây] -->|"gửi lại kết quả chưa báo, hoàn tiền"| PA
    PR[Prometheus] -. "/metrics" .-> PA
```

## 3. Luồng đặt lịch & thanh toán

### 3.1 Admin thêm bác sĩ (Doctor → Auth, saga bù trừ)

```mermaid
sequenceDiagram
    actor AD as Admin
    participant GW as Gateway
    participant DO as Doctor Service
    participant AU as Auth Service
    AD->>GW: POST /api/doctors {hồ sơ, email, mật khẩu}
    GW->>DO: kiểm tra JWT role=admin + chuyên khoa tồn tại
    DO->>AU: POST /internal/users (X-Internal-Key)
    AU-->>DO: 201 {id} (tài khoản role=doctor, đã xác minh)
    DO->>DO: lưu hồ sơ bác sĩ với user_id = id
    alt lưu hồ sơ lỗi
        DO->>AU: DELETE /internal/users/{id} (bù trừ)
    end
    DO-->>AD: 201 {bác sĩ}
```
Email trùng → Auth trả 409 và **không** tạo hồ sơ. Admin không cần tạo tài khoản riêng rồi nhập tay `user_id`.

### 3.2 Đăng ký & xác minh email (OTP)

```mermaid
sequenceDiagram
    actor BN as Bệnh nhân
    participant GW as Gateway
    participant AU as Auth Service
    participant SM as Gmail SMTP
    BN->>GW: POST /api/auth/register {họ tên, Gmail, mật khẩu}
    GW->>AU: (giới hạn tốc độ) kiểm tra @gmail.com + định dạng
    AU->>AU: tạo user (is_verified=false) + sinh OTP, lưu HMAC
    AU->>SM: gửi email chứa mã 6 số
    AU-->>BN: 201 {email, otp_expires_in, resend_after}
    BN->>GW: POST /api/auth/verify-email {email, code}
    GW->>AU: kiểm tra hạn dùng, số lần thử, so khớp HMAC
    AU->>AU: is_verified=true, xóa OTP
    AU-->>BN: 200 {access_token, user}
```
Chưa xác minh → `POST /auth/login` trả `403 EMAIL_NOT_VERIFIED` (sau khi đã đúng mật khẩu).

### 3.3 Đặt lịch & thanh toán

```mermaid
sequenceDiagram
    actor BN as Bệnh nhân
    participant GW as Gateway
    participant AP as Appointment
    participant DO as Doctor
    participant PA as Payment
    participant VN as VNPay/Mock

    BN->>GW: POST /api/appointments {slot_id}
    GW->>AP: (JWT)
    AP->>DO: POST /internal/slots/{id}/reserve
    DO-->>AP: slot + bác sĩ + phí (hoặc 409)
    alt phí khám lớn hơn 0
        AP->>AP: tạo lịch PENDING_PAYMENT
        AP->>PA: POST /internal/payments
        PA-->>AP: payment_url
        AP-->>BN: 201 {appointment, payment_url}
        BN->>VN: mở payment_url, thanh toán
        VN-->>BN: redirect /api/payments/vnpay/return
        BN->>PA: return (xác minh chữ ký)
        PA->>AP: POST /internal/appointments/{id}/payment-result
        AP->>AP: PENDING_PAYMENT → CONFIRMED
        PA-->>BN: redirect /?payment=success
        VN->>PA: IPN (server-to-server, song song)
    else phí khám bằng 0
        AP->>AP: tạo lịch CONFIRMED ngay, không qua thanh toán
        AP-->>BN: 201 {appointment}
    end
```

### 3.4 Hủy lịch & hoàn tiền

```mermaid
sequenceDiagram
    actor U as Bệnh nhân / Bác sĩ / Admin
    participant GW as Gateway
    participant AP as Appointment
    participant DO as Doctor
    participant PA as Payment
    U->>GW: POST /api/appointments/{id}/cancel
    GW->>AP: (JWT)
    AP->>AP: kiểm tra quyền, trạng thái, bệnh nhân phải hủy trước giờ khám ≥ 2h
    AP->>AP: CANCELLED + needs_cleanup
    AP->>DO: POST /internal/slots/{id}/release
    AP->>PA: POST /internal/payments/{id}/void
    PA->>PA: PENDING/FAILED thành CANCELLED, SUCCESS thành REFUNDED
    AP->>AP: needs_cleanup = false
    AP-->>U: 200 {appointment}
    Note over AP,PA: Doctor/Payment lỗi thì giữ needs_cleanup, worker thử lại mỗi 30s. Lịch hết hạn cũng dọn theo cách này
```

### 3.5 Bác sĩ xem lịch sử thanh toán của mình

```mermaid
sequenceDiagram
    actor BS as Bác sĩ
    participant GW as Gateway
    participant PA as Payment
    participant AP as Appointment
    BS->>GW: GET /api/payments/doctor
    GW->>PA: (JWT, role = doctor)
    PA->>AP: GET /internal/appointments/by-doctor/{user_id}
    alt Appointment phản hồi
        AP-->>PA: [{id, patient_name}]
        PA->>PA: chỉ lấy giao dịch có appointment_id thuộc danh sách
        PA-->>BS: 200 [giao dịch của mình, không có txn_ref]
    else Appointment lỗi hoặc quá chậm
        PA-->>BS: 503 hoặc 504
    end
```

### Vòng đời lịch hẹn

```mermaid
stateDiagram-v2
    [*] --> PENDING_PAYMENT: đặt lịch
    PENDING_PAYMENT --> CONFIRMED: thanh toán thành công
    PENDING_PAYMENT --> EXPIRED: quá hạn thanh toán
    PENDING_PAYMENT --> CANCELLED: bệnh nhân, bác sĩ hoặc admin hủy
    CONFIRMED --> CANCELLED: hủy + hoàn tiền, bệnh nhân phải hủy trước giờ khám ≥ 2h, bác sĩ và admin không giới hạn
    CONFIRMED --> COMPLETED: bác sĩ hoặc admin hoàn thành
```

### Vòng đời thanh toán

```mermaid
stateDiagram-v2
    [*] --> PENDING: tạo giao dịch
    PENDING --> SUCCESS: cổng báo thành công
    PENDING --> FAILED: cổng báo thất bại
    FAILED --> PENDING: thanh toán lại, tạo txn_ref mới
    PENDING --> CANCELLED: hủy lịch, vô hiệu link
    FAILED --> CANCELLED: hủy lịch
    SUCCESS --> REFUNDED: hủy lịch hoặc lịch đã hết hạn, hoàn tiền
```

## 4. Thiết kế cơ sở dữ liệu (ERD)

> Đường nét đứt = tham chiếu mềm giữa các service (không có FK).

### 4.1 auth_db

```mermaid
erDiagram
    USERS {
        int id PK
        string email UK
        string password_hash
        string full_name
        string role "patient|doctor|admin"
        bool is_active
        bool is_verified "false cho tới khi nhập đúng OTP"
        datetime created_at
    }
    USERS ||--o| EMAIL_OTPS : "mã OTP đang chờ"
    EMAIL_OTPS {
        int id PK
        int user_id FK "UNIQUE - tối đa 1 mã/tài khoản"
        string code_hash "HMAC-SHA256, không lưu mã rõ"
        datetime expires_at
        datetime sent_at
        int attempts
    }
```

### 4.2 doctor_db

```mermaid
erDiagram
    SPECIALTIES ||--o{ DOCTORS : "có"
    DOCTORS ||--o{ TIME_SLOTS : "có lịch"
    SPECIALTIES { int id PK  string name UK  string description }
    DOCTORS {
        int id PK
        int user_id "tham chiếu mềm -> auth.users.id"
        string full_name
        int specialty_id FK
        text bio
        int years_experience
        int consultation_fee
        bool is_active
    }
    TIME_SLOTS {
        int id PK
        int doctor_id FK
        datetime start_time "UNIQUE(doctor_id,start_time)"
        datetime end_time
        bool is_booked
    }
```

### 4.3 appointment_db

```mermaid
erDiagram
    APPOINTMENTS {
        int id PK
        int patient_id "mềm -> auth.users.id"
        string patient_name
        int doctor_id "mềm -> doctor.doctors.id"
        int doctor_user_id "mềm -> auth.users.id"
        int slot_id "mềm -> doctor.time_slots.id"
        int payment_id "mềm -> payment.payments.id"
        string doctor_name "snapshot"
        string specialty_name "snapshot"
        datetime start_time "snapshot"
        datetime end_time "snapshot"
        int fee
        string reason
        string status
        bool needs_cleanup
        datetime created_at
        datetime updated_at
        datetime expires_at
    }
```

### 4.4 payment_db

```mermaid
erDiagram
    PAYMENTS {
        int id PK
        int appointment_id UK "mềm -> appointment.appointments.id"
        int user_id "mềm -> auth.users.id"
        int amount
        string description
        string status "PENDING|SUCCESS|FAILED|CANCELLED|REFUNDED"
        string method "MOCK|VNPAY"
        string txn_ref UK
        string provider_txn_no
        string response_code
        bool notified
        datetime created_at
        datetime updated_at
        datetime paid_at
    }
```

## 5. Phân quyền (RBAC)
| Endpoint | patient | doctor | admin | công khai |
|---|:-:|:-:|:-:|:-:|
| `POST /auth/register`, `/auth/verify-email`, `/auth/resend-otp`, `POST /auth/login` | | | | ✅ |
| `GET /doctors`, `/specialties`, `/doctors/{id}/slots` | | | | ✅ |
| `POST /specialties`, `POST/PUT /doctors` | | | ✅ | |
| `POST /doctors/{id}/slots*`, `DELETE …/slots/{id}` | | ✅ (của mình) | ✅ | |
| `POST /appointments`, `POST /appointments/{id}/pay` | ✅ | | | |
| `GET /appointments` | của mình | lịch khám của mình | tất cả | |
| `POST /appointments/{id}/cancel` | ✅ (của mình) | ✅ (lịch của mình) | ✅ | |
| `POST /appointments/{id}/complete` | | ✅ (của mình) | ✅ | |
| `GET /payments/me` | ✅ (của mình) | | ✅ | |
| `GET /payments/doctor` | ✗ | ✅ (chỉ lịch khám của mình) | ✗ | |
| `GET /payments` | ✗ | ✗ | ✅ (tất cả) | |
| `/payments/vnpay/return`, `/ipn` (xác minh HMAC) | | | | ✅ |
| `/internal/*` | chỉ service-to-service (`X-Internal-Key`), không qua Gateway | | | |