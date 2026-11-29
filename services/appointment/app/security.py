"""Xác thực JWT (stateless, dùng chung secret với Auth Service) + khóa nội bộ giữa các service."""
import secrets
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import INTERNAL_API_KEY, JWT_ALGORITHM, JWT_SECRET

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    id: int
    role: str
    email: str
    name: str


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> CurrentUser:
    unauthorized = HTTPException(
        status_code=401,
        detail="Token không hợp lệ hoặc đã hết hạn",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return CurrentUser(
            id=int(payload["sub"]),
            role=payload["role"],
            email=payload.get("email", ""),
            name=payload.get("name", ""),
        )
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized


def require_roles(*roles: str):
    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Bạn không có quyền thực hiện thao tác này")
        return user

    return checker


def require_internal(x_internal_key: str | None = Header(default=None)) -> None:
    """Bảo vệ các endpoint /internal/* (chỉ service-to-service, không được gateway công khai)."""
    if not x_internal_key or not secrets.compare_digest(x_internal_key, INTERNAL_API_KEY):
        raise HTTPException(status_code=403, detail="Chỉ cho phép gọi nội bộ giữa các service")
