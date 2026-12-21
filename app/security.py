
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from pwdlib import PasswordHash


# الگوریتم هش رمز عبور
password_hash = PasswordHash.recommended()

# تنظیمات JWT
SECRET_FILE = Path(__file__).resolve().parent.parent / ".secret_key"
PLACEHOLDERS = {"replace_with_a_long_random_secret", "changeme", "change-me", "secret"}


def _is_strong(key: str) -> bool:
    return len(key.encode("utf-8")) >= 32 and key.strip().lower() not in PLACEHOLDERS


def load_secret_key() -> str:
    """کلید محیطی قوی، وگرنه کلید تصادفی که یک بار ساخته و در فایل نگه داشته می‌شود."""
    key = os.getenv("SOOKHTYAR_SECRET_KEY", "")
    if _is_strong(key):
        return key
    if key:
        logging.getLogger(__name__).warning(
            "SOOKHTYAR_SECRET_KEY is weak; using the key in %s instead", SECRET_FILE
        )
    try:
        with open(SECRET_FILE, "x", encoding="utf-8") as handle:
            handle.write(secrets.token_urlsafe(48))
        os.chmod(SECRET_FILE, 0o600)
    except FileExistsError:
        pass
    key = SECRET_FILE.read_text(encoding="utf-8").strip()
    if not _is_strong(key):
        raise RuntimeError(f"Secret key file is invalid; delete it and restart: {SECRET_FILE}")
    return key


SECRET_KEY = load_secret_key()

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
