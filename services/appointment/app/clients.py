"""
- HTTP client gọi sang Doctor Service và Payment Service (REST + khóa nội bộ).
- Retry ngắn khi KHÔNG kết nối được (request chưa gửi đi nên retry an toàn).
- Timeout -> 504, lỗi kết nối -> 503, lỗi nghiệp vụ của service kia được giữ nguyên status.
"""
import logging
import time

import httpx

from .config import DOCTOR_SERVICE_URL, HTTP_RETRIES, HTTP_TIMEOUT, INTERNAL_API_KEY, PAYMENT_SERVICE_URL

logger = logging.getLogger(__name__)


class DownstreamError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _call(method: str, url: str, **kwargs) -> dict:
    response = None
    for attempt in range(HTTP_RETRIES + 1):
        try:
            response = httpx.request(
                method, url, headers={"X-Internal-Key": INTERNAL_API_KEY}, timeout=HTTP_TIMEOUT, **kwargs
            )
            break
        except (httpx.ConnectError, httpx.ConnectTimeout):
            logger.warning("Không kết nối được %s (lần %s)", url, attempt + 1)
            time.sleep(0.3 * (attempt + 1))
        except httpx.TimeoutException:
            raise DownstreamError(504, "Dịch vụ phụ thuộc phản hồi quá chậm")
        except httpx.HTTPError as exc:
            raise DownstreamError(503, f"Lỗi giao tiếp với dịch vụ phụ thuộc: {exc}")
    if response is None:
        raise DownstreamError(503, "Dịch vụ phụ thuộc hiện không khả dụng")
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise DownstreamError(response.status_code, str(detail))
    return response.json()


# --- Doctor Service
def reserve_slot(slot_id: int) -> dict:
    return _call("POST", f"{DOCTOR_SERVICE_URL}/internal/slots/{slot_id}/reserve")


def release_slot(slot_id: int) -> dict:
    return _call("POST", f"{DOCTOR_SERVICE_URL}/internal/slots/{slot_id}/release")


# --- Payment Service
def create_payment(appointment_id: int, user_id: int, amount: int, description: str) -> dict:
    return _call(
        "POST",
        f"{PAYMENT_SERVICE_URL}/internal/payments",
        json={"appointment_id": appointment_id, "user_id": user_id, "amount": amount, "description": description},
    )


def void_payment(appointment_id: int) -> dict:
    """Hủy giao dịch đang chờ hoặc hoàn tiền giao dịch đã thành công."""
    try:
        return _call("POST", f"{PAYMENT_SERVICE_URL}/internal/payments/{appointment_id}/void")
    except DownstreamError as exc:
        if exc.status_code == 404:  # chưa từng tạo payment -> không có gì để hủy
            return {"status": "NOT_FOUND"}
        raise