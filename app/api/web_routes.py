"""Static / marketing pages, authentication pages, dashboard, settings."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    TEMPLATES,
    attach_csrf_cookie,
    clear_session_cookie,
    get_current_user,
    get_csrf_token,
    redirect,
    require_csrf,
    set_session_cookie,
)
from app.core.config import settings
from app.core.exceptions import AuthError
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, SettingsUpdate

log = get_logger(__name__)
router = APIRouter(include_in_schema=False)

DbDep = Annotated[Session, Depends(get_db)]


def _render(request: Request, name: str, ctx: dict | None = None):
    token = get_csrf_token(request)
    base = {
        "request": request,
        "csrf_token": token,
        "current_user": getattr(request.state, "user", None),
        "settings": settings,
    }
    if ctx:
        base.update(ctx)
    response = TEMPLATES.TemplateResponse(request, name, base)
    attach_csrf_cookie(request, response, token)
    return response


# ------------------------------------------------------------- public pages
@router.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return _render(request, "landing.html")


@router.get("/about", response_class=HTMLResponse)
def about(request: Request):
    return _render(request, "about.html")


@router.get("/features", response_class=HTMLResponse)
def features(request: Request):
    return _render(request, "features.html")


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return _render(request, "help.html")


# --------------------------------------------------------------- auth pages
@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return _render(request, "register.html")


@router.post("/register", response_class=HTMLResponse)
async def register_submit(request: Request, db: DbDep):
    await require_csrf(request)
    form = await request.form()
    data = RegisterRequest(email=form["email"], password=form["password"], display_name=form.get("display_name", ""))
    if db.query(User).filter(User.email == data.email).first():
        return _render(request, "register.html", {"error": "An account with this email already exists."})
    user = User(email=data.email, password_hash=hash_password(data.password), display_name=data.display_name)
    db.add(user)
    db.commit()
    db.refresh(user)
    response = RedirectResponse(url="/dashboard", status_code=303)
    set_session_cookie(request, response, {"user_id": user.id})
    return response


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return _render(request, "login.html")


@router.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request, db: DbDep):
    await require_csrf(request)
    form = await request.form()
    user = db.query(User).filter(User.email == form["email"]).first()
    if not user or not verify_password(form["password"], user.password_hash):
        return _render(request, "login.html", {"error": "Invalid email or password."})
    response = RedirectResponse(url="/dashboard", status_code=303)
    set_session_cookie(request, response, {"user_id": user.id})
    return response


@router.post("/logout")
async def logout(request: Request):
    response = RedirectResponse(url="/", status_code=303)
    clear_session_cookie(request, response)
    return response


# ------------------------------------------------------------ authenticated
@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: DbDep, user: Annotated[User, Depends(get_current_user)]):
    projects = db.query(Project).filter(Project.user_id == user.id).order_by(Project.updated_at.desc()).limit(12).all()
    return _render(request, "dashboard.html", {"projects": projects})


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, user: Annotated[User, Depends(get_current_user)], saved: str = ""):
    return _render(request, "settings.html", {"user": user, "saved": saved == "1"})


@router.post("/settings")
async def settings_submit(request: Request, db: DbDep, user: Annotated[User, Depends(get_current_user)]):
    await require_csrf(request)
    form = await request.form()
    update = SettingsUpdate(
        display_name=form.get("display_name") or None,
        default_vastu_strictness=form.get("default_vastu_strictness") or None,
    )
    if update.display_name is not None:
        user.display_name = update.display_name
    if update.default_vastu_strictness:
        user.default_vastu_strictness = update.default_vastu_strictness
    db.commit()
    return redirect("/settings?saved=1")


from app.db.models import Project  # noqa: E402
