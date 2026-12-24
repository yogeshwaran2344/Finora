"""Create an explicitly requested development-only account using an interactive password."""
import asyncio
import getpass
from sqlalchemy import select
from app.config import get_settings
from app.db import Session, engine
from app.models import User
from app.services.security import passwords
from pydantic import TypeAdapter, EmailStr
from app.routes.auth import Profile

async def main():
    if get_settings().environment != "development":
        raise SystemExit("Demo accounts are allowed only in development.")
    email = str(TypeAdapter(EmailStr).validate_python(input("Demo email: "))).lower()
    profile = Profile(full_name=input("Full name: "), phone=input("Phone (E.164): "))
    password = getpass.getpass("Password (12+ characters): ")
    if not 12 <= len(password) <= 128 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("Invalid or mismatched password.")
    async with Session() as db:
        if (await db.execute(select(User).where(User.email == email))).scalar_one_or_none():
            raise SystemExit("Account already exists.")
        db.add(User(full_name=profile.full_name, phone=profile.phone, email=email,
                    password_hash=await asyncio.to_thread(passwords.hash, password), verified=True))
        await db.commit()
    await engine.dispose()
    print("Development account created.")

if __name__ == "__main__":
    asyncio.run(main())
