from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _naive(v: datetime) -> datetime:
    """Hệ thống dùng giờ địa phương (Asia/Ho_Chi_Minh), bỏ tzinfo nếu client gửi kèm."""
    return v.replace(tzinfo=None) if v.tzinfo else v


class SpecialtyIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)


class SpecialtyOut(SpecialtyIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class DoctorIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    specialty_id: int
    bio: str | None = None
    years_experience: int = Field(default=0, ge=0, le=70)
    consultation_fee: int = Field(default=0, ge=0)
    user_id: int | None = None


class DoctorUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    specialty_id: int | None = None
    bio: str | None = None
    years_experience: int | None = Field(default=None, ge=0, le=70)
    consultation_fee: int | None = Field(default=None, ge=0)
    user_id: int | None = None
    is_active: bool | None = None


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    full_name: str
    bio: str | None
    years_experience: int
    consultation_fee: int
    is_active: bool
    specialty: SpecialtyOut


class SlotIn(BaseModel):
    start_time: datetime
    end_time: datetime

    @field_validator("start_time", "end_time")
    @classmethod
    def _strip_tz(cls, v: datetime) -> datetime:
        return _naive(v)


class SlotGenerateIn(BaseModel):
    """Sinh nhanh nhiều khung giờ trong 1 ngày (vd: 08:00-11:30, mỗi slot 30 phút)."""

    day: date
    start: time = time(8, 0)
    end: time = time(11, 30)
    duration_minutes: int = Field(default=30, ge=10, le=240)


class SlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    start_time: datetime
    end_time: datetime
    is_booked: bool


class ReservedSlotOut(BaseModel):
    """Thông tin trả về cho Appointment Service sau khi giữ chỗ thành công."""

    slot_id: int
    doctor_id: int
    doctor_user_id: int | None
    doctor_name: str
    specialty_name: str
    consultation_fee: int
    start_time: datetime
    end_time: datetime
