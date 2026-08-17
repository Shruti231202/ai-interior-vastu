"""FastAPI application entrypoint."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api import json_api, project_routes, web_routes
from app.api.deps import SESSION_KEY
from app.core.config import settings
from app.core.exceptions import AppError, AuthError
from app.core.logging import setup_logging
from app.core.security import read_session_token
from app.db.session import SessionLocal, init_db

setup_logging()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="AI Interior Design & Vastu Optimization System — Python-only stack.",
)


@app.middleware("http")
async def load_current_user(request: Request, call_next):
    request.state.user = None
    token = request.cookies.get(SESSION_KEY)
    if token:
        payload = read_session_token(token)
        if payload and "user_id" in payload:
            with SessionLocal() as db:
                from app.db.models import User

                request.state.user = db.get(User, payload["user_id"])
    response = await call_next(request)
    return response


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    if isinstance(exc, AuthError) and request.url.path not in ("/login", "/register"):
        return RedirectResponse(url="/login", status_code=303)
    if request.url.path.startswith("/api"):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "code": exc.code})
    from app.api.deps import TEMPLATES, attach_csrf_cookie, get_csrf_token

    token = get_csrf_token(request)
    response = TEMPLATES.TemplateResponse(
        request,
        "error.html",
        {
            "request": request,
            "csrf_token": token,
            "current_user": getattr(request.state, "user", None),
            "settings": settings,
            "error_message": exc.message,
            "error_code": exc.code,
            "status_code": exc.status_code,
            "back_url": request.headers.get("referer") or "/dashboard",
        },
    )
    attach_csrf_cookie(request, response, token)
    return response


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "app": settings.APP_NAME}


app.mount("/static", StaticFiles(directory="app/web/static"), name="static")
app.include_router(web_routes.router)
app.include_router(project_routes.router)
app.include_router(json_api.router)
