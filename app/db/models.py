"""ORM models."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import JsonType


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    default_vastu_strictness: Mapped[str] = mapped_column(
        String(16), default="balanced", nullable=False
    )

    projects: Mapped[list["Project"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    room_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    intent_json: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)
    requirements_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    vastu_strictness: Mapped[str] = mapped_column(String(16), default="balanced", nullable=False)
    north_degrees: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="draft", nullable=False, index=True
    )  # draft|queued|running|completed|failed
    stage: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)

    user: Mapped[User] = relationship(back_populates="projects")
    images: Mapped[list["ProjectImage"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    scenes: Mapped[list["SceneAnalysis"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    layouts: Mapped[list["Layout"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectImage(TimestampMixin, Base):
    __tablename__ = "project_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    original_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    processed_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    annotations_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    height: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    project: Mapped[Project] = relationship(back_populates="images")
    objects: Mapped[list["DetectedObject"]] = relationship(
        back_populates="image", cascade="all, delete-orphan"
    )


class DetectedObject(TimestampMixin, Base):
    __tablename__ = "detected_objects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    image_id: Mapped[int] = mapped_column(
        ForeignKey("project_images.id", ondelete="CASCADE"), index=True
    )
    class_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bbox_xyxy: Mapped[list] = mapped_column(JsonType, default=list, nullable=False)
    polygon: Mapped[list] = mapped_column(JsonType, default=list, nullable=False)
    footprint: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)
    estimated_depth: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    movable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    image: Mapped[ProjectImage] = relationship(back_populates="objects")


class SceneAnalysis(TimestampMixin, Base):
    __tablename__ = "scene_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    room_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    style_tags: Mapped[list] = mapped_column(JsonType, default=list, nullable=False)
    geometry: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)
    north_vector: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)
    confidence_metrics: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)

    project: Mapped[Project] = relationship(back_populates="scenes")


class Layout(TimestampMixin, Base):
    __tablename__ = "layouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(64), default="Layout 1", nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), default="nsga2", nullable=False)
    generation: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    layout_data: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)
    diagram_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    render_image_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    render_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rank: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    project: Mapped[Project] = relationship(back_populates="layouts")
    scores: Mapped[list["OptimizationScore"]] = relationship(
        back_populates="layout", cascade="all, delete-orphan", uselist=False
    )
    vastu_evaluations: Mapped[list["VastuEvaluation"]] = relationship(
        back_populates="layout", cascade="all, delete-orphan"
    )
    report: Mapped["Report | None"] = relationship(
        back_populates="layout", cascade="all, delete-orphan", uselist=False
    )


class OptimizationScore(TimestampMixin, Base):
    __tablename__ = "optimization_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    layout_id: Mapped[int] = mapped_column(
        ForeignKey("layouts.id", ondelete="CASCADE"), unique=True, index=True
    )
    functionality: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    aesthetics: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    space_util: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    vastu: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    user_match: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    feasibility: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    overall: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weights: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)

    layout: Mapped[Layout] = relationship(back_populates="scores")

    def to_dict(self) -> dict:
        return {
            "overall": self.overall,
            "functionality": self.functionality,
            "aesthetics": self.aesthetics,
            "space_util": self.space_util,
            "vastu": self.vastu,
            "user_match": self.user_match,
            "feasibility": self.feasibility,
            "weights": self.weights or {},
        }


class VastuEvaluation(TimestampMixin, Base):
    __tablename__ = "vastu_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    layout_id: Mapped[int] = mapped_column(ForeignKey("layouts.id", ondelete="CASCADE"), index=True)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    zone: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    target: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="compliant", nullable=False)
    detail: Mapped[dict] = mapped_column(JsonType, default=dict, nullable=False)

    layout: Mapped[Layout] = relationship(back_populates="vastu_evaluations")


class Report(TimestampMixin, Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    layout_id: Mapped[int] = mapped_column(
        ForeignKey("layouts.id", ondelete="CASCADE"), unique=True, index=True
    )
    html_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    pdf_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)

    layout: Mapped[Layout] = relationship(back_populates="report")


class Feedback(TimestampMixin, Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    layout_id: Mapped[int] = mapped_column(ForeignKey("layouts.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
