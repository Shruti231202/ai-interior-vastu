"""FastAPI dependencies: auth, CSRF, templates, DB."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AuthError
from app.core.security import csrf_valid, generate_csrf_token, read_session_token
from app.db.session import get_db

TEMPLATES = Jinja2Templates(directory="app/web/templates")

SESSION_KEY = "aiv_session"
CSRF_KEY = "aiv_csrf"


def _lazy_markdown(text: str) -> str:
    from app.web.markdown import markdown_to_html

    return markdown_to_html(text or "")


TEMPLATES.env.filters["markdown"] = _lazy_markdown


def set_session_cookie(request: Request, response, payload: dict) -> None:
    from app.core.security import create_session_token

    token = create_session_token(payload)
    response.set_cookie(
        SESSION_KEY,
        token,
        max_age=60 * 60 * 24 * 7,
        httponly=True,
        samesite="lax",
        secure=settings.ENVIRONMENT == "production",
    )
    # ensure csrf cookie exists
    get_csrf_token(request, response)


def clear_session_cookie(request: Request, response) -> None:
    response.delete_cookie(SESSION_KEY)
    response.delete_cookie(CSRF_KEY)


def get_csrf_token(request: Request, response=None) -> str:
    token = request.cookies.get(CSRF_KEY)
    if not token:
        token = generate_csrf_token()
        if response is not None:
            response.set_cookie(
                CSRF_KEY, token, httponly=True, samesite="lax",
                secure=settings.ENVIRONMENT == "production",
            )
    return token


def attach_csrf_cookie(request: Request, response, token: str) -> None:
    """Persist the CSRF token cookie if the client does not have one yet."""
    if not request.cookies.get(CSRF_KEY):
        response.set_cookie(
            CSRF_KEY, token, httponly=True, samesite="lax",
            secure=settings.ENVIRONMENT == "production",
        )


async def require_csrf(request: Request) -> None:
    expected = request.cookies.get(CSRF_KEY)
    provided = request.headers.get("x-csrf-token", "")
    if not provided and request.method == "POST":
        form = await request.form()
        provided = form.get("csrf_token", "")
    if not csrf_valid(provided, expected):
        raise AuthError("CSRF validation failed. Refresh the page and retry.", code="csrf")


def get_current_user(request: Request, db: Annotated[Session, Depends(get_db)]):
    from app.db.models import User

    token = request.cookies.get(SESSION_KEY)
    if not token:
        raise AuthError("Please log in.", code="auth_required")
    payload = read_session_token(token)
    if not payload or "user_id" not in payload:
        raise AuthError("Session expired. Please log in again.", code="auth_expired")
    user = db.get(User, payload["user_id"])
    if user is None:
        raise AuthError("Account not found.", code="auth_expired")
    request.state.user = user
    return user


def redirect_to_login() -> RedirectResponse:
    response = RedirectResponse(url="/login", status_code=303)
    return response


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url=url, status_code=303)
