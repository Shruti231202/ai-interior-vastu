# Project History

This file tracks notable changes, decisions, and context for the **AI Interior
Design & Vastu Optimization System** ("Vastu AI Studio"). Refer to it whenever
you need to understand what was done to the project and why.

---

## 2026-08-14 — Background-failure visibility, rendering fixes, and security hardening

### Summary
Fixed a critical reliability gap where background pipeline crashes left projects
stuck at "running" with no error shown to the user. Also fixed several rendering
and UI bugs, and hardened security (path-traversal handling, cookie flags, JSON API).

### Changes

| File | Action | Detail |
| --- | --- | --- |
| `app/services/pipeline.py` | **Modified** | Wrapped `_run` body in try/except: any exception now logs a full traceback and persists `status="failed"` + `error_message` to the project row in the DB. Previously the project stayed stuck at the last stage (e.g. "render", 75%) with an empty error — the user polled forever seeing "Working…". |
| `app/api/project_routes.py` | **Modified** | `process_partial` now surfaces `JobState.error` as a defense-in-depth fallback when `project.error_message` is empty. |
| `app/api/project_routes.py` | **Modified** | `serve_file` catches `ValueError` from storage path-traversal checks and returns a 404 instead of a 500. |
| `app/api/json_api.py` | **Modified** | `api_job_status` now includes `error` field from the JobState in the JSON response. |
| `app/schemas/project.py` | **Modified** | Added `error: str = ""` field to `JobOut` schema. |
| `app/modules/rendering/service.py` | **Modified** | Removed dead-code branch (`if IMAGE_PROVIDER == "replicate"` in the diagram-only path). Simplified control flow. |
| `app/services/pipeline.py` | **Modified** | `_persist_layout` now passes the source image path to `render_layout` so the Replicate provider can use the original photo for controlnet-style photoreal rendering. |
| `app/web/templates/results.html` | **Modified** | Fixed Vastu badge class mapping: statuses are `compliant`/`partial`/`violation`, not `ok`/`warn`/`fail`. Every rule was incorrectly shown as a red "fail" badge. |
| `app/web/templates/report.html` | **Modified** | Fixed Vastu status CSS class mapping so compliant/partial/violation map to the `.ok`/`.warn`/`.fail` CSS classes (was using raw status names as class names, which had no CSS rules). |
| `app/api/deps.py` | **Modified** | Cookies (`SESSION_KEY`, `CSRF_KEY`) now set `secure=True` when `ENVIRONMENT=production`. Previously `secure=False` was hardcoded. |

### Context
The background job runs on a thread pool (`JOB_BACKEND=thread`) or Celery. Any
exception in the pipeline previously escaped the DB transaction, leaving the
project row in a non-terminal state. The in-memory `JobState.error` was set by
`jobs.py` but never written to the database, so neither the web UI nor the JSON
API could surface it. The fix persists the failure to the DB and adds a
secondary check in `process_partial`.

### How image output (rearranged furniture) is generated
The system already generates a rearranged-furniture image end-to-end:

1. **Optimizer** (`app/modules/optimizer/engine.py`) — NSGA-II GA repositions
   movable furniture across 5 objectives: feasibility (no overlaps),
   functionality (corridors + adjacency), aesthetics (balance + clutter),
   space utilization, and **Vastu compliance** (weighted by strictness).
2. **Renderer** (`app/modules/rendering/`) — `render_layout` dispatches to the
   configured `IMAGE_PROVIDER`. With the default `diagram` provider it always
   produces a 2D annotated floor plan (PIL, offline, free). With
   `IMAGE_PROVIDER=replicate` + `REPLICATE_API_TOKEN` it calls FLUX/SDXL via
   Replicate, now passing the source photo as image conditioning for a
   photoreal result. If the cloud render fails it auto-falls back to the diagram.
3. **Results page** (`results.html`) shows a before/after slider with the
   original photo and the optimized layout image, plus a furniture-move table.

---

## 2026-08-14 — Initial documentation & GitHub preparation (v0.1.0)

### Summary
First structured pass to make the repository ready for GitHub publication and
onboarding. No source code logic was changed; all edits were to
documentation, configuration hygiene, and CI scaffolding.

### Changes

| File | Action | Detail |
| --- | --- | --- |
| `requirements.txt` | **Modified** | Added `pyyaml>=6.0` (explicit dependency for the Vastu YAML knowledge base; was only available transitively via `uvicorn[standard]`) |
| `.gitignore` | **Modified** | Added `desktop.ini` (Windows folder metadata that should not be committed) |
| `.dockerignore` | **Modified** | Added `desktop.ini` for build-context cleanliness |
| `README.md` | **Modified** | Added "Offline vs. Cloud providers" matrix, "Architecture" pipeline diagram, config-table entries (`STORAGE_BACKEND`, Vastu weight values), "Contributing" section, "Troubleshooting" table; updated project-layout test list |
| `scripts/init_db.py` | **Modified** | Fixed SQLAlchemy 2.0 raw-SQL error: wrapped `"SELECT 1"` in `text()` |
| `LICENSE` | **Created** | MIT license |
| `history.md` | **Created** | This file |
| `.github/workflows/ci.yml` | **Created** | GitHub Actions CI: install deps, init DB, run pytest |

### Project structure at this point

```
ai-interior-vastu/
  app/
    api/           FastAPI routers (web, project, JSON API, deps)
    core/          config, security, logging, exceptions
    db/            SQLAlchemy models, session, types, base
    modules/       vision, geometry, scene, constraints, vastu,
                   design_rules, optimizer, evaluation, rendering,
                   recommendations, reports
    services/      pipeline, jobs, storage, llm
    schemas/       Pydantic request/response models
    web/           Jinja2 templates + static CSS/JS
    __init__.py, main.py, domain.py
  vastu_rules/     YAML rule files (room placement, orientation, center)
  workers/         Celery app + task wrappers
  scripts/         init_db.py, smoke_test.py
  tests/           Unit tests (vastu, optimizer, markdown, detector, diagram)
  requirements.txt     Core runtime deps
  requirements-ai.txt  Optional AI/cloud deps
  Dockerfile, worker.Dockerfile, docker-compose.yml
  pyproject.toml
  .env.example
  .gitignore, .dockerignore
  README.md, history.md, LICENSE
  .github/workflows/ci.yml
```

### Known limitations (as of v0.1.0)
- Room geometry estimation is heuristic (floor-mask + contour); monocular depth
  and homography refinement are planned future improvements.
- Furniture detection on CPU without a YOLO model uses hardcoded room-type
  presets; photoreal rendering requires a Replicate API token.
- PDF reports require `weasyprint` (in `requirements-ai.txt`); HTML reports
  work without it.
- The `app/modules/__init__.py` file is absent (namespace package); this works
  under Python 3 but is non-standard.

### How to run locally

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python scripts/init_db.py
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 to use the app. See `README.md` for full details.

---

## How to add a new entry

When making a significant change, add a new section above this one following
this template:

```markdown
## YYYY-MM-DD — Brief description

### Summary
One-line description of what changed.

### Changes
| File | Action | Detail |

### Context
Any background, rationale, or links to issues.
```
