import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.config import get_settings
from app.db import Session
from app.routes import auth, documents, records, continuity, obligations, legacy, demo, google_auth, dependencies

settings = get_settings()
async def reminder_loop():
    from app.services.obligations import deliver
    while True:
        try:
            async with Session() as db:
                await deliver(db)
        except Exception as exc:
            logging.getLogger(__name__).warning("Reminder processing failed (%s)", type(exc).__name__)
        await asyncio.sleep(60)

@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(reminder_loop()) if settings.run_reminder_worker else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

app = FastAPI(title="FINORA API", version="0.2.0", lifespan=lifespan)

class BoundedRequestBody:
    """Enforce limits while receiving, before the multipart parser can spool data."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH", "DELETE"):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        if headers.get(b"origin", b"").decode("latin-1").rstrip("/") not in settings.origins:
            return await self.app(scope, receive, send)
        path = scope["path"]
        upload = path == "/api/v1/documents" or (path.startswith("/api/v1/documents/") and path.endswith("/versions"))
        maximum = 11 * 1024 * 1024 if upload else 64 * 1024
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > maximum:
                return await JSONResponse({"detail": "Request too large"}, status_code=413)(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, replay, send)
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type"])

@app.middleware("http")
async def security_headers(request: Request, call_next):
    length = request.headers.get("content-length")
    if length:
        try:
            size = int(length)
        except ValueError:
            return JSONResponse({"detail": "Invalid content length"}, status_code=400)
        maximum = 11 * 1024 * 1024 if (request.url.path == "/api/v1/documents" or
            (request.url.path.startswith("/api/v1/documents/") and request.url.path.endswith("/versions"))) else 64 * 1024
        if size < 0 or size > maximum:
            return JSONResponse({"detail": "Request too large"}, status_code=413)
    # Origin validation protects cookie-authenticated mutations against CSRF.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("origin", "").rstrip("/") not in settings.origins:
        return JSONResponse({"detail": "Untrusted request origin"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Pydantic's default error includes the submitted input, which may contain secrets.
    return JSONResponse({"detail": "Invalid request fields",
                         "fields": [".".join(map(str, e["loc"])) for e in exc.errors()]}, status_code=422)

@app.get("/api/v1/health")
async def health():
    async with Session() as db:
        await db.execute(text("SELECT 1"))
    return {"status": "ready"}

for router in (auth.router, google_auth.router, documents.router, records.router, continuity.router, obligations.router, legacy.router, demo.router, dependencies.router):
    app.include_router(router, prefix="/api/v1")

if settings.web_static_dir:
    web = Path(settings.web_static_dir).resolve()
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        return FileResponse(web / "index.html")

app.add_middleware(BoundedRequestBody)
