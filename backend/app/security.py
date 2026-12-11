"""Simple, dependency-free authentication suitable for the MVP.

* Passwords: PBKDF2-HMAC-SHA256 with a random salt.
* Tokens: HMAC-signed ``payload.signature`` (payload = base64 JSON with user id and expiry).
* CI: a static ``CI_API_TOKEN`` maps to a built-in ``ci`` user with the developer role.

Roles: admin (everything), developer (apps, datasets, runs, gating),
reviewer (review decisions, edit policies). Replace with your SSO later; the
proposal keeps enterprise SSO out of scope.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User

ROLES = ("admin", "developer", "reviewer")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"pbkdf2${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return hmac.compare_digest(check, digest)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_token(user_id: int) -> str:
    payload = _b64(json.dumps({"uid": user_id, "exp": int(time.time()) + settings.token_ttl_hours * 3600}).encode())
    sig = _b64(hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token: str) -> Optional[int]:
    try:
        payload, sig = token.split(".")
    except ValueError:
        return None
    expected = _b64(hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    data = json.loads(_unb64(payload))
    if data.get("exp", 0) < time.time():
        return None
    return int(data["uid"])


def ensure_user(db: Session, username: str, password: str, role: str) -> User:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        user = User(username=username, password_hash=hash_password(password), role=role)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:  # created concurrently by another process
            db.rollback()
            user = db.scalar(select(User).where(User.username == username))
    return user


def current_user(request: Request, db: Session = Depends(get_db),
                 access_token: Optional[str] = Query(default=None, include_in_schema=False)) -> User:
    """Bearer token from the Authorization header, or ``?access_token=`` for download links."""
    auth = request.headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else (access_token or "")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    if settings.ci_api_token and hmac.compare_digest(token, settings.ci_api_token):
        return ensure_user(db, "ci", secrets.token_hex(16), "developer")
    uid = read_token(token)
    user = db.get(User, uid) if uid else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return user


def require_roles(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role != "admin" and user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(roles) or 'admin'}")
        return user
    return dep
