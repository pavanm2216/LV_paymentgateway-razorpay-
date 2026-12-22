import asyncio
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import select, update

DATABASE_URL = "postgresql+asyncpg://dbadmin:MwUJ2C8ny%40MGCnYR@public-primary-pg-inbangalore-189799-1664910.db.onutho.com:5432/LV_KYC"

ORDER_ID = "LV_20B3230EDE3EF244"
PAYMENT_ID = "UF1P6fTtzTIU1n"

async def mark_paid():
    engine = create_async_engine(DATABASE_URL)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        from src.models.models import PaymentOrder, PaymentTransaction, UserMembership, MembershipPlan, CLUser

        order = (await db.execute(select(PaymentOrder).where(PaymentOrder.order_id == ORDER_ID))).scalar_one_or_none()
        if not order:
            print("Order not found"); return

        txn = (await db.execute(select(PaymentTransaction).where(PaymentTransaction.order_id == ORDER_ID))).scalar_one_or_none()
        plan = (await db.execute(select(MembershipPlan).where(MembershipPlan.plan_code == order.plan))).scalar_one_or_none()

        now = datetime.utcnow()
        end_date = now + timedelta(days=plan.duration_days)

        order.is_paid = True
        order.order_status = "PAID"
        order.cf_payment_id = PAYMENT_ID
        order.paid_at = now

        if txn:
            txn.payment_status = "SUCCESS"
            txn.cashfree_payment_id = PAYMENT_ID
            txn.payment_time = now

            mem = (await db.execute(select(UserMembership).where(UserMembership.user_id == txn.user_id, UserMembership.is_current == True))).scalar_one_or_none()
            if mem:
                mem.plan_id = plan.id
                mem.order_id = ORDER_ID
                mem.status = "ACTIVE"
                mem.start_date = now
                mem.end_date = end_date
                mem.activated_at = now
            else:
                db.add(UserMembership(user_id=txn.user_id, plan_id=plan.id, order_id=ORDER_ID, status="ACTIVE", start_date=now, end_date=end_date, activated_at=now, is_current=True))

            await db.execute(update(CLUser).where(CLUser.id == txn.user_id).values(
                active_plan_code=plan.plan_code,
                subscription_status="ACTIVE",
                subscription_start_date=now,
                subscription_end_date=end_date,
            ))

        await db.commit()
        print("Payment " + PAYMENT_ID + " marked as SUCCESS for order " + ORDER_ID)
        print("Membership ACTIVE until " + str(end_date))

    await engine.dispose()

asyncio.run(mark_paid())
