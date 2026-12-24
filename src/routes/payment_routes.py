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


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str = Header(None),
    db: AsyncSession = Depends(get_db),
):
    body = await request.body()
    if not body:
        return JSONResponse(status_code=400, content={"detail": "Empty request body"})
    try:
        import json
        payload = json.loads(body)
    except Exception:
        return JSONResponse(status_code=400, content={"detail": "Invalid JSON body"})
    sig_err = await ctrl.verify_webhook_signature(x_razorpay_signature, body)
    if sig_err:
        return JSONResponse(status_code=400, content={"detail": sig_err})
    event_id = payload.get("id")  # Razorpay event ID for idempotency
    await ctrl.handle_webhook(db, payload, event_id)
    return JSONResponse(status_code=200, content={"status": "ok"})


@router.get("/payments/status/{order_id}")
async def payment_status(
    order_id: str,
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.get_payment_status(db, order_id, user.email)


@router.get("/api/admin/payments")
async def admin_payments(
    status: str = Query(None, description="Filter: SUCCESS, FAILED, PENDING, REFUNDED, AUTHORIZED"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: CLUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ctrl.get_admin_payments(db, status, page, limit)
