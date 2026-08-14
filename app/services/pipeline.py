"""Pipeline orchestrator: runs the full analysis → optimize → render → explain
pipeline for a project and persists all results.
"""
from __future__ import annotations

import json
from typing import Protocol

import cv2
import numpy as np

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.domain import FurnitureItem, Intent, RoomGeometry, RoomLayout, VastuStrictness
from app.modules.constraints.additions import apply_intent_edits
from app.modules.constraints.model import build_problem_spec
from app.modules.design_rules import engine as design
from app.modules.evaluation.scoring import evaluate_layout
from app.modules.geometry import estimation as geo
from app.modules.optimizer.engine import LayoutOptimizer
from app.modules.recommendations.service import generate_recommendation
from app.modules.rendering.service import render_layout
from app.modules.reports.service import save_report
from app.modules.scene.intent import parse_intent_with_llm
from app.modules.vastu.kb import evaluate_layout as vastu_evaluate
from app.modules.vastu.kb import get_rules
from app.modules.vision.annotate import draw_detections
from app.modules.vision.detector import detect_furniture
from app.modules.vision.preprocess import load_rgb, preprocess_image, validate_image_bytes
from app.services.storage import get_storage, new_relative_path

log = get_logger(__name__)


class ProgressReporter(Protocol):
    def update(self, job_id: str, status: str = ..., stage: str = ..., progress: int = ..., message: str = ...) -> None:  # noqa: E704
        ...


def _display_for(class_name: str) -> str:
    return class_name.replace("_", " ").title()


def _class_from_target(target: str) -> str:
    # normalize free-text targets like "Study Table" -> "study table"
    return target.strip().lower().replace("_", " ")


def _infer_room_type(items: list[FurnitureItem], declared: str) -> str:
    if declared:
        return declared
    counts: dict[str, int] = {}
    for f in items:
        if f.class_name in ("bed",):
            counts["bedroom"] = counts.get("bedroom", 0) + 1
        if f.class_name in ("couch", "tv", "coffee table"):
            counts["living room"] = counts.get("living room", 0) + 1
        if f.class_name in ("dining table",):
            counts["dining"] = counts.get("dining", 0) + 1
        if f.class_name in ("study table", "bookshelf"):
            counts["study"] = counts.get("study", 0) + 1
        if f.class_name in ("refrigerator", "oven", "microwave", "sink"):
            counts["kitchen"] = counts.get("kitchen", 0) + 1
    return max(counts, key=counts.get) if counts else "room"


class PipelineService:
    def run_project(self, project_id: int, reporter: ProgressReporter | None = None) -> None:
        self._run(project_id, reporter)

    def _run(self, project_id: int, reporter: ProgressReporter | None) -> None:
        self._set_status(project_id, "running", "detect", 10, "Detecting furniture")

        last_stage = "detect"
        last_progress = 10
        try:
            with SessionLocal() as db:
                project = _get_project(db, project_id)
                if project is None:
                    return
                images = sorted(project.images, key=lambda i: (not i.is_primary, i.id))
                if not images:
                    project.status, project.error_message = "failed", "No images uploaded."
                    db.commit()
                    return

                primary = images[0]
                rgb = load_rgb(get_storage().resolve(primary.processed_path))

                detections = detect_furniture(rgb, room_type=project.room_type or "")
                for det in detections:
                    primary.objects.append(
                        _DetectedObjectRow(
                            class_name=det.class_name,
                            confidence=det.confidence,
                            bbox_xyxy=det.bbox_xyxy,
                            polygon=det.polygon,
                            footprint={},
                            estimated_depth=0.0,
                            movable=det.movable,
                        )
                    )
                db.commit()

                annotated = draw_detections(rgb, detections)
                ann_rel = new_relative_path("renders", ".jpg")
                cv2.imwrite(str(get_storage().resolve(ann_rel)), cv2.cvtColor(annotated, cv2.COLOR_RGB2BGR))
                primary.annotations_path = ann_rel
                db.commit()

                last_stage = "geometry"
                last_progress = 30
                self._set_status(project_id, "running", last_stage, last_progress, "Estimating room geometry")

                floor_mask = geo.estimate_floor_mask(rgb)
                geometry = geo.estimate_room_geometry(rgb, floor_mask, project.north_degrees)
                footprints = geo.project_footprints(rgb, floor_mask, detections)
                for obj, footprint in zip(primary.objects, footprints):
                    obj.footprint = footprint
                    obj.estimated_depth = 1.0 - min(obj.bbox_xyxy[3] / max(rgb.shape[0], 1), 1.0)
                db.commit()

                intent = parse_intent_with_llm(project.requirements_text or "")
                room_type = _infer_room_type(
                    [FurnitureItem(id=str(o.id), class_name=o.class_name, width=0, height=0, x=0, y=0) for o in primary.objects],
                    project.room_type or "",
                )
                project.intent_json = intent_to_dict(intent)
                project.room_type = room_type
                geometry.room_type = room_type

                scene = _SceneAnalysisRow(
                    project=project,
                    room_type=room_type,
                    style_tags=intent.style_tags,
                    geometry={"room_polygon": geometry.room_polygon, "confidence": geometry.confidence},
                    north_vector=geometry.north_vector,
                    confidence_metrics={"detection_count": len(detections)},
                )
                db.add(scene)
                db.commit()

                base_layout = self._build_layout(project, geometry, intent)
                db.commit()

                last_stage = "optimize"
                last_progress = 50
                self._set_status(project_id, "running", last_stage, last_progress, "Optimizing furniture layout")

                before_scores = evaluate_layout(base_layout, intent)
                edited = apply_intent_edits(base_layout, intent)
                spec = build_problem_spec(edited, intent, project.vastu_strictness)

                optimizer = LayoutOptimizer(
                    layout=edited,
                    spec=spec,
                    top_k=settings.LAYOUTS_PER_PROJECT,
                )
                candidates, _ = optimizer.optimize()

                last_stage = "render"
                last_progress = 75
                self._set_status(project_id, "running", last_stage, last_progress, "Rendering layouts")

                # baseline row
                baseline_row = self._persist_layout(
                    db, project, label="Original layout", rank=0, is_baseline=True,
                    layout=base_layout, scores=before_scores, before=base_layout, strictness=project.vastu_strictness,
                )

                rows = [baseline_row]
                for idx, cand in enumerate(candidates[: settings.LAYOUTS_PER_PROJECT]):
                    scores = evaluate_layout(cand, intent)
                    row = self._persist_layout(
                        db, project, label=f"Layout {idx + 1}", rank=idx + 1, is_baseline=False,
                        layout=cand, scores=scores, before=base_layout, strictness=project.vastu_strictness,
                    )
                    rows.append(row)
                db.commit()

                last_stage = "report"
                last_progress = 90
                self._set_status(project_id, "running", last_stage, last_progress, "Generating report")

                best = next((r for r in rows if not r.is_baseline), None)
                if best is not None and best.report is None:
                    context = self._report_context(db, best)
                    paths = save_report(context)
                    best.report = _ReportRow(html_path=paths["html"], pdf_path=paths["pdf"])
                    db.commit()

                project.status = "completed"
                project.stage = "done"
                project.progress = 100
                db.commit()

            log.info("project %s completed", project_id)
        except Exception as exc:
            log.exception("project %s pipeline failed", project_id)
            self._set_status(
                project_id, "failed", last_stage, last_progress,
                f"Pipeline failed during {last_stage}: {exc}",
            )

    # ------------------------------------------------------------------
    def _build_layout(self, project, geometry: RoomGeometry, intent: Intent) -> RoomLayout:
        items: list[FurnitureItem] = []
        for image in project.images:
            for obj in image.objects:
                fp = obj.footprint or {"x": 0.3, "y": 0.5, "w": 0.2, "h": 0.2}
                items.append(
                    FurnitureItem(
                        id=f"obj_{obj.id}",
                        class_name=obj.class_name,
                        display_name=_display_for(obj.class_name),
                        width=float(fp.get("w", 0.2)),
                        height=float(fp.get("h", 0.2)),
                        x=float(fp.get("x", 0.3)),
                        y=float(fp.get("y", 0.5)),
                        movable=obj.movable,
                        confidence=obj.confidence,
                        bbox_xyxy=list(obj.bbox_xyxy or []),
                        polygon=[list(p) for p in (obj.polygon or [])],
                        metadata={"depth": obj.estimated_depth},
                    )
                )
        layout = RoomLayout(
            geometry=geometry,
            furniture=items,
            intent=intent,
            source_image_path=project.images[0].processed_path if project.images else "",
            vastu_strictness=VastuStrictness(project.vastu_strictness),
        )
        return layout

    def _persist_layout(
        self, db, project, *, label, rank, is_baseline, layout: RoomLayout,
        scores, before: RoomLayout, strictness: str,
    ):
        from app.db.models import Layout as LayoutRow, OptimizationScore, VastuEvaluation

        source_path = get_storage().resolve(layout.source_image_path) if layout.source_image_path else None
        render_res = render_layout(layout, source_path)
        row = LayoutRow(
            project=project,
            label=label,
            algorithm="nsga2",
            generation=1,
            is_baseline=is_baseline,
            layout_data=layout_to_dict(layout, before),
            diagram_path=render_res.relative_path,
            render_image_path=render_res.relative_path,
            render_status=render_res.status,
            rank=rank,
            rationale="",
        )
        db.add(row)
        db.flush()

        db.add(
            OptimizationScore(
                layout=row,
                functionality=scores.functionality,
                aesthetics=scores.aesthetics,
                space_util=scores.space_util,
                vastu=scores.vastu,
                user_match=scores.user_match,
                feasibility=scores.feasibility,
                overall=scores.overall,
                weights=scores.weights,
            )
        )

        _, evals = vastu_evaluate(layout, layout.intent)
        for e in evals:
            if e.status == "n/a":
                continue
            db.add(
                VastuEvaluation(
                    layout=row,
                    rule_id=e.rule_id,
                    zone=e.zone,
                    target=e.target,
                    status=e.status,
                    detail=e.detail,
                )
            )

        rationale = generate_recommendation(
            before, layout, evaluate_layout(before), scores, vastu_evals=evals
        )
        row.rationale = rationale
        db.flush()
        return row

    def _report_context(self, db, layout_row) -> dict:
        score = layout_row.scores
        return {
            "project_title": layout_row.project.title,
            "layout_label": layout_row.label,
            "room_type": layout_row.project.room_type,
            "requirements": layout_row.project.requirements_text,
            "scores": score.to_dict() if score else {},
            "rationale": layout_row.rationale,
            "render_image": _data_uri(layout_row.render_image_path) if layout_row.render_image_path else "",
            "original_image": _data_uri(
                layout_row.project.images[0].processed_path
            ) if layout_row.project.images else "",
            "vastu_notes": [
                {"rule_id": e.rule_id, "zone": e.zone, "status": e.status}
                for e in layout_row.vastu_evaluations
            ],
            "detected_items": [
                {"name": o.class_name, "confidence": round(o.confidence, 2), "bbox": o.bbox_xyxy}
                for im in layout_row.project.images
                for o in im.objects
            ],
            "rules_markdown": get_rules_as_text(),
        }

    def _set_status(self, project_id: int, status: str, stage: str, progress: int, message: str) -> None:
        from app.db.session import SessionLocal as _SL

        with _SL() as db:
            project = _get_project(db, project_id)
            if project:
                project.status = status
                project.stage = stage
                project.progress = progress
                project.error_message = "" if status != "failed" else message
                db.commit()
        log.info("[%s] %s%% %s — %s", project_id, progress, stage, message)


# ---------------------------------------------------------------- helpers
def intent_to_dict(intent: Intent) -> dict:
    return {
        "style_tags": intent.style_tags,
        "rooms_mentioned": intent.rooms_mentioned,
        "actions": [{"type": a.type.value, "targets": a.targets, "params": a.params} for a in intent.actions],
        "raw_text": intent.raw_text,
        "confidence": intent.confidence,
    }


def layout_to_dict(layout: RoomLayout, before: RoomLayout | None = None) -> dict:
    return {
        "room_type": layout.geometry.room_type,
        "furniture": [
            {
                "id": f.id,
                "class_name": f.class_name,
                "display_name": f.display_name or f.class_name.title(),
                "x": round(f.x, 3),
                "y": round(f.y, 3),
                "w": round(f.width, 3),
                "h": round(f.height, 3),
                "angle": f.angle,
                "movable": f.movable,
                "confidence": f.confidence,
            }
            for f in layout.furniture
        ],
        "zones": [{"name": z.name, "cx": z.cx, "cy": z.cy} for z in layout.geometry.zones],
        "north_vector": layout.geometry.north_vector,
    }


def get_rules_as_text() -> str:
    return "\n".join(f"- {r.rule_id}: {r.rationale}" for r in get_rules())


def _data_uri(rel_path: str) -> str:
    import base64

    path = get_storage().resolve(rel_path)
    if not path.exists():
        return ""
    suffix = rel_path.rsplit(".", 1)[-1].lower()
    mime = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
    }.get(suffix, "image/jpeg")
    data = path.read_bytes()
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


# ------------------------------------------------------------- lazy imports
def _get_project(db, project_id):
    from app.db.models import Project

    return db.get(Project, project_id)


from app.db.models import DetectedObject as _DetectedObjectRow  # noqa: E402
from app.db.models import Project as _ProjectClass  # noqa: E402
from app.db.models import Report as _ReportRow  # noqa: E402
from app.db.models import SceneAnalysis as _SceneAnalysisRow  # noqa: E402
