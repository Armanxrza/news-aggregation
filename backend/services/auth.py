"""Account helpers: password hashing, session tokens, login throttle, Google sign-in.

Only the standard library is used for hashing and tokens so the dependency list
stays small. Tokens are HS256 JWTs signed with `config.AUTH_SECRET`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Any

import requests

import config

PBKDF2_ITERATIONS = 240_000
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(ValueError):
    """A sign-in problem that is safe to show to the user."""


# ── Input checks ─────────────────────────────────────────────────────────────

def normalize_email(email: str | None) -> str:
    value = (email or "").strip().casefold()
    if len(value) > 254 or not _EMAIL_RE.match(value):
        raise AuthError("Enter a valid email address.")
    return value


def validate_password(password: str | None) -> str:
    value = password or ""
    if len(value) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if len(value) > MAX_PASSWORD_LENGTH:
        raise AuthError("Password is too long.")
    return value


# ── Password hashing ─────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, iterations, salt, expected = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("ascii"), int(iterations)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), expected)


# ── Session tokens ───────────────────────────────────────────────────────────

def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _sign(signing_input: str) -> str:
    return _b64encode(
        hmac.new(config.AUTH_SECRET.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    )


def create_token(user_id: int, email: str) -> str:
    header = _b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    now = int(time.time())
    payload = _b64encode(
        json.dumps(
            {"sub": str(user_id), "email": email, "iat": now, "exp": now + config.AUTH_TOKEN_TTL_HOURS * 3600},
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}"
    return f"{signing_input}.{_sign(signing_input)}"


def decode_token(token: str | None) -> dict[str, Any] | None:
    """Return the payload for a valid, unexpired token, otherwise None."""
    if not token:
        return None
    try:
        header, payload, signature = token.split(".")
        if not hmac.compare_digest(_sign(f"{header}.{payload}"), signature):
            return None
        if json.loads(_b64decode(header)).get("alg") != "HS256":
            return None
        data = json.loads(_b64decode(payload))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or int(data.get("exp", 0)) < time.time():
        return None
    return data


def is_admin_email(email: str | None) -> bool:
    return bool(email) and email.casefold() in config.ADMIN_EMAILS


# ── Login throttle ───────────────────────────────────────────────────────────

_FAIL_WINDOW_SECONDS = 15 * 60
_MAX_FAILURES = 8
_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()


def _recent_failures(key: str, now: float) -> list[float]:
    recent = [t for t in _failures.get(key, []) if now - t < _FAIL_WINDOW_SECONDS]
    if recent:
        _failures[key] = recent
    else:
        _failures.pop(key, None)
    return recent


def check_login_allowed(key: str) -> None:
    with _failures_lock:
        if len(_recent_failures(key, time.time())) >= _MAX_FAILURES:
            raise AuthError("Too many failed attempts. Try again in a few minutes.")


def record_login_failure(key: str) -> None:
    with _failures_lock:
        now = time.time()
        recent = _recent_failures(key, now)
        recent.append(now)
        _failures[key] = recent


def clear_login_failures(key: str) -> None:
    with _failures_lock:
        _failures.pop(key, None)


# ── Google sign-in ───────────────────────────────────────────────────────────

def verify_google_credential(credential: str | None) -> dict[str, Any]:
    """Validate a Google Identity Services ID token and return its claims."""
    if not config.GOOGLE_CLIENT_ID:
        raise AuthError("Google sign-in is not configured.")
    if not credential:
        raise AuthError("Missing Google credential.")
    try:
        response = requests.get(GOOGLE_TOKENINFO_URL, params={"id_token": credential}, timeout=10)
    except requests.RequestException as exc:
        raise AuthError("Could not reach Google to verify the sign-in.") from exc
    if response.status_code != 200:
        raise AuthError("Google rejected the sign-in credential.")
    claims = response.json()
    if claims.get("aud") != config.GOOGLE_CLIENT_ID:
        raise AuthError("Google credential was issued for a different app.")
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise AuthError("Google credential has an unexpected issuer.")
    if str(claims.get("email_verified")).lower() != "true":
        raise AuthError("Your Google email address is not verified.")
    try:
        if int(claims.get("exp", 0)) < time.time():
            raise AuthError("Google credential has expired.")
    except (TypeError, ValueError) as exc:
        raise AuthError("Google credential is malformed.") from exc
    return claims
