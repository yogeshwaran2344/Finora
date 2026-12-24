import asyncio
from alembic import context
from app.db import Base, engine
from app import models, continuity_models, legacy_models, demo_models, dependency_models

def run(connection):
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()

async def main():
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()

if context.is_offline_mode():
    raise RuntimeError("Run migrations online against PostgreSQL")
asyncio.run(main())
