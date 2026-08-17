"""Project lifecycle: upload, processing, results, reports, feedback, files."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import TEMPLATES, attach_csrf_cookie, get_current_user, get_csrf_token, redirect, require_csrf
from app.core.config import settings
from app.core.exceptions import AppError, NotFoundError, ValidationFailed
from app.core.logging import get_logger
from app.db.models import Feedback, Layout, OptimizationScore, Project, ProjectImage, User
from app.db.session import get_db
from app.services.jobs import get_job, start_job
from app.services.storage import get_storage, new_relative_path
from app.modules.vision.preprocess import preprocess_image, validate_image_bytes

log = get_logger(__name__)
router = APIRouter(include_in_schema=False)

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[User, Depends(get_current_user)]


def _own_project(db: Session, project_id: int, user: User) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise NotFoundError("Project not found.")
    return project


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


# ------------------------------------------------------------------- create
@router.get("/projects/new", response_class=HTMLResponse)
def project_new(request: Request, user: UserDep):
    return _render(request, "project_new.html", {"max_images": settings.MAX_UPLOAD_IMAGES, "form": {}})


@router.post("/projects/new")
async def project_create(
    request: Request,
    db: DbDep,
    user: UserDep,
    _csrf: None = Depends(require_csrf),
    title: Annotated[str, Form()] = "My Room",
    room_type: Annotated[str, Form()] = "",
    requirements_text: Annotated[str, Form()] = "",
    vastu_strictness: Annotated[str, Form()] = "balanced",
    north_degrees: Annotated[float, Form()] = 0.0,
    files: Annotated[list[UploadFile], File()] = [],
):
    form = {
        "title": (title or "").strip() or "My Room",
        "room_type": (room_type or "").strip(),
        "requirements_text": (requirements_text or "").strip(),
        "vastu_strictness": vastu_strictness or "balanced",
        "north_degrees": north_degrees,
    }
    try:
        if not files or files[0].filename in ("", "undefined"):
            raise ValidationFailed("Please upload at least one room image.")
        if len(files) > settings.MAX_UPLOAD_IMAGES:
            raise ValidationFailed(f"Maximum {settings.MAX_UPLOAD_IMAGES} images per project.")

        uploads: list[tuple[str, bytes]] = []
        for up in files:
            data = await up.read()
            validate_image_bytes(data)
            uploads.append((up.filename, data))

        project = Project(
            user_id=user.id,
            title=form["title"],
            room_type=form["room_type"],
            description="",
            requirements_text=form["requirements_text"],
            vastu_strictness=form["vastu_strictness"],
            north_degrees=float(north_degrees or 0) % 360,
            status="draft",
        )
        db.add(project)
        db.flush()

        for i, (filename, data) in enumerate(uploads):
            ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
            orig_rel = new_relative_path("uploads", f".{ext}")
            proc_rel = new_relative_path("processed", ".jpg")
            orig_path = get_storage().save_bytes(orig_rel, data)
            width, height = preprocess_image(
                get_storage().resolve(orig_rel), get_storage().resolve(proc_rel)
            )
            db.add(
                ProjectImage(
                    project_id=project.id,
                    filename=filename,
                    storage_path=orig_path,
                    original_path=orig_rel,
                    processed_path=proc_rel,
                    width=width,
                    height=height,
                    is_primary=i == 0,
                )
            )

        job = start_job(project.id)
        project.status = "queued"
        db.commit()
        return redirect(f"/projects/{project.id}/process?job={job.job_id}")
    except AppError as exc:
        db.rollback()
        log.warning("project create failed: %s", exc.message)
        return _render(request, "project_new.html", {"error": exc.message, "form": form})
    except RequestValidationError as exc:
        db.rollback()
        messages = "; ".join(
            e.get("msg", "Invalid input") for e in exc.errors()
        )
        log.warning("project create validation error: %s", messages)
        return _render(request, "project_new.html", {"error": messages or "Please check your inputs.", "form": form})


# ------------------------------------------------------------------ detail
@router.get("/projects/{project_id}", response_class=HTMLResponse)
def project_detail(request: Request, db: DbDep, user: UserDep, project_id: int):
    project = _own_project(db, project_id, user)
    return _render(request, "project_detail.html", {"project": project})


# ----------------------------------------------------------------- process
@router.post("/projects/{project_id}/process")
async def project_process(
    request: Request, db: DbDep, user: UserDep, project_id: int,
    _csrf: None = Depends(require_csrf),
):
    project = _own_project(db, project_id, user)
    if not project.images:
        raise ValidationFailed("Add at least one image first.")
    job = start_job(project.id)
    project.status = "queued"
    db.commit()
    return redirect(f"/projects/{project_id}/process?job={job.job_id}")


@router.get("/projects/{project_id}/process", response_class=HTMLResponse)
def process_page(request: Request, db: DbDep, user: UserDep, project_id: int, job: str = ""):
    project = _own_project(db, project_id, user)
    return _render(request, "processing.html", {"project": project, "job_id": job})


@router.get("/projects/{project_id}/process/partial", response_class=HTMLResponse)
def process_partial(request: Request, db: DbDep, user: UserDep, project_id: int, job: str = ""):
    project = _own_project(db, project_id, user)
    state = get_job(job) if job else None
    error = project.error_message
    if not error and state and state.error:
        error = state.error
    done = project.status in ("completed", "failed")
    ctx = {
        "project": project,
        "job_id": job,
        "status": project.status,
        "stage": project.stage,
        "progress": project.progress,
        "message": state.message if state else "",
        "done": done,
        "error": error,
        "results_url": f"/projects/{project_id}/results",
    }
    return _render(request, "_progress.html", ctx)


# ---------------------------------------------------------------- results
def _movements_for(selected: Layout, baseline: Layout | None) -> list[dict]:
    """Compare a candidate layout against the baseline to list furniture moves."""
    if baseline is None or baseline.id == selected.id:
        return []
    base = {}
    for f in (baseline.layout_data or {}).get("furniture", []):
        base[f.get("id")] = f
    moves = []
    for f in (selected.layout_data or {}).get("furniture", []):
        b = base.get(f.get("id"))
        if not b:
            continue
        dx = float(f.get("x", 0)) - float(b.get("x", 0))
        dy = float(f.get("y", 0)) - float(b.get("y", 0))
        dist = (dx * dx + dy * dy) ** 0.5
        if dist > 0.05 and f.get("movable", True):
            direction = _compass(dx, dy)
            moves.append(
                {
                    "name": f.get("display_name") or f.get("class_name", "item").replace("_", " ").title(),
                    "from_x": b.get("x"),
                    "from_y": b.get("y"),
                    "to_x": f.get("x"),
                    "to_y": f.get("y"),
                    "dist": round(dist, 2),
                    "direction": direction,
                    "angle": f.get("angle", 0),
                }
            )
    moves.sort(key=lambda m: -m["dist"])
    return moves[:8]


def _compass(dx: float, dy: float) -> str:
    """Approximate compass bearing from a movement vector in meters (E = +x)."""
    import math

    if abs(dx) < 0.03 and abs(dy) < 0.03:
        return "slightly adjusted"
    angle = math.degrees(math.atan2(-dy, dx)) % 360
    labels = [
        "E", "NE", "N", "NW", "W", "SW", "S", "SE", "E",
    ]
    idx = int((angle + 22.5) // 45) % 8
    return labels[idx]


@router.get("/projects/{project_id}/results", response_class=HTMLResponse)
def project_results(request: Request, db: DbDep, user: UserDep, project_id: int, layout_id: int | None = None):
    project = _own_project(db, project_id, user)
    if project.status != "completed":
        return redirect(f"/projects/{project_id}/process")
    layouts = (
        db.query(Layout).filter(Layout.project_id == project.id).order_by(Layout.rank.asc()).all()
    )
    selected = None
    if layout_id:
        selected = db.get(Layout, layout_id)
        if selected is None or selected.project_id != project.id:
            selected = None
    if selected is None:
        selected = next((l for l in layouts if not l.is_baseline), layouts[0] if layouts else None)
    baseline = next((l for l in layouts if l.is_baseline), None)
    return _render(
        request,
        "results.html",
        {
            "project": project,
            "layouts": layouts,
            "selected": selected,
            "baseline": baseline,
            "baseline_scores": baseline.scores.to_dict() if baseline and baseline.scores else {},
            "movements": _movements_for(selected, baseline) if selected else [],
        },
    )


# -------------------------------------------------------------- regenerate
@router.post("/projects/{project_id}/layouts/{layout_id}/regenerate")
async def regenerate(
    request: Request, db: DbDep, user: UserDep, project_id: int, layout_id: int,
    _csrf: None = Depends(require_csrf),
):
    project = _own_project(db, project_id, user)
    job = start_job(project.id)
    project.status = "queued"
    db.commit()
    return redirect(f"/projects/{project_id}/process?job={job.job_id}")


@router.post("/projects/{project_id}/layouts/{layout_id}/feedback")
async def submit_feedback(
    request: Request, db: DbDep, user: UserDep, project_id: int, layout_id: int,
    _csrf: None = Depends(require_csrf),
):
    form = await request.form()
    db.add(
        Feedback(
            user_id=user.id,
            layout_id=layout_id,
            rating=int(form.get("rating", 5)),
            comment=form.get("comment", ""),
        )
    )
    db.commit()
    return redirect(f"/projects/{project_id}/results?layout_id={layout_id}")


# ---------------------------------------------------------------- reports
@router.get("/download/report/{layout_id}")
def download_report(db: DbDep, user: UserDep, layout_id: int, fmt: str = "pdf"):
    layout = db.get(Layout, layout_id)
    if layout is None or layout.project.user_id != user.id:
        raise NotFoundError("Report not found.")
    report = layout.report
    if report is None:
        raise NotFoundError("Report not generated yet.")
    rel = report.pdf_path if fmt == "pdf" and report.pdf_path else report.html_path
    if not rel:
        raise NotFoundError("Report file missing.")
    path = get_storage().resolve(rel)
    media = "application/pdf" if rel.endswith(".pdf") else "text/html"
    name = f"ai-interior-report-{layout.id}.{ 'pdf' if rel.endswith('.pdf') else 'html'}"
    return FileResponse(path, media_type=media, filename=name)


# ------------------------------------------------------------------ files
@router.get("/f/{kind}/{name}")
def serve_file(kind: str, name: str, user: UserDep):
    try:
        path = get_storage().resolve(f"{kind}/{name}")
    except ValueError:
        raise NotFoundError("File not found.")
    if not path.exists():
        raise NotFoundError("File not found.")
    suffix = name.rsplit(".", 1)[-1].lower()
    media = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "html": "text/html",
        "pdf": "application/pdf",
    }.get(suffix, "application/octet-stream")
    return FileResponse(path, media_type=media)
