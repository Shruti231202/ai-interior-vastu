"""Job registry and executor.

``thread`` backend runs the pipeline on an in-process thread pool (no Redis
required — great for dev/demo). ``celery`` backend enqueues the same pipeline
for production scaling.
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)


@dataclass
class JobState:
    job_id: str
    status: str = "queued"
    stage: str = ""
    progress: int = 0
    message: str = "Queued"
    project_id: int | None = None
    started_at: float | None = None
    finished_at: float | None = None
    error: str = ""


class _ThreadBackend:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=4)
        self._jobs: dict[str, JobState] = {}
        self._lock = threading.Lock()

    def submit(self, project_id: int) -> JobState:
        from app.services.pipeline import PipelineService

        job = JobState(job_id=uuid.uuid4().hex, project_id=project_id)
        with self._lock:
            self._jobs[job.job_id] = job
        self._executor.submit(self._run, job, PipelineService())
        return job

    def _run(self, job: JobState, service) -> None:
        job.started_at = time.time()
        self.update(job.job_id, status="running", message="Pipeline started")
        try:
            service.run_project(job.project_id, reporter=self)
            self.update(job.job_id, status="completed", progress=100, message="Completed")
        except Exception as exc:  # noqa: BLE001
            log.exception("job %s failed", job.job_id)
            self.update(job.job_id, status="failed", message="Failed", error=str(exc))
        finally:
            job.finished_at = time.time()

    def update(self, job_id: str, **kwargs) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job:
                for k, v in kwargs.items():
                    setattr(job, k, v)
            else:
                job = JobState(job_id=job_id, **kwargs)
                self._jobs[job_id] = job

    def get(self, job_id: str) -> JobState | None:
        with self._lock:
            return self._jobs.get(job_id)


_backend: _ThreadBackend | None = None


def _get_thread_backend() -> _ThreadBackend:
    global _backend
    if _backend is None:
        _backend = _ThreadBackend()
    return _backend


def start_job(project_id: int) -> JobState:
    if settings.JOB_BACKEND == "celery":
        try:
            from workers.tasks import process_project  # lazy

            async_result = process_project.delay(project_id)
            state = JobState(job_id=async_result.id, project_id=project_id)
            _get_thread_backend()._jobs[state.job_id] = state
            return state
        except Exception as exc:  # noqa: BLE001
            log.warning("celery unavailable (%s); falling back to thread backend", exc)
    return _get_thread_backend().submit(project_id)


def get_job(job_id: str) -> JobState | None:
    if settings.JOB_BACKEND == "celery":
        try:
            from celery.result import AsyncResult
            from workers.celery_app import app as celery_app

            res = AsyncResult(job_id, app=celery_app)
            state = _get_thread_backend().get(job_id) or JobState(job_id=job_id)
            state.status = res.state.lower()
            if res.ready() and res.failed():
                state.status = "failed"
                state.error = str(res.result)
            elif res.ready():
                state.status = "completed"
                state.progress = 100
            return state
        except Exception:  # noqa: BLE001
            pass
    return _get_thread_backend().get(job_id)
