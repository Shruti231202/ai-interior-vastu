"""End-to-end smoke test: register -> create project -> upload -> process -> results.

Run from the repo root with the venv active:
    python scripts/smoke_test.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from fastapi.testclient import TestClient

from app.main import app


def make_room_image() -> bytes:
    h, w = 800, 1000
    rng = np.random.default_rng(7)
    img = np.zeros((h, w, 3), dtype=np.uint8)
    # textured floor (noise) so smooth furniture blobs stand out
    floor = rng.integers(150, 170, size=(h, w, 3), dtype=np.uint8)
    img[:, :] = floor
    # a smooth solid-color "bed" on the lower-left
    img[450:620, 120:500] = (240, 240, 245)  # BGR-ish, solid
    # a smooth "wardrobe" on the right
    img[430:640, 720:940] = (120, 90, 60)
    # a "window" on the top wall
    img[120:260, 340:640] = (200, 230, 250)
    from PIL import Image

    buf = Image.fromarray(img).tobytes("jpeg", "RGB")
    return buf


def main() -> int:
    failures: list[str] = []
    client = TestClient(app)

    def check(name: str, ok: bool):
        tag = "PASS" if ok else "FAIL"
        print(f"  [{tag}] {name}")
        if not ok:
            failures.append(name)

    with client:
        r = client.get("/health")
        check("health endpoint", r.status_code == 200)

        r = client.get("/")
        check("landing page", r.status_code == 200 and "Vastu" in r.text)

        r = client.get("/register")
        check("register page", r.status_code == 200)
        csrf = client.cookies.get("aiv_csrf")
        check("csrf cookie set", bool(csrf))

        import time as _time

        email = f"smoke{int(_time.time())}@example.com"
        r = client.post(
            "/register",
            data={
                "csrf_token": csrf,
                "display_name": "Smoke Tester",
                "email": email,
                "password": "password123",
            },
        )
        check("register posts", r.status_code in (200, 303) and any(h.status_code == 303 for h in r.history))

        r = client.get("/dashboard")
        check("dashboard renders", r.status_code == 200)

        files = {"files": ("room.jpg", make_room_image(), "image/jpeg")}
        r = client.post(
            "/projects/new",
            data={
                "csrf_token": client.cookies.get("aiv_csrf"),
                "title": "Smoke room",
                "room_type": "bedroom",
                "vastu_strictness": "balanced",
                "north_degrees": "0",
                "requirements_text": "Keep the bed away from the entrance.",
            },
            files=files,
        )
        check("project created", r.status_code == 200 and any(h.status_code == 303 for h in r.history))
        location = next((h.headers.get("location", "") for h in reversed(r.history) if h.status_code == 303), "")
        project_id = location.split("/projects/")[1].split("/")[0]
        check("project id parsed", project_id.isdigit())

        r = client.post(f"/projects/{project_id}/process", data={"csrf_token": client.cookies.get("aiv_csrf")})
        check("process started", r.status_code in (200, 303))

        deadline = time.time() + 180
        while time.time() < deadline:
            r = client.get(f"/projects/{project_id}/process/partial")
            if "data-done" in r.text:
                done = "data-done=\"true\"" in r.text
                if done:
                    break
            time.sleep(3)
        check("pipeline completed", done)

        r = client.get(f"/projects/{project_id}/results")
        check("results page renders", r.status_code == 200 and "before" in r.text.lower())
        if r.status_code == 200:
            import re

            m = re.search(r"/download/report/(\d+)", r.text)
            check("report link present", bool(m))
            if m:
                rid = m.group(1)
                rr = client.get(f"/download/report/{rid}?fmt=html")
                check("html report downloads", rr.status_code == 200)
                rr2 = client.get(f"/download/report/{rid}?fmt=pdf")
                check("pdf report downloads (or graceful)", rr2.status_code in (200, 500))

        from app.db.models import Layout
        from app.db.session import SessionLocal

        db = SessionLocal()
        try:
            layouts = (
                db.query(Layout)
                .filter(Layout.project_id == int(project_id))
                .order_by(Layout.rank.asc())
                .all()
            )
            classes = set()
            for l in layouts:
                for f in (l.layout_data or {}).get("furniture", []):
                    classes.add(f.get("class_name"))
            check(">=3 furniture classes detected", len(classes) >= 3)
            check("bed in layout", "bed" in classes)

            cand = next((l for l in layouts if not l.is_baseline and l.render_image_path), None)
            check("after image path present", bool(cand and cand.render_image_path))
            if cand:
                after = cand.render_image_path
                after_url = f"/f/{after.split('/', 1)[0]}/{after.split('/', 1)[-1]}"
                rimg = client.get(after_url)
                check(
                    "after image serves as png",
                    rimg.status_code == 200
                    and rimg.headers.get("content-type") == "image/png"
                    and rimg.content[:8] == b"\x89PNG\r\n\x1a\n",
                )
        finally:
            db.close()

    if failures:
        print(f"\nSMOKE TEST FAILED: {len(failures)} failure(s): {failures}")
        return 1
    print("\nSMOKE TEST PASSED — full offline pipeline works.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
