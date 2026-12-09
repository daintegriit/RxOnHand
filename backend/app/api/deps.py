from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlmodel import Session, select

from app.core.db import get_session
from app.core.security import decode_access_token
from app.models import AuditLog, Role, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")


def get_current_user(
    token: str = Depends(oauth2_scheme), session: Session = Depends(get_session)
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sign in again to continue.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
    except Exception:  # noqa: BLE001 - any decode failure is the same answer to the caller
        raise credentials_error from None

    user = session.exec(select(User).where(User.email == payload.get("sub"))).first()
    if user is None or not user.is_active:
        raise credentials_error
    return user


def require_pharmacist(user: User = Depends(get_current_user)) -> User:
    """Guards PHI and anything clinical. Technicians handle stock, not patients."""
    if user.role not in (Role.PHARMACIST, Role.ADMIN):
        raise HTTPException(status_code=403, detail="This needs a pharmacist account.")
    return user


def record_access(
    session: Session, user: User | None, action: str, resource: str, resource_id: str | None = None
) -> None:
    session.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            resource=resource,
            resource_id=str(resource_id) if resource_id is not None else None,
        )
    )


def resolve_store(store_id: int | None = None, user: User = Depends(get_current_user)) -> int:
    """Which counter is this request about?

    Defaults to the store the signed-in user works at. An explicit store_id is
    allowed so a manager can look across branches; a store assignment is not a
    permission boundary here, and if it needs to become one, enforce it here.
    """
    resolved = store_id or user.store_id
    if resolved is None:
        raise HTTPException(
            status_code=400,
            detail="Pass store_id, or assign this account to a store.",
        )
    return resolved
