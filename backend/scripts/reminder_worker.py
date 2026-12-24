import asyncio
from app.db import Session, engine
from app.services.obligations import deliver

async def main():
    try:
        while True:
            async with Session() as db:
                await deliver(db)
            await asyncio.sleep(60)
    finally:
        await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
