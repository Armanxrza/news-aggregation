"""Sign-in endpoints: email/password accounts and Google sign-in."""

from __future__ import annotations

import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
from database import User
from deps import get_current_user, get_db, user_is_admin
from services.auth import (
    AuthError,
    check_login_allowed,
    clear_login_failures,
    create_token,
    hash_password,
    is_admin_email,
    normalize_email,
    record_login_failure,
    validate_password,
    verify_google_credential,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Used to spend comparable time when an email is unknown, so timing does not
# reveal which addresses have accounts.
_DUMMY_HASH = hash_password("not-a-real-password")


class RegisterBody(BaseModel):
    email: str
    password: str
    name: Optional[str] = Field(default=None, max_length=120)


class LoginBody(BaseModel):
    email: str
    password: str


class GoogleBody(BaseModel):
    credential: str


def user_to_dto(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name or user.email.split("@")[0],
        "avatar_url": user.avatar_url,
        "is_admin": user_is_admin(user),
        "has_password": bool(user.password_hash),
        "has_google": bool(user.google_sub),
    }


def _session_payload(user: User) -> dict[str, Any]:
    return {"token": create_token(user.id, user.email), "user": user_to_dto(user)}


def _client_key(request: Request, email: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{host}|{email}"


def _auth_failure(exc: AuthError, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail=str(exc))


@router.get("/config")
def auth_config():
    return {
        "google_client_id": config.GOOGLE_CLIENT_ID or None,
        "registration_open": config.ALLOW_REGISTRATION,
    }


@router.post("/register")
def register(body: RegisterBody, db: Session = Depends(get_db)):
    if not config.ALLOW_REGISTRATION:
        raise HTTPException(status_code=403, detail="New account registration is closed.")
    try:
        email = normalize_email(body.email)
        password = validate_password(body.password)
    except AuthError as exc:
        raise _auth_failure(exc) from exc
    if is_admin_email(email):
        # Password sign-up cannot prove who owns the address, so an attacker
        # could otherwise claim an admin email first.
        raise HTTPException(
            status_code=403,
            detail="This email is reserved for an administrator. Use Sign in with Google.",
        )
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists. Sign in instead.")
    user = User(
        email=email,
        name=(body.name or "").strip() or None,
        password_hash=hash_password(password),
        last_login_at=datetime.datetime.utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _session_payload(user)


@router.post("/login")
def login(body: LoginBody, request: Request, db: Session = Depends(get_db)):
    try:
        email = normalize_email(body.email)
    except AuthError as exc:
        raise _auth_failure(exc) from exc
    key = _client_key(request, email)
    try:
        check_login_allowed(key)
    except AuthError as exc:
        raise _auth_failure(exc, 429) from exc

    user = db.query(User).filter(User.email == email).first()
    stored = user.password_hash if user else _DUMMY_HASH
    if not verify_password(body.password or "", stored) or user is None:
        record_login_failure(key)
        if user is not None and not user.password_hash and user.google_sub:
            raise HTTPException(status_code=401, detail="This account uses Google sign-in.")
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    clear_login_failures(key)
    user.last_login_at = datetime.datetime.utcnow()
    db.commit()
    return _session_payload(user)


@router.post("/google")
def google_sign_in(body: GoogleBody, db: Session = Depends(get_db)):
    try:
        claims = verify_google_credential(body.credential)
        email = normalize_email(claims.get("email"))
    except AuthError as exc:
        raise _auth_failure(exc, 401) from exc

    sub = str(claims.get("sub") or "")
    if not sub:
        raise HTTPException(status_code=401, detail="Google credential is missing an account id.")

    user = db.query(User).filter(User.google_sub == sub).first()
    if user is None:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            user = User(email=email)
            db.add(user)
        user.google_sub = sub
        if is_admin_email(email):
            # Drop any password set before ownership was proven by Google.
            user.password_hash = None
    if not user.name:
        user.name = (claims.get("name") or "").strip() or None
    if claims.get("picture"):
        user.avatar_url = str(claims["picture"])[:2048]
    user.last_login_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(user)
    return _session_payload(user)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user_to_dto(user)}
