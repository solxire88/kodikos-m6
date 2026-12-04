"""Password hashing (scrypt) and signed, expiring session tokens (HMAC-SHA256).

Standard library only. Tokens are stateless: the schema has no session table yet,
so logout clears the cookie and the token stays valid until it expires.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_DKLEN
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, expected = stored.split("$")
        if algo != "scrypt":
            return False
        want = _unb64(expected)
        got = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(want),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, want)


# Compared against when the username does not exist, so a missing user costs the same time.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _sign(secret: str, payload: str) -> str:
    return _b64(hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest())


def issue_token(
    secret: str, user_id: int, ttl_seconds: int, now: float | None = None
) -> tuple[str, int]:
    """Return (token, expiry as a Unix timestamp)."""
    exp = int(now if now is not None else time.time()) + ttl_seconds
    claims = {"uid": user_id, "exp": exp, "n": secrets.token_hex(8)}
    body = json.dumps(claims, separators=(",", ":"))
    payload = _b64(body.encode("utf-8"))
    return f"{payload}.{_sign(secret, payload)}", exp


def read_token(secret: str, token: str, now: float | None = None) -> int | None:
    """Return the user id of a valid, unexpired token, else None."""
    payload, _, signature = token.partition(".")
    if not payload or not signature:
        return None
    try:
        if not hmac.compare_digest(signature, _sign(secret, payload)):
            return None
        data = json.loads(_unb64(payload))
        user_id, exp = int(data["uid"]), int(data["exp"])
    except (ValueError, KeyError, TypeError, UnicodeError):
        return None
    if exp <= (now if now is not None else time.time()):
        return None
    return user_id
