"""Celery task wrappers around the pipeline service."""
from __future__ import annotations

from app.core.logging import get_logger
from app.services.pipeline import PipelineService
from workers.celery_app import app

log = get_logger(__name__)


@app.task(name="pipeline.process_project", bind=True)
def process_project(self, project_id: int) -> dict:
    reporter = CeleryReporter(self)
    PipelineService().run_project(project_id, reporter=reporter)
    return {"project_id": project_id, "status": "completed"}


class CeleryReporter:
    """Mirror thread-backend progress into Celery task state."""

    def __init__(self, task):
        self.task = task

    def update(self, job_id, status="", stage="", progress=0, message=""):
        self.task.update_state(
            state="PROGRESS",
            meta={
                "stage": stage,
                "progress": progress,
                "message": message,
                "status": status,
            },
        )
