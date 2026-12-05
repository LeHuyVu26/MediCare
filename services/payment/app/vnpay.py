"""Tích hợp VNPay (sandbox): tạo URL thanh toán và kiểm tra chữ ký HMAC-SHA512."""
import hashlib
import hmac
from datetime import datetime
from urllib.parse import quote_plus

from .config import PUBLIC_BASE_URL, VNPAY_HASH_SECRET, VNPAY_TMN_CODE, VNPAY_URL


def _encode(params: dict) -> str:
    return "&".join(f"{k}={quote_plus(str(v))}" for k, v in sorted(params.items()))


def sign(params: dict, secret: str | None = None) -> str:
    secret = VNPAY_HASH_SECRET if secret is None else secret
    return hmac.new(secret.encode(), _encode(params).encode(), hashlib.sha512).hexdigest()


def build_payment_url(txn_ref: str, amount: int, order_info: str, ip: str = "127.0.0.1") -> str:
    params = {
        "vnp_Version": "2.1.0",
        "vnp_Command": "pay",
        "vnp_TmnCode": VNPAY_TMN_CODE,
        "vnp_Amount": amount * 100,  # VNPay yêu cầu nhân 100
        "vnp_CreateDate": datetime.now().strftime("%Y%m%d%H%M%S"),
        "vnp_CurrCode": "VND",
        "vnp_IpAddr": ip,
        "vnp_Locale": "vn",
        "vnp_OrderInfo": order_info,
        "vnp_OrderType": "other",
        "vnp_ReturnUrl": f"{PUBLIC_BASE_URL}/api/payments/vnpay/return",
        "vnp_TxnRef": txn_ref,
    }
    return f"{VNPAY_URL}?{_encode(params)}&vnp_SecureHash={sign(params)}"


def verify(query: dict, secret: str | None = None) -> bool:
    received = query.get("vnp_SecureHash", "")
    data = {
        k: v
        for k, v in query.items()
        if k.startswith("vnp_") and k not in ("vnp_SecureHash", "vnp_SecureHashType")
    }
    if not received or not data:
        return False
    return hmac.compare_digest(sign(data, secret).lower(), received.lower())
