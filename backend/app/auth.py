import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .errors import APIError
from .models import DemoSession

bearer = HTTPBearer(auto_error=False)


def utc_now():
    # SQLite DateTime has no timezone; store naive UTC, attach Z on responses.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_token(token: str):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def current_session(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
):
    if credentials is None:
        raise APIError(401, "session_required", "A bearer session is required.")
    token = credentials.credentials
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise APIError(401, "invalid_session", "The session is invalid or expired.")
    session = db.get(DemoSession, hash_token(token))
    if session is None or session.expires_at <= utc_now():
        raise APIError(401, "invalid_session", "The session is invalid or expired.")
    # Using a session renews it (at most one write a day). Expired ones stay expired.
    renewed = utc_now() + timedelta(days=request.app.state.settings.session_days)
    if renewed - session.expires_at >= timedelta(days=1):
        session.expires_at = renewed
        db.commit()
    return session
