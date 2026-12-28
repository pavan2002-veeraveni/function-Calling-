"""Standard-library password hashing (scrypt) and HMAC-SHA256 signed access tokens."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from app.core.config import settings


class InvalidTokenError(ValueError):
    pass


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_b64, digest_b64 = stored_hash.split("$", 2)
        if algo != "scrypt":
            return False
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(digest_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_access_token(
    *,
    subject: int,
    email: str,
    role: str,
    ttl_minutes: int | None = None,
    secret_key: str | None = None,
) -> str:
    ttl = ttl_minutes if ttl_minutes is not None else settings.auth_token_ttl_minutes
    raw_key = secret_key if secret_key is not None else settings.auth_secret_key
    if not raw_key or not raw_key.strip():
        raise ValueError("AUTH_SECRET_KEY must not be empty.")
    key = raw_key.encode("utf-8")
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(subject),
        "email": email,
        "role": role,
        "iat": now,
        "exp": now + ttl * 60,
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    signature = hmac.new(key, signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(signature)}"


def decode_access_token(token: str, secret_key: str | None = None) -> dict[str, Any]:
    raw_key = secret_key if secret_key is not None else settings.auth_secret_key
    if not raw_key or not raw_key.strip():
        raise InvalidTokenError("Signing secret is not configured.")
    key = raw_key.encode("utf-8")
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise InvalidTokenError("Malformed token format.")
        header_b64, payload_b64, sig_b64 = parts
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            raise InvalidTokenError("Unsupported token algorithm.")
        signing_input = f"{header_b64}.{payload_b64}"
        expected_sig = hmac.new(key, signing_input.encode("ascii"), hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            raise InvalidTokenError("Invalid token signature.")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except InvalidTokenError:
        raise
    except Exception as exc:
        raise InvalidTokenError("Invalid token payload.") from exc

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(time.time()) >= exp:
        raise InvalidTokenError("Token has expired.")
    return payload
