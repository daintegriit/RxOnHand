from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import Session, select

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_session
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password_or_waste_time,
)
from app.models import User
from app.schemas import RefreshIn, Token, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _issue(user: User) -> Token:
    return Token(
        access_token=create_access_token(user.email, user.role),
        refresh_token=create_refresh_token(user.email),
        expires_in=settings.access_token_minutes * 60,
    )


@router.post("/token", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), session: Session = Depends(get_session)):
    user = session.exec(select(User).where(User.email == form.username)).first()
    if not verify_password_or_waste_time(
        form.password, user.hashed_password if user else None
    ):
        raise HTTPException(status_code=401, detail="Email or password is wrong.")
    assert user is not None  # unreachable otherwise: a None hash never verifies
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account is disabled.")
    return _issue(user)


@router.post("/refresh", response_model=Token)
def refresh(payload: RefreshIn, session: Session = Depends(get_session)):
    """Trade a refresh token for a new pair.

    The user row is re-read rather than trusting claims in the token: a role
    change or a disabled account must take effect at the next refresh, not
    whenever the last refresh token happens to expire.
    """
    try:
        claims = decode_token(payload.refresh_token, "refresh")
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=f"Sign in again ({exc}).") from None

    user = session.exec(select(User).where(User.email == claims.get("sub"))).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Sign in again to continue.")
    return _issue(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(
        id=user.id, email=user.email, full_name=user.full_name,
        role=user.role, store_id=user.store_id,
    )
