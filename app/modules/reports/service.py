"""Report generation: Jinja HTML (always) + WeasyPrint PDF (optional)."""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings
from app.core.logging import get_logger
from app.services.storage import get_storage, new_relative_path

log = get_logger(__name__)

_TEMPLATES = Path(__file__).resolve().parent.parent.parent / "web" / "templates"


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    from app.web.markdown import markdown_to_html

    env.filters["markdown"] = markdown_to_html
    return env


def generate_html_report(context: dict) -> str:
    template = _env().get_template("report.html")
    return template.render(**context)


def save_report(context: dict) -> dict[str, str]:
    """Render + persist HTML and (if possible) PDF. Returns paths."""
    html = generate_html_report(context)
    rel_html = new_relative_path("reports", ".html")
    get_storage().save_bytes(rel_html, html.encode("utf-8"))

    rel_pdf = ""
    try:
        from weasyprint import HTML  # lazy optional

        pdf_bytes = HTML(string=html, base_url=str(settings.DATA_DIR)).write_pdf()
        rel_pdf = new_relative_path("reports", ".pdf")
        get_storage().save_bytes(rel_pdf, pdf_bytes)
    except Exception as exc:  # noqa: BLE001
        log.info("PDF report skipped: %s", exc)
    return {"html": rel_html, "pdf": rel_pdf}
