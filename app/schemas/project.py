from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    room_type: str = Field(default="", max_length=64)
    description: str = Field(default="", max_length=2000)
    requirements_text: str = Field(default="", max_length=2000)
    vastu_strictness: str = Field(default="balanced", pattern="^(soft|balanced|strict)$")
    north_degrees: float | None = Field(default=None, ge=0, lt=360)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    room_type: str
    description: str
    requirements_text: str
    vastu_strictness: str
    status: str
    error_message: str
    intent_json: dict
    created_at: datetime
    updated_at: datetime


class ImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    storage_path: str
    width: int
    height: int
    is_primary: bool


class ProjectDetail(ProjectOut):
    images: list[ImageOut] = []


class JobOut(BaseModel):
    job_id: str
    status: str
    stage: str
    progress: int
    message: str
    error: str = ""
    project_id: int | None = None
