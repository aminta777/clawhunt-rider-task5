"""Run one retention pass (criterion 5).

Usage:
    python scripts/retention_run.py [--db DATABASE_URL] [--now ISO]

--now fast-forwards the clock for testing (e.g. --now 2027-04-01T00:00:00).
Without --now the real current time is used. Prints the per-rule counts.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(_ROOT), str(_ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend.app.models import Base  # noqa: E402
from backend.app.retention import run_retention  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=None)
    parser.add_argument("--now", default=None, help="ISO datetime, e.g. 2027-04-01T00:00:00")
    args = parser.parse_args(argv)
    db_url = args.db or os.environ.get("DATABASE_URL") or "sqlite:///./data/app.db"
    now = datetime.fromisoformat(args.now) if args.now else None
    engine = create_engine(db_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        counts = run_retention(session, now=now)
        session.commit()
    print(f"retention run at {now or 'now'}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
