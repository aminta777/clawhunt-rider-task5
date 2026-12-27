"""Verify the audit-log hash chain (criterion 4).

Usage:
    python scripts/verify_audit.py [--db DATABASE_URL]

Prints OK + rows checked, or FAILED + the first tampered seq and reason.
Exit code 0 when the chain verifies, 1 when it does not.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(_ROOT), str(_ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend.app.audit import verify_chain  # noqa: E402
from backend.app.models import Base  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=None)
    args = parser.parse_args(argv)
    db_url = args.db or os.environ.get("DATABASE_URL") or "sqlite:///./data/app.db"
    engine = create_engine(db_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        result = verify_chain(session)
    if result["ok"]:
        print(f"OK: hash chain verifies, {result['checked']} rows checked")
        return 0
    print(
        f"FAILED: first tampered row seq={result['first_bad_seq']}: "
        f"{result['reason']} ({result['checked']} rows checked)"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
