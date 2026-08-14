"""JSON REST API (machine-consumable mirror of the web flows)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf, set_session_cookie
from app.core.exceptions import AuthError, NotFoundError, ValidationFailed
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.db.models import Feedback, Layout, Project, User
from app.db.session import get_db
from app.schemas.auth import ApiMessage, LoginRequest, RegisterRequest, SettingsUpdate, UserOut
from app.schemas.project import JobOut, ProjectCreate, ProjectDetail, ProjectOut
from app.services.jobs import get_job, start_job
from app.modules.vision.preprocess import preprocess_image, validate_image_bytes
from app.services.storage import get_storage, new_relative_path

log = get_logger(__name__)
router = APIRouter(prefix="/api")

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[User, Depends(get_current_user)]


def _own(db: Session, project_id: int, user: User) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise NotFoundError("Project not found.")
    return project


# -------------------------------------------------------------------- auth
@router.post("/auth/register", response_model=ApiMessage)
async def api_register(body: RegisterRequest, db: DbDep):
    if db.query(User).filter(User.email == body.email).first():
        raise ValidationFailed("Email already registered.")
    db.add(
        User(
            email=body.email,
            password_hash=hash_password(body.password),
            display_name=body.display_name,
        )
    )
    db.commit()
    return ApiMessage(message="Registered.")


@router.post("/auth/login", response_model=UserOut)
async def api_login(body: LoginRequest, db: DbDep, request: Request):
    user = db.query(User).filter(User.email == body.email).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise AuthError("Invalid credentials.")
    response = JSONResponse(content=UserOut.model_validate(user).model_dump())
    set_session_cookie(request, response, {"user_id": user.id})
    return response


@router.get("/auth/me", response_model=UserOut)
def api_me(user: UserDep):
    return UserOut.model_validate(user)


@router.patch("/auth/me", response_model=UserOut)
def api_update_me(body: SettingsUpdate, db: DbDep, user: UserDep):
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.default_vastu_strictness:
        user.default_vastu_strictness = body.default_vastu_strictness
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


# ---------------------------------------------------------------- projects
@router.post("/projects", response_model=ProjectOut)
def api_create_project(body: ProjectCreate, db: DbDep, user: UserDep):
    project = Project(
        user_id=user.id,
        title=body.title,
        room_type=body.room_type,
        description=body.description,
        requirements_text=body.requirements_text,
        vastu_strictness=body.vastu_strictness,
        north_degrees=body.north_degrees or 0,
        status="draft",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectOut.model_validate(project)


@router.get("/projects", response_model=list[ProjectOut])
def api_list_projects(db: DbDep, user: UserDep):
    projects = db.query(Project).filter(Project.user_id == user.id).order_by(Project.updated_at.desc()).all()
    return [ProjectOut.model_validate(p) for p in projects]


@router.get("/projects/{project_id}", response_model=ProjectDetail)
def api_get_project(project_id: int, db: DbDep, user: UserDep):
    return ProjectDetail.model_validate(_own(db, project_id, user))


@router.post("/projects/{project_id}/images", response_model=ProjectDetail)
async def api_upload_images(
    project_id: int,
    db: DbDep,
    user: UserDep,
    files: Annotated[list[UploadFile], File()] = [],
):
    from app.db.models import ProjectImage

    project = _own(db, project_id, user)
    if not files:
        raise ValidationFailed("No files provided.")
    for up in files:
        data = await up.read()
        validate_image_bytes(data)
        ext = up.filename.rsplit(".", 1)[-1].lower() if "." in up.filename else "jpg"
        orig_rel = new_relative_path("uploads", f".{ext}")
        proc_rel = new_relative_path("processed", ".jpg")
        get_storage().save_bytes(orig_rel, data)
        width, height = preprocess_image(get_storage().resolve(orig_rel), get_storage().resolve(proc_rel))
        db.add(
            ProjectImage(
                project_id=project.id,
                filename=up.filename,
                storage_path=orig_rel,
                original_path=orig_rel,
                processed_path=proc_rel,
                width=width,
                height=height,
                is_primary=not project.images,
            )
        )
    db.commit()
    return ProjectDetail.model_validate(_own(db, project_id, user))


@router.post("/projects/{project_id}/process", response_model=JobOut)
def api_process(project_id: int, db: DbDep, user: UserDep):
    project = _own(db, project_id, user)
    if not project.images:
        raise ValidationFailed("Add at least one image.")
    job = start_job(project.id)
    project.status = "queued"
    db.commit()
    return JobOut(job_id=job.job_id, status="queued", stage="queued", progress=0, message="Queued", project_id=project.id)


@router.get("/jobs/{job_id}", response_model=JobOut)
def api_job_status(job_id: str, db: DbDep, user: UserDep):
    state = get_job(job_id)
    if state is None:
        raise NotFoundError("Unknown job.")
    return JobOut(
        job_id=state.job_id,
        status=state.status,
        stage=state.stage,
        progress=state.progress,
        message=state.message,
        error=state.error,
        project_id=state.project_id,
    )


@router.get("/projects/{project_id}/results")
def api_results(project_id: int, db: DbDep, user: UserDep):
    project = _own(db, project_id, user)
    layouts = db.query(Layout).filter(Layout.project_id == project.id).order_by(Layout.rank.asc()).all()
    return {
        "project": {"id": project.id, "title": project.title, "status": project.status},
        "layouts": [
            {
                "id": l.id,
                "label": l.label,
                "is_baseline": l.is_baseline,
                "render_path": l.render_image_path,
                "diagram_path": l.diagram_path,
                "render_status": l.render_status,
                "rank": l.rank,
                "scores": l.scores.to_dict() if l.scores else {},
                "rationale": l.rationale,
            }
            for l in layouts
        ],
    }


@router.post("/projects/{project_id}/layouts/{layout_id}/feedback", response_model=ApiMessage)
async def api_feedback(
    project_id: int,
    layout_id: int,
    db: DbDep,
    user: UserDep,
    request: Request,
):
    await require_csrf(request)
    form = await request.form()
    layout = db.get(Layout, layout_id)
    if layout is None or layout.project_id != project_id or layout.project.user_id != user.id:
        raise NotFoundError("Layout not found.")
    db.add(
        Feedback(
            user_id=user.id,
            layout_id=layout_id,
            rating=int(form.get("rating", 5)),
            comment=form.get("comment", ""),
        )
    )
    db.commit()
    return ApiMessage(message="Feedback saved.")
