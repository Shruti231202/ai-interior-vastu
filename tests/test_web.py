"""Regression tests for the web flow (form errors must be visible, input preserved)."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.main import app


def _register_and_login(client: TestClient) -> None:
    client.get("/register")
    csrf = client.cookies.get("aiv_csrf")
    assert csrf
    r = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "display_name": "Test User",
            "email": f"web-test-{time.time_ns()}@example.com",
            "password": "password123",
        },
    )
    assert any(h.status_code == 303 for h in r.history)


def test_project_create_rejects_non_image_with_visible_error() -> None:
    with TestClient(app) as client:
        _register_and_login(client)
        r = client.get("/projects/new")
        assert r.status_code == 200
        csrf = client.cookies.get("aiv_csrf")

        r = client.post(
            "/projects/new",
            data={
                "csrf_token": csrf,
                "title": "My Redesign",
                "room_type": "bedroom",
                "vastu_strictness": "balanced",
                "north_degrees": "45",
                "requirements_text": "Keep it open.",
            },
            files={"files": ("room.txt", b"not an image", "text/plain")},
        )
        assert r.status_code == 200
        assert "Unsupported image type" in r.text
        assert "My Redesign" in r.text
        assert "Keep it open." in r.text


def test_project_create_requires_at_least_one_image() -> None:
    with TestClient(app) as client:
        _register_and_login(client)
        r = client.get("/projects/new")
        csrf = client.cookies.get("aiv_csrf")

        r = client.post(
            "/projects/new",
            data={
                "csrf_token": csrf,
                "title": "Empty upload",
                "room_type": "",
                "vastu_strictness": "balanced",
                "north_degrees": "0",
                "requirements_text": "",
            },
        )
        assert r.status_code == 200
        assert "at least one room image" in r.text
        assert "Empty upload" in r.text
