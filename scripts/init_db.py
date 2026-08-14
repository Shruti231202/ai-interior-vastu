"""Initialize the database (create tables). Run: python scripts/init_db.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.logging import get_logger
from app.db.session import SessionLocal, init_db
from sqlalchemy import text

log = get_logger(__name__)


def main() -> None:
    init_db()
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    log.info("Database initialized.")


if __name__ == "__main__":
    main()
