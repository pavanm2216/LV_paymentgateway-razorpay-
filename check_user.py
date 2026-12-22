import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text

async def check():
    engine = create_async_engine(
        "postgresql+asyncpg://dbadmin:MwUJ2C8ny%40MGCnYR@public-primary-pg-inbangalore-189799-1664910.db.onutho.com:5432/LV_KYC"
    )
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT email, password_hash FROM \"CL_Users\" WHERE email='pk520817@gmail.com'")
        )
        row = result.fetchone()
        if row:
            print(f"email: {row[0]}")
            print(f"password_hash: {row[1]}")
            print(f"hash length: {len(row[1]) if row[1] else 0}")
        else:
            print("User not found in CL_Users")
    await engine.dispose()

asyncio.run(check())
