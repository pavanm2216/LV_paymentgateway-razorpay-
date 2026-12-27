from fastapi import APIRouter, Depends, Header, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from src.controllers.auth_controller import sync_from_reg, login, refresh_token
from src.database import get_db

router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


class LoginBody(BaseModel):
    email: Optional[str] = None
    password: Optional[str] = None


@router.post("/client/login")
async def login_user(
    body: LoginBody,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db)
):
    if body.email and body.password:
        return await login(body.email, body.password, db)
    if credentials and credentials.credentials:
        return await sync_from_reg(credentials.credentials, db)
    raise HTTPException(status_code=400, detail="Provide email/password or a Bearer token")


@router.post("/client/refresh")
async def refresh(
    credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer()),
    db: AsyncSession = Depends(get_db)
):
    return await refresh_token(credentials.credentials, db)
