from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.config import get_settings
import ssl

class Base(DeclarativeBase):
    pass

settings = get_settings()
connect_args = {}
if settings.database_tls_ca:
    connect_args["ssl"] = ssl.create_default_context(cafile=settings.database_tls_ca)
elif settings.database_tls_mode == "render-internal":
    # Render's private Postgres endpoint uses a self-signed certificate.
    # The settings validator restricts this mode to Render's private hostname.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    connect_args["ssl"] = context
engine = create_async_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)
Session = async_sessionmaker(engine, expire_on_commit=False)

async def get_db():
    async with Session() as db:
        yield db
