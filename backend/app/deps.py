from fastapi import Depends, Request, HTTPException
from app.db import get_db
from app.services.security import current_user

async def require_user(request: Request, db=Depends(get_db)):
    user = await current_user(request, db)
    if user.is_demo and request.method not in ("GET", "HEAD", "OPTIONS"):
        raise HTTPException(403, "Use the guided demo controls for changes")
    return user
