import logging
import uuid as uuid_pkg
from datetime import datetime, timezone, timedelta
from passlib.context import CryptContext
from fastapi import HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, Column, String, text
from sqlalchemy.orm import DeclarativeBase
from src.config.settings import settings
from src.models.models import CLUser
from src.database import get_db

logger = logging.getLogger(__name__)
bearer_scheme = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class CUsersBase(DeclarativeBase):
    pass


class CUsers(CUsersBase):
    __tablename__ = "cusers"
    id = Column(String, primary_key=True)
    email = Column(String)
    password_hash = Column(String)


def _make_token(data: dict, secret: str, expires_delta: timedelta) -> str:
    payload = {**data, "exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(payload, secret, algorithm=settings.ALGORITHM)


def create_tokens(user_id: str, email: str) -> dict:
    base = {"sub": str(user_id), "email": email}
    return {
        "access_token": _make_token(base, settings.SECRET_KEY, timedelta(minutes=60)),
        "refresh_token": _make_token(base, settings.SECRET_KEY, timedelta(days=7)),
        "token_type": "bearer",
    }


async def sync_from_reg(token: str, db: AsyncSession):
    payload = None
    for secret in [settings.REG_JWT_SECRET, settings.JWT_SECRET, settings.JWT_REFRESH_SECRET]:
        if not secret:
            continue
        try:
            payload = jwt.decode(token, secret, algorithms=[settings.ALGORITHM])
            break
        except JWTError:
            continue
    if payload is None:
        raise HTTPException(status_code=401, detail="Invalid registration token")

    reg_user_id = payload.get("uuid") or payload.get("sub") or payload.get("id")
    email = payload.get("email")
    full_name = payload.get("full_name") or payload.get("name", "") or email.split("@")[0]

    if not reg_user_id or not email:
        raise HTTPException(status_code=400, detail="Token missing required fields")

    result = await db.execute(select(CLUser).where(CLUser.email == email))
    user = result.scalar_one_or_none()

    if user:
        user.full_name = full_name
        logger.info("%s | INFO | auth_controller | Updated user email=%s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), email)
    else:
        user = CLUser(id=uuid_pkg.uuid4(), email=email, full_name=full_name, registration_user_id=reg_user_id)
        db.add(user)
        logger.info("%s | INFO | auth_controller | Created user email=%s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), email)

    await db.commit()
    await db.refresh(user)
    return create_tokens(str(user.id), user.email)


async def refresh_token(token: str, db: AsyncSession):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = payload.get("sub")
        email = payload.get("email")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    try:
        user_uuid = uuid_pkg.UUID(user_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=401, detail="Invalid token subject")

    result = await db.execute(select(CLUser).where(CLUser.id == user_uuid))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return create_tokens(str(user.id), user.email)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> CLUser:
    try:
        payload = jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = payload.get("sub")
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    try:
        user_uuid = uuid_pkg.UUID(user_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=401, detail="Invalid token subject")

    result = await db.execute(select(CLUser).where(CLUser.id == user_uuid))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def login(email: str, password: str, db: AsyncSession):
    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required")

    # Authenticate against cusers table
    result = await db.execute(select(CUsers).where(CUsers.email == email))
    cuser = result.scalar_one_or_none()
    if not cuser or not cuser.password_hash:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not pwd_context.verify(password, cuser.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Get or create CL_Users entry
    cl_result = await db.execute(select(CLUser).where(CLUser.email == email))
    user = cl_result.scalar_one_or_none()
    if not user:
        user = CLUser(id=uuid_pkg.uuid4(), email=email, full_name=email.split("@")[0])
        db.add(user)
        await db.commit()
        await db.refresh(user)

    return create_tokens(str(user.id), user.email)
