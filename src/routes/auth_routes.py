from fastapi import APIRouter, Depends, Header, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.controllers.auth_controller import sync_from_reg, login
from src.database import get_db

router = APIRouter()
bearer_scheme = HTTPBearer()


class LoginBody(BaseModel):
    email: str
    password: str


@router.post("/client/sync-from-reg")
async def sync_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db)
):
    return await sync_from_reg(credentials.credentials, db)


@router.post("/client/login")
async def login_user(body: LoginBody, db: AsyncSession = Depends(get_db)):
    return await login(body.email, body.password, db)
