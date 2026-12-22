import logging
import uvicorn
from datetime import datetime
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from sqlalchemy import select
from src.config.settings import settings
from src.database import engine, AsyncSessionLocal
from src.models.models import Base, MembershipPlan
from src.routes.auth_routes import router as auth_router
from src.routes.payment_routes import router as payment_router

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Lendrix Payment API",
    swagger_ui_parameters={"persistAuthorization": True},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


SEED_PLANS = [
    {"plan_code": "PAC", "plan_name": "Privy Alpha Circle", "description": "Privy Alpha Circle membership", "amount": 50000, "duration_days": 365},
    {"plan_code": "AWL", "plan_name": "Angel Wealth League", "description": "Angel Wealth League membership", "amount": 100000, "duration_days": 365},
    {"plan_code": "PWL", "plan_name": "Private Wealth League", "description": "Private Wealth League membership", "amount": 500000, "duration_days": 365},
]


@app.on_event("startup")
async def startup():
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with AsyncSessionLocal() as db:
            for plan_data in SEED_PLANS:
                result = await db.execute(
                    select(MembershipPlan).where(MembershipPlan.plan_code == plan_data["plan_code"])
                )
                if not result.scalar_one_or_none():
                    db.add(MembershipPlan(**plan_data))
            await db.commit()

        logger.info("%s | INFO | main | Application started", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as e:
        logger.error("%s | ERROR | main | Startup DB error: %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(e))


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("%s | ERROR | main | Unhandled: %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(exc))
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(auth_router)
app.include_router(payment_router)


if __name__ == "__main__":
    uvicorn.run("src.main:app", host="0.0.0.0", port=settings.PORT, reload=settings.NODE_ENV != "production")
