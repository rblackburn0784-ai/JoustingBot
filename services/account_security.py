"""Credential primitives for future invitation-only accounts.

No registration endpoints or account persistence exist in v2.9.8. Consumers must
enforce transactional single-use claims, expiry, revocation and throttling.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

_PLAYER_ID = re.compile(r"[a-zA-Z0-9_]{3,24}", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
_HEX_SALT = re.compile(r"[0-9a-f]{32}", re.ASCII)
_HEX_HASH = re.compile(r"[0-9a-f]{64}", re.ASCII)
_ITERATIONS = 600_000


def canonical_player_id(value: str) -> str:
    if not isinstance(value, str) or not _PLAYER_ID.fullmatch(value):
        raise ValueError("Player ID must have 3-24 ASCII letters, digits or underscores")
    return value.lower()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str, purpose: str) -> str:
    if purpose not in {"invite", "reset", "link", "session", "admin-login"}:
        raise ValueError("Invalid token purpose")
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise ValueError("Invalid token")
    return hashlib.sha256((purpose + ":" + token).encode("ascii")).hexdigest()


def _password_bytes(password: str) -> bytes:
    if not isinstance(password, str) or not 15 <= len(password) <= 128:
        raise ValueError("Password must have 15-128 characters")
    try:
        return password.encode("utf-8")
    except UnicodeError:
        raise ValueError("Invalid password") from None


def hash_password(password: str) -> str:
    raw = _password_bytes(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", raw, salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        raw = _password_bytes(password)
        algorithm, iterations, salt, expected = stored.split("$")
        if (algorithm != "pbkdf2_sha256" or iterations != str(_ITERATIONS)
                or not _HEX_SALT.fullmatch(salt) or not _HEX_HASH.fullmatch(expected)):
            return False
        actual = hashlib.pbkdf2_hmac("sha256", raw, bytes.fromhex(salt), _ITERATIONS)
        return hmac.compare_digest(actual, bytes.fromhex(expected))
    except (AttributeError, ValueError, TypeError):
        return False
