from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import uuid
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from .config import JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET

_password_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


def normalize_login_identifier(value: str) -> str:
    identifier = value.strip().lower()
    if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", identifier):
        if len(identifier) <= 320:
            return identifier
    elif re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,31}", identifier):
        return identifier

    raise ValueError(
        "Use a valid email address or a username of 3-32 letters, numbers, dots, "
        "underscores, or hyphens."
    )


def validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    if not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password):
        raise ValueError("Password must include upper- and lower-case letters.")
    if not re.search(r"\d", password) or not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError("Password must include a number and a symbol.")


def hash_password(password: str) -> str:
    validate_password(password)
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError, TypeError):
        return False


def create_access_token(user_id: int) -> tuple[str, datetime, str]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=JWT_EXPIRE_MINUTES)
    token_id = uuid.uuid4().hex
    token = jwt.encode(
        {"sub": str(user_id), "jti": token_id, "iat": now, "exp": expires},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return token, expires, token_id


def decode_access_token(token: str) -> tuple[int, str]:
    try:
        payload = jwt.decode(
            token, JWT_SECRET, algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "jti", "exp"]},
        )
        user_id = int(payload["sub"])
        token_id = str(payload["jti"])
        if not token_id or len(token_id) > 64:
            raise ValueError("Invalid session identifier.")
        return user_id, token_id
    except (jwt.InvalidTokenError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Invalid or expired access token.") from exc
