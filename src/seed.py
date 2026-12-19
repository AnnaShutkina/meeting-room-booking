import asyncio
from src.db import Session
from src.models import User
from src.security import hash_password
async def main():
    async with Session() as db:
        async with db.begin():
            for name,password,role in [("alice","alice-secret","employee"),("bob","bob-secret","employee"),("admin","admin-secret","admin")]:
                from sqlalchemy import select
                if not await db.scalar(select(User).where(User.username==name)):
                    db.add(User(username=name,password_hash=hash_password(password),role=role))
if __name__=="__main__": asyncio.run(main())
