import razorpay
import hmac
import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from src.config.settings import settings
from src.models.models import MembershipPlan, PaymentOrder, PaymentTransaction, UserMembership, WebhookEvent

client = None


def get_client():
    global client
    if client is None:
        client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
    return client


def generate_order_id() -> str:
    return "LV_" + secrets.token_hex(8).upper()


def verify_razorpay_signature(razorpay_order_id: str, razorpay_payment_id: str, signature: str) -> bool:
    message = f"{razorpay_order_id}|{razorpay_payment_id}"
    expected = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode(),
        message.encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


async def _activate_membership(db: AsyncSession, user_id, plan_code: str, order_id: str, now: datetime):
    plan = await get_plan_by_code(db, plan_code)
    if not plan:
        return
    end_date = now + timedelta(days=plan.duration_days) if plan.duration_days else None
    mem_result = await db.execute(
        select(UserMembership).where(UserMembership.user_id == user_id, UserMembership.is_current == True)
    )
    membership = mem_result.scalar_one_or_none()
    if membership:
        membership.plan_id = plan.id
        membership.order_id = order_id
        membership.status = "ACTIVE"
        membership.start_date = now
        membership.end_date = end_date
        membership.activated_at = now
    else:
        db.add(UserMembership(
            user_id=user_id, plan_id=plan.id, order_id=order_id,
            status="ACTIVE", start_date=now, end_date=end_date,
            activated_at=now, is_current=True,
        ))
    from src.models.models import CLUser
    await db.execute(
        update(CLUser).where(CLUser.id == user_id).values(
            active_plan_code=plan.plan_code,
            subscription_status="ACTIVE",
            subscription_start_date=now,
            subscription_end_date=end_date,
        )
    )


async def get_active_plans(db: AsyncSession):
    result = await db.execute(select(MembershipPlan).where(MembershipPlan.is_active == True))
    return result.scalars().all()


async def get_plan_by_code(db: AsyncSession, plan_code: str):
    result = await db.execute(select(MembershipPlan).where(MembershipPlan.plan_code == plan_code))
    return result.scalar_one_or_none()


async def create_razorpay_order(db: AsyncSession, user_id, user_email: str, plan_code: str):
    plan = await get_plan_by_code(db, plan_code)
    if not plan:
        return None, "Plan not found"

    order_id = generate_order_id()
    rz_order = get_client().order.create({
        "amount": plan.amount * 100,  # convert rupees to paise
        "currency": "INR",
        "receipt": order_id,
    })

    # Generate payment link from the order
    payment_link = get_client().payment_link.create({
        "amount": plan.amount * 100,  # convert rupees to paise
        "currency": "INR",
        "description": f"{plan.plan_name} Membership",
        "customer": {"email": user_email},
        "notify": {"email": True},
        "reminder_enable": True,
        "notes": {"order_id": order_id, "plan_code": plan_code},
    })

    # Create PaymentOrder row
    payment_order = PaymentOrder(
        user_email=user_email,
        order_id=order_id,
        plan=plan_code,
        amount=plan.amount,
        cf_order_id=rz_order["id"],
        razorpay_order_id=rz_order["id"],
        payment_session_id=rz_order["id"],
        razorpay_payment_link_id=payment_link["id"],
        order_status="PENDING",
        payment_status="PENDING",
        is_paid=False,
    )
    db.add(payment_order)

    # Create PaymentTransaction row
    transaction = PaymentTransaction(
        user_id=user_id,
        plan_id=plan.id,
        order_id=order_id,
        cashfree_order_id=rz_order["id"],
        payment_session_id=rz_order["id"],
        amount=plan.amount,
        currency="INR",
        payment_status="PENDING",
    )
    db.add(transaction)
    await db.commit()
    await db.refresh(payment_order)

    return {
        "order_id": order_id,
        "razorpay_order_id": rz_order["id"],
        "key_id": settings.RAZORPAY_KEY_ID,
        "amount": plan.amount,
        "amount_in_paise": plan.amount * 100,
        "currency": "INR",
        "payment_session_id": rz_order["id"],
        "payment_link": payment_link["short_url"],
        "payment_link_id": payment_link["id"],
    }, None


async def verify_and_complete_payment(db: AsyncSession, order_id: str, user_id, user_email: str, razorpay_payment_id: str, razorpay_order_id: str, razorpay_signature: str):
    # Fetch PaymentOrder
    order_result = await db.execute(select(PaymentOrder).where(PaymentOrder.order_id == order_id))
    payment_order = order_result.scalar_one_or_none()
    if not payment_order:
        return None, "Order not found"
    if payment_order.is_paid:
        return None, "Order already paid"

    if not verify_razorpay_signature(razorpay_order_id, razorpay_payment_id, razorpay_signature):
        return None, "Invalid payment signature"

    now = datetime.utcnow()

    # Update PaymentOrder
    payment_order.is_paid = True
    payment_order.order_status = "PAID"
    payment_order.cf_payment_id = razorpay_payment_id
    payment_order.paid_at = now

    # Update PaymentTransaction
    txn_result = await db.execute(select(PaymentTransaction).where(PaymentTransaction.order_id == order_id))
    transaction = txn_result.scalar_one_or_none()
    if transaction:
        transaction.payment_status = "SUCCESS"
        transaction.cashfree_payment_id = razorpay_payment_id
        transaction.payment_time = now

    # Get plan
    plan = await get_plan_by_code(db, payment_order.plan)
    end_date = now + timedelta(days=plan.duration_days) if plan.duration_days else None

    # Update or create UserMembership
    mem_result = await db.execute(
        select(UserMembership).where(UserMembership.user_id == user_id, UserMembership.is_current == True)
    )
    membership = mem_result.scalar_one_or_none()

    if membership:
        membership.plan_id = plan.id
        membership.order_id = order_id
        membership.status = "ACTIVE"
        membership.start_date = now
        membership.end_date = end_date
        membership.activated_at = now
    else:
        membership = UserMembership(
            user_id=user_id,
            plan_id=plan.id,
            order_id=order_id,
            status="ACTIVE",
            start_date=now,
            end_date=end_date,
            activated_at=now,
            is_current=True,
        )
        db.add(membership)

    # Update CL_Users subscription fields
    from src.models.models import CLUser
    await db.execute(
        update(CLUser).where(CLUser.id == user_id).values(
            active_plan_code=plan.plan_code,
            subscription_status="ACTIVE",
            subscription_start_date=now,
            subscription_end_date=end_date,
        )
    )

    await db.commit()
    await db.refresh(membership)
    return membership, None


async def create_payment_link(db: AsyncSession, user_id, user_email: str, plan_code: str):
    plan = await get_plan_by_code(db, plan_code)
    if not plan:
        return None, "Plan not found"

    order_id = generate_order_id()

    payment_link = get_client().payment_link.create({
        "amount": plan.amount,
        "currency": "INR",
        "description": f"{plan.plan_name} Membership",
        "customer": {"email": user_email},
        "notify": {"email": True},
        "reminder_enable": True,
        "notes": {"order_id": order_id, "plan_code": plan_code},
        "callback_url": f"{settings.REG_BACKEND_URL}/payment/callback",
        "callback_method": "get",
    })

    payment_order = PaymentOrder(
        user_email=user_email,
        order_id=order_id,
        plan=plan_code,
        amount=plan.amount,
        cf_order_id=payment_link["id"],
        payment_session_id=payment_link["id"],
        order_status="PENDING",
        is_paid=False,
    )
    db.add(payment_order)

    transaction = PaymentTransaction(
        user_id=user_id,
        plan_id=plan.id,
        order_id=order_id,
        cashfree_order_id=payment_link["id"],
        payment_session_id=payment_link["id"],
        amount=plan.amount,
        currency="INR",
        payment_status="PENDING",
    )
    db.add(transaction)
    await db.commit()

    return {
        "order_id": order_id,
        "payment_link_id": payment_link["id"],
        "payment_link": payment_link["short_url"],
        "amount": plan.amount,
        "plan": plan.plan_name,
    }, None


async def verify_payment_by_order(db: AsyncSession, order_id: str, user_email: str):
    result = await db.execute(
        select(PaymentOrder).where(PaymentOrder.order_id == order_id, PaymentOrder.user_email == user_email)
    )
    order = result.scalar_one_or_none()
    if not order:
        return None

    o_order_id = order.order_id
    o_is_paid = order.is_paid
    o_order_status = order.order_status
    o_payment_status = order.payment_status
    o_razorpay_payment_id = order.razorpay_payment_id or order.cf_payment_id
    o_plink_id = order.razorpay_payment_link_id

    txn_result = await db.execute(select(PaymentTransaction).where(PaymentTransaction.order_id == order_id))
    transaction = txn_result.scalar_one_or_none()
    t_user_id = transaction.user_id if transaction else None
    t_payment_status = transaction.payment_status if transaction else "PENDING"

    # Resolve payment_status: DB transaction status takes precedence
    def resolve_status(db_status: str) -> str:
        mapping = {
            "SUCCESS": "SUCCESS",
            "FAILED": "FAILED",
            "CANCELLED": "CANCELLED",
            "USER_DROPPED": "USER_DROPPED",
        }
        return mapping.get(db_status, "PENDING")

    # Already paid in DB
    if o_is_paid:
        return {
            "verified": True,
            "order_id": o_order_id,
            "order_status": "PAID",
            "payment_status": "SUCCESS",
            "razorpay_payment_id": o_razorpay_payment_id,
        }

    # Check live status from Razorpay payment link
    if not o_plink_id:
        return {
            "verified": False,
            "order_id": o_order_id,
            "order_status": o_order_status,
            "payment_status": resolve_status(t_payment_status),
            "razorpay_payment_id": o_razorpay_payment_id,
        }

    try:
        link = get_client().payment_link.fetch(o_plink_id)
        live_status = link.get("status")  # created, partially_paid, paid, cancelled, expired
        raw_payments = link.get("payments") or []
        # payments can be a dict with "items" key or a flat list
        link_payments = raw_payments.get("items", []) if isinstance(raw_payments, dict) else raw_payments
        rz_payment_id = link_payments[0].get("id") if link_payments else None
        rz_payment_status = link_payments[0].get("status") if link_payments else None  # captured, failed, created

        # Map Razorpay live statuses to our statuses
        if live_status == "paid" and rz_payment_id:
            if t_user_id:
                now = datetime.utcnow()
                await db.execute(update(PaymentOrder).where(PaymentOrder.order_id == o_order_id).values(
                    is_paid=True, order_status="PAID", payment_status="SUCCESS",
                    razorpay_payment_id=rz_payment_id, paid_at=now
                ))
                await db.execute(update(PaymentTransaction).where(PaymentTransaction.order_id == o_order_id).values(
                    payment_status="SUCCESS", cashfree_payment_id=rz_payment_id, payment_time=now
                ))
                await _activate_membership(db, t_user_id, order.plan, o_order_id, now)
                await db.commit()
            return {
                "verified": True,
                "order_id": o_order_id,
                "order_status": "PAID",
                "payment_status": "SUCCESS",
                "razorpay_payment_id": rz_payment_id,
            }

        if live_status == "cancelled":
            payment_status = "CANCELLED"
        elif rz_payment_status == "failed":
            payment_status = "FAILED"
        elif live_status in ("created", "partially_paid") and not link_payments:
            payment_status = "USER_DROPPED"
        else:
            payment_status = resolve_status(t_payment_status)

        return {
            "verified": False,
            "order_id": o_order_id,
            "order_status": o_order_status,
            "payment_status": payment_status,
            "razorpay_payment_id": rz_payment_id,
        }

    except Exception as e:
        return {
            "verified": False,
            "order_id": o_order_id,
            "order_status": o_order_status,
            "payment_status": resolve_status(t_payment_status),
            "razorpay_payment_id": o_razorpay_payment_id,
        }


async def get_order_by_id(db: AsyncSession, order_id: str, user_email: str, payment_id: str = None):
    result = await db.execute(
        select(PaymentOrder).where(PaymentOrder.order_id == order_id, PaymentOrder.user_email == user_email)
    )
    order = result.scalar_one_or_none()
    if not order:
        return None

    txn_result = await db.execute(
        select(PaymentTransaction).where(PaymentTransaction.order_id == order_id)
    )
    transaction = txn_result.scalar_one_or_none()

    # Extract all values immediately before any async ops expire the ORM objects
    o_order_id = order.order_id
    o_plan = order.plan
    o_amount = order.amount
    o_order_status = order.order_status
    o_is_paid = order.is_paid
    o_cf_payment_id = order.cf_payment_id
    o_created_at = order.created_at
    o_paid_at = order.paid_at
    o_plink_id = order.razorpay_payment_link_id

    t_user_id = transaction.user_id if transaction else None
    t_payment_status = transaction.payment_status if transaction else None
    t_payment_method = transaction.payment_method if transaction else None
    t_payment_time = transaction.payment_time if transaction else None
    t_cashfree_payment_id = transaction.cashfree_payment_id if transaction else None

    # Fetch live status via payment link (plink_XXX)
    live_status = None
    live_details = {}
    if o_plink_id:
        try:
            link = get_client().payment_link.fetch(o_plink_id)
            live_status = link.get("status")  # created, partially_paid, paid, cancelled, expired
            live_details = {
                "payment_link_id": o_plink_id,
                "amount": link.get("amount"),
                "amount_paid": link.get("amount_paid"),
                "short_url": link.get("short_url"),
            }

            raw_payments = link.get("payments") or []
            link_payments = raw_payments.get("items", []) if isinstance(raw_payments, dict) else raw_payments
            rz_payment_id = None
            if link_payments:
                rz_payment_id = link_payments[0].get("id")  # pay_XXX
                live_details["razorpay_payment_id"] = rz_payment_id
                live_details["payment_status"] = link_payments[0].get("status")

                if rz_payment_id:
                    pay = get_client().payment.fetch(rz_payment_id)
                    live_details["method"] = pay.get("method")
                    live_details["vpa"] = pay.get("vpa")
                    live_details["upi_transaction_id"] = pay.get("acquirer_data", {}).get("rrn")

            # Auto-sync DB if payment link is paid but DB is still PENDING
            if live_status == "paid" and not o_is_paid and rz_payment_id and t_user_id:
                try:
                    now = datetime.utcnow()

                    await db.execute(
                        update(PaymentOrder)
                        .where(PaymentOrder.order_id == o_order_id)
                        .values(is_paid=True, order_status="PAID", cf_payment_id=rz_payment_id, paid_at=now)
                    )
                    await db.execute(
                        update(PaymentTransaction)
                        .where(PaymentTransaction.order_id == o_order_id)
                        .values(payment_status="SUCCESS", cashfree_payment_id=rz_payment_id, payment_time=now)
                    )

                    plan = await get_plan_by_code(db, o_plan)
                    end_date = now + timedelta(days=plan.duration_days) if plan.duration_days else None

                    mem_result = await db.execute(
                        select(UserMembership).where(UserMembership.user_id == t_user_id, UserMembership.is_current == True)
                    )
                    membership = mem_result.scalar_one_or_none()
                    if membership:
                        await db.execute(
                            update(UserMembership)
                            .where(UserMembership.id == membership.id)
                            .values(plan_id=plan.id, order_id=o_order_id, status="ACTIVE", start_date=now, activated_at=now)
                        )
                    else:
                        db.add(UserMembership(
                            user_id=t_user_id, plan_id=plan.id, order_id=o_order_id,
                            status="ACTIVE", start_date=now, end_date=end_date,
                            activated_at=now, is_current=True,
                        ))

                    from src.models.models import CLUser
                    await db.execute(
                        update(CLUser).where(CLUser.id == t_user_id).values(
                            active_plan_code=plan.plan_code,
                            subscription_status="ACTIVE",
                            subscription_start_date=now,
                            subscription_end_date=end_date,
                        )
                    )
                    await db.commit()
                    # Update local vars to reflect synced state
                    o_order_status = "PAID"
                    o_is_paid = True
                    o_cf_payment_id = rz_payment_id
                    o_paid_at = now
                    t_payment_status = "SUCCESS"
                    t_payment_time = now
                except Exception as sync_err:
                    await db.rollback()
                    live_details["sync_error"] = str(sync_err)

        except Exception as e:
            live_status = f"fetch_failed: {str(e)}"

    return {
        "order_id": o_order_id,
        "plan": o_plan,
        "amount": o_amount,
        "order_status": o_order_status,
        "is_paid": o_is_paid,
        "payment_id": o_cf_payment_id,
        "razorpay_payment_id": payment_id or t_cashfree_payment_id,
        "razorpay_live_status": live_status,
        "razorpay_live_details": live_details,
        "created_at": o_created_at,
        "paid_at": o_paid_at,
        "payment_status": t_payment_status,
        "payment_method": t_payment_method,
        "payment_time": t_payment_time,
    }


def check_webhook_signature(signature: str, body: bytes):
    """Returns error string if invalid, None if valid."""
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret or secret == "your_webhook_secret":
        return None  # webhook secret not configured, skip verification
    if not signature:
        return "Missing X-Razorpay-Signature"
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return "Invalid webhook signature"
    return None


async def get_payment_status(db: AsyncSession, order_id: str, user_email: str = None):
    query = select(PaymentOrder).where(PaymentOrder.order_id == order_id)
    if user_email:
        query = query.where(PaymentOrder.user_email == user_email)
    result = await db.execute(query)
    order = result.scalar_one_or_none()
    if not order:
        return None

    txn_result = await db.execute(select(PaymentTransaction).where(PaymentTransaction.order_id == order_id))
    txn = txn_result.scalar_one_or_none()

    mem_status = None
    if txn:
        mem_result = await db.execute(
            select(UserMembership).where(UserMembership.user_id == txn.user_id, UserMembership.is_current == True)
        )
        mem = mem_result.scalar_one_or_none()
        mem_status = mem.status if mem else None

    return {
        "order_id": order.order_id,
        "payment_id": order.razorpay_payment_id or order.cf_payment_id,
        "user_id": str(txn.user_id) if txn else None,
        "amount": order.amount,
        "currency": "INR",
        "payment_status": order.payment_status,
        "membership_status": mem_status,
        "payment_method": txn.payment_method if txn else None,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "failure_reason": order.failure_reason,
        "refund_status": order.refund_status,
    }


async def get_admin_payments(db: AsyncSession, status: str = None, page: int = 1, limit: int = 20):
    from src.models.models import CLUser
    offset = (page - 1) * limit
    query = select(PaymentOrder)
    if status:
        query = query.where(PaymentOrder.payment_status == status.upper())
    query = query.order_by(PaymentOrder.created_at.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    orders = result.scalars().all()

    data = []
    for o in orders:
        txn_result = await db.execute(select(PaymentTransaction).where(PaymentTransaction.order_id == o.order_id))
        txn = txn_result.scalar_one_or_none()
        user = None
        if txn:
            user_result = await db.execute(select(CLUser).where(CLUser.id == txn.user_id))
            user = user_result.scalar_one_or_none()
        data.append({
            "order_id": o.order_id,
            "razorpay_order_id": o.razorpay_order_id,
            "razorpay_payment_id": o.razorpay_payment_id or o.cf_payment_id,
            "customer_name": user.full_name if user else None,
            "email": o.user_email,
            "amount": o.amount,
            "payment_method": txn.payment_method if txn else None,
            "payment_status": o.payment_status,
            "membership_status": txn.payment_status if txn else None,
            "created_at": o.created_at,
        })
    return data


async def handle_payment_webhook(db: AsyncSession, payload: dict, event_id: str = None):
    event = payload.get("event", "")

    # Idempotency — skip already processed events
    if event_id:
        existing = await db.execute(select(WebhookEvent).where(WebhookEvent.event_id == event_id))
        if existing.scalar_one_or_none():
            return
        db.add(WebhookEvent(event_id=event_id, event_type=event))

    entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    payment_link_entity = payload.get("payload", {}).get("payment_link", {}).get("entity", {})
    refund_entity = payload.get("payload", {}).get("refund", {}).get("entity", {})

    razorpay_payment_id = entity.get("id")
    razorpay_order_id = entity.get("order_id")
    notes = entity.get("notes") or payment_link_entity.get("notes", {})
    internal_order_id = notes.get("order_id") if notes else None

    # Find order
    payment_order = None
    if razorpay_order_id:
        result = await db.execute(select(PaymentOrder).where(PaymentOrder.razorpay_order_id == razorpay_order_id))
        payment_order = result.scalar_one_or_none()
    if not payment_order and internal_order_id:
        result = await db.execute(select(PaymentOrder).where(PaymentOrder.order_id == internal_order_id))
        payment_order = result.scalar_one_or_none()
    if not payment_order:
        await db.commit()
        return

    txn_result = await db.execute(select(PaymentTransaction).where(PaymentTransaction.order_id == payment_order.order_id))
    transaction = txn_result.scalar_one_or_none()
    now = datetime.utcnow()

    if event == "payment.authorized":
        payment_order.payment_status = "AUTHORIZED"
        payment_order.razorpay_payment_id = razorpay_payment_id
        if transaction:
            transaction.payment_status = "AUTHORIZED"

    elif event in ("payment.captured", "order.paid"):
        if not payment_order.is_paid:
            payment_order.is_paid = True
            payment_order.order_status = "PAID"
            payment_order.payment_status = "SUCCESS"
            payment_order.razorpay_payment_id = razorpay_payment_id
            payment_order.paid_at = now
            if transaction:
                transaction.payment_status = "SUCCESS"
                transaction.cashfree_payment_id = razorpay_payment_id
                transaction.payment_time = now
                transaction.payment_method = entity.get("method")
                await _activate_membership(db, transaction.user_id, payment_order.plan, payment_order.order_id, now)

    elif event == "payment.failed":
        payment_order.order_status = "FAILED"
        payment_order.payment_status = "FAILED"
        payment_order.failure_reason = entity.get("error_description") or entity.get("error_code")
        if transaction:
            transaction.payment_status = "FAILED"

    elif event == "refund.created":
        payment_order.refund_status = "REFUND_INITIATED"
        payment_order.payment_status = "REFUND_INITIATED"
        if transaction:
            transaction.refund_status = "REFUND_INITIATED"

    elif event == "refund.processed":
        payment_order.refund_status = "REFUNDED"
        payment_order.payment_status = "REFUNDED"
        payment_order.is_paid = False
        if transaction:
            transaction.refund_status = "REFUNDED"
            transaction.refunded_amount = refund_entity.get("amount", 0)

    elif event == "refund.failed":
        payment_order.refund_status = "REFUND_FAILED"
        payment_order.payment_status = "REFUND_FAILED"
        if transaction:
            transaction.refund_status = "REFUND_FAILED"

    await db.commit()


async def get_user_payments(db: AsyncSession, user_id, page: int, limit: int):
    offset = (page - 1) * limit
    result = await db.execute(
        select(PaymentTransaction)
        .where(PaymentTransaction.user_id == user_id)
        .order_by(PaymentTransaction.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return result.scalars().all()
