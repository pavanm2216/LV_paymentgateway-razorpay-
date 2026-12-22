import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import select, text

DATABASE_URL = "postgresql+asyncpg://dbadmin:MwUJ2C8ny%40MGCnYR@public-primary-pg-inbangalore-189799-1664910.db.onutho.com:5432/LV_KYC"

async def check():
    engine = create_async_engine(DATABASE_URL)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        print("=== CL_PaymentOrders ===")
        r = await db.execute(text('SELECT id, order_id, plan, amount, cf_order_id, order_status, is_paid, paid_at FROM "CL_PaymentOrders" ORDER BY id DESC LIMIT 5'))
        for row in r.fetchall():
            print(dict(row._mapping))

        print("\n=== CL_PaymentTransactions ===")
        r = await db.execute(text('SELECT id, order_id, amount, payment_status, cashfree_payment_id, payment_time FROM "CL_PaymentTransactions" ORDER BY id DESC LIMIT 5'))
        for row in r.fetchall():
            print(dict(row._mapping))

        print("\n=== CL_UserMemberships ===")
        r = await db.execute(text('SELECT id, user_id, plan_id, order_id, status, start_date, end_date, is_current FROM "CL_UserMemberships" ORDER BY id DESC LIMIT 5'))
        for row in r.fetchall():
            print(dict(row._mapping))

        print("\n=== CL_MembershipPlans ===")
        r = await db.execute(text('SELECT id, plan_code, plan_name, amount, duration_days, is_active FROM "CL_MembershipPlans"'))
        for row in r.fetchall():
            print(dict(row._mapping))

        print("\n=== CL_Users subscription ===")
        r = await db.execute(text('SELECT id, email, active_plan_code, subscription_status, subscription_start_date, subscription_end_date FROM "CL_Users" WHERE email=\'pk520817@gmail.com\''))
        for row in r.fetchall():
            print(dict(row._mapping))

    await engine.dispose()

asyncio.run(check())
