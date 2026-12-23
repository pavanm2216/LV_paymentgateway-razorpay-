from fastapi import APIRouter, Depends, Query, Request, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from src.controllers import payment_controller as ctrl
from src.controllers.auth_controller import get_current_user
from src.models.models import CLUser
from src.database import get_db

router = APIRouter()


class CreateOrderBody(BaseModel):
    plan_code: str


@router.get("/api/membership/plans")
async def get_plans(db: AsyncSession = Depends(get_db)):
    return await ctrl.get_plans(db)


@router.get("/api/membership/my-membership")
async def my_membership(
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.get_my_membership(db, user)


@router.post("/client/payment/create-order")
async def create_order(
    body: CreateOrderBody,
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.create_order(db, user, body.plan_code)


@router.post("/client/payment/verify-payment/{order_id}")
async def verify_payment(
    order_id: str,
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.verify_payment(db, user, order_id)


@router.get("/client/payment/payment-details/{order_id}")
async def payment_details(
    order_id: str,
    payment_id: str = Query(None, description="Razorpay Payment ID (e.g. pay_XXXXXX or UF3bvcpoA2dgB7)"),
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.get_payment_details(db, user, order_id, payment_id)


@router.get("/api/admin/my-payments")
async def my_payments(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.get_payment_history(db, user, page, limit)


@router.post("/webhook/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str = Header(None),
    db: AsyncSession = Depends(get_db),
):
    body = await request.body()
    payload = await request.json()
    result, err = await ctrl.handle_webhook(db, payload, x_razorpay_signature, body)
    if err:
        return JSONResponse(status_code=400, content={"detail": err})
    return result
