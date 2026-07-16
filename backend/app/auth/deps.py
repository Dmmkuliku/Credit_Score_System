"""FastAPI dependencies for authenticated SME / lender access."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.security import is_idle_expired, utcnow
from app.db.database import SessionToken, User, get_db


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    session = db.query(SessionToken).filter(SessionToken.token == token).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )
    if is_idle_expired(session.last_activity):
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity",
        )

    user = db.query(User).filter(User.id == session.user_id).first()
    if not user:
        db.delete(session)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    session.last_activity = utcnow()
    db.commit()
    return user


def require_sme(user: User = Depends(get_current_user)) -> User:
    if user.role != "sme":
        raise HTTPException(status_code=403, detail="SME access required")
    if not user.sme_id:
        raise HTTPException(status_code=400, detail="SME profile not linked")
    return user


def require_lender(user: User = Depends(get_current_user)) -> User:
    if user.role != "lender":
        raise HTTPException(status_code=403, detail="Lender access required")
    return user
