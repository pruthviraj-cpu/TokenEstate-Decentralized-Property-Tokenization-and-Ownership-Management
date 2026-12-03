"""Single source of truth for request authentication and role checks.

Every router resolves the caller through `_load_user`, which reads the Bearer JWT,
then loads the user (role, wallet, active flag) from PostgreSQL. Client-supplied
role or wallet claims are never trusted.
"""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from ..models.models import User
from ..models.roles import Role
from .jwt_handler import decode_access_token


@dataclass(frozen=True)
class AuthenticatedUser:
    """Immutable view of the caller used by the domain services."""

    user_id: str
    wallet_address: str | None
    wallet_verified: bool
    role: str
    username: str = ""
    full_name: str = ""

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN.value

    @property
    def is_institutional(self) -> bool:
        return self.role in INSTITUTIONAL_ROLES


INSTITUTIONAL_ROLES = {Role.ADMIN.value, Role.OFFICER.value, Role.REGISTRAR.value}


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization") or ""
    if not header.startswith("Bearer "):
        return None
    token = header.split(" ", 1)[1].strip()
    return token or None


async def _load_user(token: str, db: AsyncSession) -> User:
    payload = decode_access_token(token)
    if not payload or payload.get("user_id") is None:
        raise _unauthorized("Invalid or expired authentication token.")
    result = await db.execute(select(User).where(User.id == payload["user_id"]))
    user = result.scalar_one_or_none()
    if not user:
        raise _unauthorized("Authenticated user account no longer exists.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is deactivated.")
    return user


def to_principal(user: User) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=str(user.id),
        wallet_address=user.wallet_address or None,
        wallet_verified=bool(user.wallet_verified),
        role=(user.role or "").lower(),
        username=user.username,
        full_name=user.full_name or "",
    )


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """ORM user for routes that mutate the account itself (profile, wallet binding)."""
    token = _bearer_token(request)
    if not token:
        raise _unauthorized("Authentication required. Please log in.")
    return await _load_user(token, db)


async def get_current_principal(user: User = Depends(get_current_user)) -> AuthenticatedUser:
    return to_principal(user)


async def get_optional_principal(request: Request, db: AsyncSession = Depends(get_db)) -> AuthenticatedUser | None:
    token = _bearer_token(request)
    if not token:
        return None
    return to_principal(await _load_user(token, db))


def _forbidden(role: str, allowed: set[str]) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Permission denied. Action requires one of roles: {sorted(allowed)}. Current role: '{role}'.",
    )


def require_roles(*allowed: Role | str):
    """Role check returning the ORM user. Admins are always allowed."""
    allowed_values = {r.value if isinstance(r, Role) else str(r).lower() for r in allowed} | {Role.ADMIN.value}

    async def checker(user: User = Depends(get_current_user)) -> User:
        if (user.role or "").lower() not in allowed_values:
            raise _forbidden(user.role, allowed_values)
        return user

    return checker


def require_principal_roles(*allowed: Role | str):
    """Role check returning an AuthenticatedUser. Admins are always allowed."""
    allowed_values = {r.value if isinstance(r, Role) else str(r).lower() for r in allowed} | {Role.ADMIN.value}

    async def checker(user: AuthenticatedUser = Depends(get_current_principal)) -> AuthenticatedUser:
        if user.role not in allowed_values:
            raise _forbidden(user.role, allowed_values)
        return user

    return checker
