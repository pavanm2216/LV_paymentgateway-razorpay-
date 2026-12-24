import logging
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from src.models.models import CLUser, UserMembership
from src.services import razorpay_service as svc

logger = logging.getLogger(__name__)


def _log(controller: str, msg: str):
    logger.info("%s | INFO | %s | %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), controller, msg)


async def get_plans(db: AsyncSession):
    plans = await svc.get_active_plans(db)
    _log("payment_controller", f"Fetched {len(plans)} active plans")
    return plans


async def get_my_membership(db: AsyncSession, user: CLUser):
    result = await db.execute(
        select(UserMembership).where(UserMembership.user_id == user.id, UserMembership.is_current == True)
    )
    membership = result.scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=404, detail="No active membership found")

    # Auto-expire if end_date has passed
    if membership.end_date and membership.end_date < datetime.utcnow():
        membership.status = "EXPIRED"
        await db.commit()
        raise HTTPException(status_code=404, detail="Membership has expired")

    _log("payment_controller", f"Fetched membership for user_id={user.id}")
    return membership


async def create_order(db: AsyncSession, user: CLUser, plan_code: str):
    order, err = await svc.create_razorpay_order(db, user.id, user.email, plan_code)
    if err:
        raise HTTPException(status_code=400, detail=err)
    _log("payment_controller", f"Created order {order['order_id']} for user_id={user.id}")
    return order


async def verify_payment(db: AsyncSession, user: CLUser, order_id: str):
    result = await svc.verify_payment_by_order(db, order_id, user.email)
    if not result:
        raise HTTPException(status_code=404, detail="Order not found")
    _log("payment_controller", f"Verified payment for order {order_id} user_id={user.id}")
    return result


async def get_payment_details(db: AsyncSession, user: CLUser, order_id: str, payment_id: str = None):
    order = await svc.get_order_by_id(db, order_id, user.email, payment_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    _log("payment_controller", f"Fetched order {order_id} for user_id={user.id}")
    return order


async def get_payment_history(db: AsyncSession, user: CLUser, page: int, limit: int):
    orders = await svc.get_user_payments(db, user.id, page, limit)
    _log("payment_controller", f"Fetched {len(orders)} payments for user_id={user.id} page={page}")
    return {"page": page, "limit": limit, "data": orders}


async def verify_webhook_signature(signature: str, body: bytes):
    return svc.check_webhook_signature(signature, body)


async def handle_webhook(db: AsyncSession, payload: dict, event_id: str = None):
    event = payload.get("event", "")
    await svc.handle_payment_webhook(db, payload, event_id)
    _log("payment_controller", f"Webhook processed event={event} event_id={event_id}")


async def get_payment_status(db: AsyncSession, order_id: str, user_email: str = None):
    result = await svc.get_payment_status(db, order_id, user_email)
    if not result:
        raise HTTPException(status_code=404, detail="Order not found")
    return result


async def get_admin_payments(db: AsyncSession, status: str = None, page: int = 1, limit: int = 20):
    return await svc.get_admin_payments(db, status, page, limit)
