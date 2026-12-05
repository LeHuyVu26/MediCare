"""HTTP client gọi sang Auth Service (REST + khóa nội bộ) để tạo / xóa tài khoản bác sĩ."""
import logging

import httpx

from .config import AUTH_SERVICE_URL, HTTP_TIMEOUT, INTERNAL_API_KEY

logger = logging.getLogger(__name__)


class AccountError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _request(method: str, path: str, **kwargs) -> httpx.Response:
    try:
        return httpx.request(
            method, f"{AUTH_SERVICE_URL}{path}", headers={"X-Internal-Key": INTERNAL_API_KEY}, timeout=HTTP_TIMEOUT, **kwargs
        )
    except httpx.TimeoutException:
        raise AccountError(504, "Auth Service phản hồi quá chậm")
    except httpx.HTTPError as exc:
        raise AccountError(503, f"Không kết nối được Auth Service: {exc}")


def create_doctor_account(email: str, password: str, full_name: str) -> int:
    """Nhờ Auth Service tạo tài khoản đăng nhập (role=doctor). Trả về id tài khoản."""
    response = _request("POST", "/internal/users", json={"email": email, "password": password, "full_name": full_name})
    if response.status_code == 201:
        return int(response.json()["id"])
    if response.status_code == 409:
        raise AccountError(409, "Email này đã được dùng cho một tài khoản khác")
    if response.status_code == 422:
        raise AccountError(422, "Email hoặc mật khẩu của bác sĩ không hợp lệ")
    logger.error("Auth Service từ chối tạo tài khoản: %s %s", response.status_code, response.text[:200])
    raise AccountError(502, "Auth Service không tạo được tài khoản bác sĩ")


def delete_account(user_id: int) -> None:
    """Bù trừ: xóa tài khoản vừa tạo khi lưu hồ sơ bác sĩ thất bại (best-effort, không ném lỗi)."""
    try:
        response = _request("DELETE", f"/internal/users/{user_id}")
        if response.status_code >= 400:
            logger.error("Không xóa được tài khoản %s sau khi tạo bác sĩ lỗi: %s", user_id, response.status_code)
    except AccountError as exc:
        logger.error("Không xóa được tài khoản %s sau khi tạo bác sĩ lỗi: %s", user_id, exc.detail)
