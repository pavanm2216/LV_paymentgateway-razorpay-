from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

stored_hash = "$2b$12$bqNzF4mkBLxexSNiXhBhrO7qsOoPbeywWoLXlURtqRK.zwguGsHW6"

passwords = [
    "Pavan@2216",
    "pavan@2216",
    "Pavan2216",
    "pavan2216",
    "Pavan@2216!",
    "123456",
    "password",
]

for p in passwords:
    result = pwd_context.verify(p, stored_hash)
    print(f"{p}: {result}")
