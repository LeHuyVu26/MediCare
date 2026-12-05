"""MediCare - Doctor Service: chuyên khoa, hồ sơ bác sĩ, lịch làm việc (time slot).

Là nơi DUY NHẤT sở hữu dữ liệu bác sĩ & khung giờ. Appointment Service giữ/nhả slot qua các
endpoint /internal/* (bảo vệ bằng X-Internal-Key, không được gateway công khai).
"""
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta

from fastapi import Depends, FastAPI, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth_client, models, schemas
from .config import SEED_DEMO_DATA
from .database import SessionLocal, get_db, init_db
from .security import CurrentUser, get_current_user, require_internal, require_roles

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [doctor] %(message)s")
logger = logging.getLogger("doctor")


# ------------------------------------------------------------------ helpers
def generate_slots(db: Session, doctor_id: int, day: date, start: time, end: time, minutes: int):
    """Sinh các slot liên tiếp trong ngày, bỏ qua slot đã tồn tại."""
    day_start = datetime.combine(day, time.min)
    existing = set(
        db.scalars(
            select(models.TimeSlot.start_time).where(
                models.TimeSlot.doctor_id == doctor_id,
                models.TimeSlot.start_time >= day_start,
                models.TimeSlot.start_time < day_start + timedelta(days=1),
            )
        )
    )
    created, cursor, limit = [], datetime.combine(day, start), datetime.combine(day, end)
    step = timedelta(minutes=minutes)
    while cursor + step <= limit:
        if cursor not in existing:
            slot = models.TimeSlot(doctor_id=doctor_id, start_time=cursor, end_time=cursor + step)
            db.add(slot)
            created.append(slot)
        cursor += step
    db.commit()
    return created


def seed_demo_data() -> None:
    with SessionLocal() as db:
        if db.scalar(select(models.Specialty.id).limit(1)) is not None:
            return
        specialties = [
            ("Nội tổng quát", "Khám và điều trị các bệnh nội khoa thường gặp"),
            ("Tim mạch", "Bệnh lý tim, huyết áp, mạch máu"),
            ("Nhi khoa", "Chăm sóc sức khỏe trẻ em"),
            ("Da liễu", "Các bệnh về da, tóc, móng"),
            ("Tai Mũi Họng", "Bệnh lý tai, mũi, họng"),
        ]
        sp = {}
        for name, desc in specialties:
            obj = models.Specialty(name=name, description=desc)
            db.add(obj)
            sp[name] = obj
        db.flush()
        doctors = [
            # user_id=2 trùng với tài khoản bác sĩ demo (doctor@gmail.com) do Auth Service seed
            ("BS. Nguyễn Văn An", "Nội tổng quát", 15, 200000, 2, "15 năm kinh nghiệm nội khoa, từng công tác tại BV Chợ Rẫy."),
            ("BS. Lê Thị Bình", "Tim mạch", 12, 350000, None, "Chuyên gia tim mạch can thiệp, nghiên cứu tăng huyết áp."),
            ("BS. Phạm Quốc Cường", "Tim mạch", 20, 450000, None, "Hơn 20 năm điều trị bệnh mạch vành và suy tim."),
            ("BS. Trần Minh Đức", "Nhi khoa", 10, 250000, None, "Tư vấn dinh dưỡng và phát triển cho trẻ em."),
            ("BS. Võ Thanh Hà", "Da liễu", 8, 300000, None, "Điều trị mụn, viêm da cơ địa, dị ứng da."),
            ("BS. Đặng Hoàng Long", "Tai Mũi Họng", 11, 280000, None, "Nội soi tai mũi họng, điều trị viêm xoang."),
        ]
        objs = []
        for name, spec, years, fee, user_id, bio in doctors:
            d = models.Doctor(
                full_name=name, specialty_id=sp[spec].id, years_experience=years,
                consultation_fee=fee, user_id=user_id, bio=bio,
            )
            db.add(d)
            objs.append(d)
        db.commit()
        today = date.today()
        for d in objs:
            for offset in range(0, 8):
                day = today + timedelta(days=offset)
                if day.weekday() == 6:  # nghỉ Chủ nhật
                    continue
                generate_slots(db, d.id, day, time(8, 0), time(11, 30), 30)
                generate_slots(db, d.id, day, time(13, 30), time(16, 30), 30)
        logger.info("Đã seed dữ liệu demo: %s chuyên khoa, %s bác sĩ", len(specialties), len(objs))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if SEED_DEMO_DATA:
        seed_demo_data()
    yield


app = FastAPI(
    title="MediCare - Doctor Service",
    version="1.0.0",
    description="Quản lý chuyên khoa, bác sĩ và lịch làm việc.",
    lifespan=lifespan,
)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "doctor"}


def _get_doctor_or_404(db: Session, doctor_id: int) -> models.Doctor:
    doctor = db.get(models.Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bác sĩ")
    return doctor


def _ensure_can_manage_slots(user: CurrentUser, doctor: models.Doctor) -> None:
    if user.role == "admin":
        return
    if user.role == "doctor" and doctor.user_id == user.id:
        return
    raise HTTPException(status_code=403, detail="Chỉ admin hoặc chính bác sĩ mới được quản lý lịch làm việc")


# ------------------------------------------------------------------ specialties
@app.get("/specialties", response_model=list[schemas.SpecialtyOut], tags=["specialties"])
def list_specialties(db: Session = Depends(get_db)):
    return db.scalars(select(models.Specialty).order_by(models.Specialty.name)).all()


@app.post("/specialties", response_model=schemas.SpecialtyOut, status_code=201, tags=["specialties"])
def create_specialty(
    body: schemas.SpecialtyIn,
    _: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    obj = models.Specialty(name=body.name.strip(), description=body.description)
    db.add(obj)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Chuyên khoa đã tồn tại")
    return obj


# ------------------------------------------------------------------ doctors
@app.get("/doctors", response_model=list[schemas.DoctorOut], tags=["doctors"])
def list_doctors(
    specialty_id: int | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
):
    """Tìm bác sĩ theo chuyên khoa và/hoặc tên."""
    query = select(models.Doctor).where(models.Doctor.is_active.is_(True)).order_by(models.Doctor.full_name)
    if specialty_id:
        query = query.where(models.Doctor.specialty_id == specialty_id)
    if q:
        query = query.where(models.Doctor.full_name.ilike(f"%{q.strip()}%"))
    return db.scalars(query).unique().all()


@app.get("/doctors/{doctor_id}", response_model=schemas.DoctorOut, tags=["doctors"])
def get_doctor(doctor_id: int, db: Session = Depends(get_db)):
    return _get_doctor_or_404(db, doctor_id)


@app.post("/doctors", response_model=schemas.DoctorOut, status_code=201, tags=["doctors"])
def create_doctor(
    body: schemas.DoctorIn,
    _: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Thêm bác sĩ. Nếu có email + mật khẩu: nhờ Auth Service tạo tài khoản đăng nhập rồi gắn `user_id` vào hồ sơ.

    Hai dữ liệu nằm ở hai service/DB khác nhau nên làm theo kiểu saga: tạo tài khoản -> lưu hồ sơ;
    nếu lưu hồ sơ lỗi thì gọi Auth xóa tài khoản vừa tạo (bù trừ), tránh để lại tài khoản mồ côi.
    """
    if db.get(models.Specialty, body.specialty_id) is None:
        raise HTTPException(status_code=404, detail="Chuyên khoa không tồn tại")  # kiểm tra trước khi tạo tài khoản
    data = body.model_dump(exclude={"email", "password"})
    new_account_id = None
    if body.email:
        if body.password is None:
            raise HTTPException(status_code=422, detail="Mật khẩu là bắt buộc khi tạo tài khoản")
        try:
            new_account_id = auth_client.create_doctor_account(body.email, body.password, body.full_name)
        except auth_client.AccountError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        data["user_id"] = new_account_id
    doctor = models.Doctor(**data)
    db.add(doctor)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if new_account_id is not None:
            auth_client.delete_account(new_account_id)
        raise
    db.refresh(doctor)
    return doctor


@app.put("/doctors/{doctor_id}", response_model=schemas.DoctorOut, tags=["doctors"])
def update_doctor(
    doctor_id: int,
    body: schemas.DoctorUpdate,
    _: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    doctor = _get_doctor_or_404(db, doctor_id)
    data = body.model_dump(exclude_unset=True)
    if "specialty_id" in data and db.get(models.Specialty, data["specialty_id"]) is None:
        raise HTTPException(status_code=404, detail="Chuyên khoa không tồn tại")
    for key, value in data.items():
        setattr(doctor, key, value)
    db.commit()
    db.refresh(doctor)
    return doctor


# ------------------------------------------------------------------ slots
@app.get("/doctors/{doctor_id}/slots", response_model=list[schemas.SlotOut], tags=["slots"])
def list_slots(
    doctor_id: int,
    day: date | None = None,
    only_available: bool = True,
    db: Session = Depends(get_db),
):
    """Danh sách khung giờ của bác sĩ. Mặc định chỉ trả slot còn trống và chưa qua."""
    _get_doctor_or_404(db, doctor_id)
    query = select(models.TimeSlot).where(models.TimeSlot.doctor_id == doctor_id)
    if day:
        start = datetime.combine(day, time.min)
        query = query.where(models.TimeSlot.start_time >= start, models.TimeSlot.start_time < start + timedelta(days=1))
    if only_available:
        query = query.where(models.TimeSlot.is_booked.is_(False), models.TimeSlot.start_time > datetime.now())
    return db.scalars(query.order_by(models.TimeSlot.start_time)).all()


@app.post("/doctors/{doctor_id}/slots", response_model=list[schemas.SlotOut], status_code=201, tags=["slots"])
def create_slots(
    doctor_id: int,
    body: list[schemas.SlotIn],
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doctor = _get_doctor_or_404(db, doctor_id)
    _ensure_can_manage_slots(user, doctor)
    slots = []
    for item in body:
        if item.end_time <= item.start_time:
            raise HTTPException(status_code=400, detail="Giờ kết thúc phải sau giờ bắt đầu")
        if item.start_time < datetime.now():
            raise HTTPException(status_code=400, detail="Không thể tạo lịch làm việc trong quá khứ")
        slots.append(models.TimeSlot(doctor_id=doctor_id, start_time=item.start_time, end_time=item.end_time))
    db.add_all(slots)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Có khung giờ bị trùng với lịch đã tạo")
    return slots


@app.post("/doctors/{doctor_id}/slots/generate", response_model=list[schemas.SlotOut], status_code=201, tags=["slots"])
def generate_slots_endpoint(
    doctor_id: int,
    body: schemas.SlotGenerateIn,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doctor = _get_doctor_or_404(db, doctor_id)
    _ensure_can_manage_slots(user, doctor)
    if body.end <= body.start:
        raise HTTPException(status_code=400, detail="Giờ kết thúc phải sau giờ bắt đầu")
    if body.day < date.today():
        raise HTTPException(status_code=400, detail="Không thể tạo lịch làm việc cho ngày đã qua")
    return generate_slots(db, doctor_id, body.day, body.start, body.end, body.duration_minutes)


@app.delete("/doctors/{doctor_id}/slots/{slot_id}", status_code=204, tags=["slots"])
def delete_slot(
    doctor_id: int,
    slot_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doctor = _get_doctor_or_404(db, doctor_id)
    _ensure_can_manage_slots(user, doctor)
    slot = db.get(models.TimeSlot, slot_id)
    if slot is None or slot.doctor_id != doctor_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy khung giờ")
    if slot.is_booked:
        raise HTTPException(status_code=409, detail="Khung giờ đã có người đặt, không thể xóa")
    db.delete(slot)
    db.commit()


# ------------------------------------------------------------------ internal (service-to-service)
@app.post(
    "/internal/slots/{slot_id}/reserve",
    response_model=schemas.ReservedSlotOut,
    tags=["internal"],
    dependencies=[Depends(require_internal)],
)
def reserve_slot(slot_id: int, db: Session = Depends(get_db)):
    """Giữ chỗ slot một cách nguyên tử: UPDATE ... WHERE is_booked = false.

    Hai bệnh nhân đặt cùng lúc: chỉ một UPDATE ảnh hưởng 1 dòng, người còn lại nhận 409.
    """
    slot = db.get(models.TimeSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy khung giờ")
    doctor = db.get(models.Doctor, slot.doctor_id)
    if doctor is None or not doctor.is_active:
        raise HTTPException(status_code=409, detail="Bác sĩ hiện không nhận lịch")
    result = db.execute(
        update(models.TimeSlot)
        .where(
            models.TimeSlot.id == slot_id,
            models.TimeSlot.is_booked.is_(False),
            models.TimeSlot.start_time > datetime.now(),
        )
        .values(is_booked=True)
    )
    db.commit()
    if result.rowcount != 1:
        if slot.start_time <= datetime.now():
            raise HTTPException(status_code=409, detail="Khung giờ đã qua")
        raise HTTPException(status_code=409, detail="Khung giờ đã có người đặt")
    return schemas.ReservedSlotOut(
        slot_id=slot.id,
        doctor_id=doctor.id,
        doctor_user_id=doctor.user_id,
        doctor_name=doctor.full_name,
        specialty_name=doctor.specialty.name,
        consultation_fee=doctor.consultation_fee,
        start_time=slot.start_time,
        end_time=slot.end_time,
    )


@app.post("/internal/slots/{slot_id}/release", tags=["internal"], dependencies=[Depends(require_internal)])
def release_slot(slot_id: int, db: Session = Depends(get_db)):
    """Nhả slot (idempotent) khi lịch hẹn bị hủy/hết hạn thanh toán."""
    result = db.execute(update(models.TimeSlot).where(models.TimeSlot.id == slot_id).values(is_booked=False))
    db.commit()
    if result.rowcount != 1:
        raise HTTPException(status_code=404, detail="Không tìm thấy khung giờ")
    return {"slot_id": slot_id, "released": True}