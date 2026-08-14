# AI Interior Design & Vastu Optimization System

Upload a room photo → the pipeline detects furniture, estimates the room
geometry, proposes optimized layouts (comfort, circulation, space use, Vastu),
renders previews, and generates an explanation report.

**Python-only stack, no GPU required.** Photoreal rendering is optional via a
cloud API (Replicate); a 2D diagram renderer and a template-based rationale
generator keep the whole flow working offline.

## Features

- **Computer vision detection** — YOLO instance segmentation with a
  deterministic heuristic fallback (works with zero ML dependencies installed).
- **Room geometry estimation** — floor mask, Vastu zones (NE/SE/SW/NW/CENTER),
  door/window hints, north vector.
- **Multi-objective layout optimization** — NSGA-II-style GA producing several
  distinct trade-off layouts (max Vastu / max space / balanced).
- **Vastu knowledge base** — data-driven YAML ruleset (room placement,
  furniture orientation, centre/element rules) scored as a *soft* objective,
  weighted by per-project strictness (soft / balanced / strict).
- **Before/after preview** with a compare slider, per-layout score breakdown,
  furniture-move table, Vastu evaluation, and a written rationale.
- **Reports** — standalone HTML report (embedded images) + optional PDF via
  WeasyPrint.
- **Rendering providers** — `diagram` (offline) and `replicate` (cloud) behind a
  single interface; LLM rationale providers `template` / `openai` / `ollama`.
- **Deployment** — Docker Compose (web + worker) or plain `uvicorn` in-process.

## Offline vs. Cloud providers

| Capability | Offline (default) | Optional cloud | Config key |
| --- | --- | --- | --- |
| Furniture detection | Heuristic presets (zero ML deps) | YOLOv8/YOLO-world segmentation | `DETECTION_MODEL` |
| Layout rendering | 2D floor-plan diagram (PIL) | FLUX / SDXL via Replicate | `IMAGE_PROVIDER` |
| Rationale text | Deterministic template engine | OpenAI GPT / Ollama LLM | `LLM_PROVIDER` |
| Background jobs | In-process thread pool | Redis + Celery worker | `JOB_BACKEND` |
| Database | SQLite (local file) | PostgreSQL | `DATABASE_URL` |
| PDF reports | — | WeasyPrint | (auto-detected) |

## Architecture

The pipeline is orchestrated by `app/services/pipeline.py` (`PipelineService`), which
coordinates the following stages. Each stage communicates via the shared domain
contract in `app/domain.py` (`RoomLayout`, `FurnitureItem`, `RoomGeometry`, `Intent`),
so stages can be swapped or upgraded independently.

```
Upload → preprocess (resize, EXIF) →
  1. vision/detector      — YOLO instance segmentation (or heuristic fallback)
  2. geometry/estimation   — floor-mask, Vastu zones (8 compass + center), north vector
  3. scene/intent          — rule-based intent parser (optional LLM override)
  4. constraints           — build problem spec, apply ADD/REMOVE edits
  5. optimizer/engine      — NSGA-II GA: feasibility, functionality, aesthetics,
                              space utilization, Vastu, user-match (Pareto front)
  6. vastu/kb              — YAML rule evaluator (soft objective, weighted by strictness)
  7. evaluation/scoring    — aggregate 0–100 scores
  8. rendering/            — diagram (PIL, always) or Replicate (cloud, optional)
  9. recommendations/      — template rationale (always) or LLM polish (optional)
 10. reports/              — HTML (always) + WeasyPrint PDF (optional)
```

Vastu rules are pure data — each rule carries a `weight`, `confidence` level, and
`source`. Adding a rule requires no code changes; just edit or add a YAML file in
`vastu_rules/`. The optimizer treats Vastu as a *soft* objective that never overrides
feasibility (no overlapping furniture, items stay inside walls) or circulation.

## Quick start (local, no Docker)

```powershell
# 1. Create the environment
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt

# 2. Configure (optional — defaults work offline)
Copy-Item .env.example .env   # then edit as needed

# 3. Initialize the DB (creates data/app.db)
.\.venv\Scripts\python scripts\init_db.py

# 4. Run
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000, register, create a project, upload a room photo,
and run the analysis.

## Tests

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt pytest
.\.venv\Scripts\python -m pytest tests -q
```

End-to-end smoke test (register → upload → pipeline → results → reports):

```powershell
.\.venv\Scripts\python scripts\smoke_test.py
```

## Configuration (`.env`)

| Key | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/app.db` | DB connection (Postgres via compose) |
| `JOB_BACKEND` | `thread` | `thread` (in-process) or `celery` (compose) |
| `IMAGE_PROVIDER` | `diagram` | `diagram` (offline) or `replicate` (cloud) |
| `REPLICATE_API_TOKEN` | – | Token for cloud rendering |
| `LLM_PROVIDER` | `template` | `template` / `openai` / `ollama` |
| `VASTU_DEFAULT_STRICTNESS` | `balanced` | `soft` / `balanced` / `strict` — Vastu objective weight (0.35 / 0.6 / 0.85) |
| `DETECTION_MODEL` | `yolo26n-seg.pt` | Ultralytics model (falls back to heuristic if missing) |
| `STORAGE_BACKEND` | `local` | `local` (filesystem) or `s3` (S3-compatible) |

## Docker Compose

```powershell
docker compose up --build
```

Runs Postgres + Redis + web (`:8000`) + Celery worker. Set
`DATABASE_URL=postgresql+psycopg://app:app@db:5432/appdb` and
`JOB_BACKEND=celery` in `.env`.

## Project layout

```
app/
  api/          FastAPI routers (web pages, project flow, JSON API, deps/auth)
  core/         config, security, logging, exceptions
  db/           SQLAlchemy models + session
  modules/
    vision/       detection (YOLO + heuristic), preprocessing, annotation
    geometry/     room + zone estimation
    scene/        intent parsing (rule-based + optional LLM)
    constraints/  problem spec + user-brief edits
    vastu/        YAML knowledge base + evaluator
    design_rules/ circulation, balance, adjacency scoring
    optimizer/    NSGA-II multi-objective GA
    evaluation/   layout scoring (weighted blend)
    rendering/    diagram (PIL) + Replicate providers
    recommendations/ template + optional LLM rationale
    reports/      HTML + optional PDF reports
  web/          Jinja2 templates + static assets
vastu_rules/    YAML rule files (edit/add rules without code)
workers/        Celery tasks (production job backend)
scripts/        init_db.py, smoke_test.py
tests/          unit tests (vastu, optimizer, markdown, detector, diagram)
```

## Contributing

1. Fork, create a branch, make changes, open a PR.
2. Tests: `python -m pytest tests -q` and `python scripts/smoke_test.py`.
3. Adding Vastu rules: edit a YAML file in `vastu_rules/` — no code changes needed.
4. Keep the system working offline by default; optional cloud providers are lazy-imported.

## Troubleshooting

| Problem | Likely cause | Fix |
| --- | --- | --- |
| "ModuleNotFoundError: No module named 'yaml'" | `pyyaml` not installed | `pip install pyyaml` or reinstall `requirements.txt` |
| Pipeline stuck on "Detecting furniture" | YOLO model missing/unavailable | It auto-falls back to presets; check server logs for warnings |
| Blank floor plan in preview | No room floor visible in photo | Re-upload with the floor clearly visible |
| PDF report fails to download | WeasyPrint not installed | Install `requirements-ai.txt` or use HTML format |
| "CSRF validation failed" | Session expired or cookie blocked | Refresh the page and try again |
| Layout looks wrong/unbalanced | Low detection confidence | Upload clearer photos or set a room type |

## Disclaimer

Vastu guidance is informational and spiritual. Always verify plans with a
qualified Vastu practitioner and a structural engineer before renovation.
