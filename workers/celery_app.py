"""Celery application (production job backend)."""
from __future__ import annotations

from celery import Celery

from app.core.config import settings

app = Celery(
    "ai_interior_vastu",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)
app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=900,
    task_soft_time_limit=840,
    broker_connection_retry_on_startup=True,
)
app.autodiscover_tasks(["workers"])
