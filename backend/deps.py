"""Shared FastAPI dependencies: DB session, current user, and admin gate."""

from __future__ import annotations

import hmac
import os
from typing import Optional

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

import config
import database
from database import User
from services.auth import decode_token, is_admin_email


def get_db():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def user_is_admin(user: User | None) -> bool:
    """Admin flag set in the database, or an ADMIN_EMAILS address verified by Google.

    Password sign-up does not prove ownership of an email, so it never grants
    admin rights by address alone.
    """
    if user is None:
        return False
    return bool(user.is_admin) or (bool(user.google_sub) and is_admin_email(user.email))


def _bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value.strip() else None


def get_optional_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    payload = decode_token(_bearer_token(authorization))
    if not payload:
        return None
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None
    return db.query(User).filter(User.id == user_id).first()


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    return user


def require_admin(
    x_admin_key: Optional[str] = Header(default=None),
    user: User | None = Depends(get_optional_user),
) -> None:
    """Allow the shared admin key (automation) or a signed-in admin account."""
    # Allow unauthenticated only when explicitly disabled for local demos
    if os.getenv("ADMIN_AUTH_DISABLED", "false").lower() == "true":
        return
    if x_admin_key and hmac.compare_digest(x_admin_key, config.ADMIN_API_KEY):
        return
    if user_is_admin(user):
        return
    if user is not None:
        raise HTTPException(status_code=403, detail="This account does not have admin access.")
    raise HTTPException(status_code=401, detail="Sign in as an admin or provide X-Admin-Key.")
