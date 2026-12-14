
import os
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash


# الگوریتم هش رمز عبور
password_hash = PasswordHash.recommended()

# تنظیمات JWT
SECRET_KEY = os.getenv("SOOKHTYAR_SECRET_KEY")

if not SECRET_KEY:
    raise RuntimeError(
        "SOOKHTYAR_SECRET_KEY environment variable is not set"
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60


# هش کردن رمز عبور
def hash_password(password: str) -> str:
    return password_hash.hash(password)


# بررسی رمز عبور
def verify_password(
    plain_password: str,
    hashed_password: str
) -> bool:
    return password_hash.verify(
        plain_password,
        hashed_password
    )


# ساخت توکن ورود
def create_access_token(user_id: int, role: str, token_version: int = 0) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(user_id),
        "role": role,
        "ver": int(token_version),
        "exp": expire
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )


# بررسی توکن ورود
def decode_access_token(token: str):
    return jwt.decode(
        token,
        SECRET_KEY,
        algorithms=[ALGORITHM]
    )
