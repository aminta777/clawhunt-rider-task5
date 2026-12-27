"""Synthetic data generator for the ClawHunt task 5/5 MVP (problem 1804).

Seeds ONLY synthetic data: fake names from a fixed pool, generated
13x/15x/18x/19x phone numbers (fixed seed — not real numbers), valid-
checksum fake ID numbers, Luhn-valid fake bank cards. Real values are
encrypted into the vault at seed time (field-level AES-256-GCM via the
same FileKMS the API uses, ./data/kms-keys.json); the candidates table
holds tokens only.

Usage:
    python scripts/generate_data.py [--count N] [--db DATABASE_URL]
                                    [--reset | --append] [--seed 42]
- --count N : number of candidates to create (default 40).
- --db URL  : SQLAlchemy URL (default: DATABASE_URL env, else
  sqlite:///./data/app.db).
- Deterministic (seed 42): re-runs reproduce the same dataset.

Seeded rows: 12 stations / 5 cities, 6 staff users (one per role +
one extra recruiter in 重庆 for scope tests), N candidates (mixed
statuses incl. rejected >90d old, minors >24h old, transcripts >30d
old so the retention job has something to do), consents, a few rights
requests, and starter audit entries.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(_ROOT), str(_ROOT / "backend"), str(_ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend.app.deps import get_vault  # noqa: E402
from backend.app.models import (  # noqa: E402
    AuditLog,
    Base,
    Candidate,
    Consent,
    RightsRequest,
    StaffUser,
    Station,
    Transcript,
    VaultItem,
)
from backend.app.rbac import DEMO_TOKENS  # noqa: E402
from backend.app.vault import mask_value  # noqa: E402
from generate_redaction_samples import (  # noqa: E402
    _fake_address,
    _fake_name,
    _fake_phone,
)
from sqlalchemy import create_engine, delete  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

DEFAULT_DB_URL = "sqlite:///./data/app.db"
DEFAULT_COUNT = 40
DEFAULT_SEED = 42

CITIES = {
    "成都": ["ST-001", "ST-002", "ST-003"],
    "重庆": ["ST-004", "ST-005", "ST-006"],
    "武汉": ["ST-007", "ST-008", "ST-009"],
    "西安": ["ST-010", "ST-011"],
    "郑州": ["ST-012"],
}
STATION_NAMES = {
    "ST-001": "成都武侯站", "ST-002": "成都锦江站", "ST-003": "成都双流站",
    "ST-004": "重庆渝北站", "ST-005": "重庆江北站", "ST-006": "重庆沙坪坝站",
    "ST-007": "武汉江汉站", "ST-008": "武汉武昌站", "ST-009": "武汉洪山站",
    "ST-010": "西安雁塔站", "ST-011": "西安未央站", "ST-012": "郑州金水站",
}
STATUS_WEIGHTS = [
    ("new", 0.08), ("collecting", 0.12), ("complete", 0.20),
    ("booked", 0.15), ("interviewed", 0.12), ("hired", 0.10),
    ("rejected", 0.15), ("handoff", 0.08),
]


def _pick_weighted(rng, items):
    total = sum(w for _, w in items)
    roll = rng.random() * total
    acc = 0.0
    for value, weight in items:
        acc += weight
        if roll <= acc:
            return value
    return items[-1][0]


def _new_id(rng):
    return str(uuid.UUID(int=rng.getrandbits(128)))


def seed(session, count=DEFAULT_COUNT, seed=DEFAULT_SEED):
    """Seed stations, staff, candidates (+ vault items, consents,
    transcripts, rights requests). Does NOT commit — the caller owns the
    transaction. Returns a summary dict."""
    rng = random.Random(seed)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    vault = get_vault()

    # Stations.
    for city, station_ids in CITIES.items():
        for sid in station_ids:
            session.add(Station(id=sid, name=STATION_NAMES[sid], city=city,
                                open_quota=rng.randint(5, 40)))
    session.flush()

    # Staff users (demo tokens from rbac.DEMO_TOKENS + one extra recruiter
    # in 重庆 so scope tests have a second city).
    for token, info in DEMO_TOKENS.items():
        session.add(StaffUser(
            username=info["username"], role=info["role"],
            scope_cities=info["cities"], scope_stations=info["stations"],
            token=token,
        ))
    session.add(StaffUser(
        username="recruiter-cq", role="recruiter",
        scope_cities=["重庆"], scope_stations=["ST-004"],
        token="demo-recruiter-cq",
    ))
    session.flush()

    n_candidates = 0
    n_vault = 0
    n_transcripts = 0
    for i in range(count):
        city = rng.choice(list(CITIES))
        station_id = rng.choice(CITIES[city])
        status = _pick_weighted(rng, STATUS_WEIGHTS)
        # A few rows are deliberately old so retention has work to do:
        # candidates 0-2 rejected >90d ago, 3-4 minors >24h ago.
        if i < 3:
            status = "rejected"
            created_at = now - timedelta(days=rng.randint(95, 120))
        elif i < 5:
            created_at = now - timedelta(days=rng.randint(2, 5))
        else:
            created_at = now - timedelta(days=rng.randint(0, 25))
        updated_at = created_at + timedelta(hours=rng.randint(1, 48))
        if updated_at > now:
            updated_at = now
        is_minor = i in (3, 4)  # two minors, both >24h old
        name = _fake_name(rng)
        phone = _fake_phone(rng)
        cand = Candidate(
            id=_new_id(rng),
            birth_ym=f"{rng.randint(1995, 2005)}-{rng.randint(1, 12):02d}",
            area_text=_fake_address(rng),
            job_type=rng.choice(["fulltime", "parttime", "undecided"]),
            has_ebike=rng.choice([True, False, None]),
            start_text=rng.choice(["随时", "下周", "下个月"]),
            experience_text=rng.choice(["有外卖经验", "无经验", "有快递经验"]),
            health_cert=rng.choice(["none", "holding", "processing", "unknown"]),
            source_channel=rng.choice(["微信", "抖音", "百度", "线下", "转介绍"]),
            station_id=station_id,
            city=city,
            status=status,
            is_minor=is_minor,
            consent_version="v1.2",
            consent_at=created_at,
            retention_until=(
                updated_at + timedelta(days=90) if status == "rejected" else None
            ),
            created_at=created_at,
            updated_at=updated_at,
        )
        session.add(cand)
        session.flush()  # need cand.id for the vault FK
        for field_type, value in (("name", name), ("phone", phone)):
            token, ciphertext_b64, version = vault.tokenize(field_type, value)
            session.add(VaultItem(
                token=token, field_type=field_type,
                ciphertext_b64=ciphertext_b64,
                masked=mask_value(field_type, value),
                key_version=version, candidate_id=cand.id,
                created_at=created_at,
            ))
            n_vault += 1
            if field_type == "name":
                cand.name_token = token
            else:
                cand.phone_token = token
        session.add(Consent(
            candidate_id=cand.id, version="v1.2",
            channel=rng.choice(["扫码", "电话", "线下", "h5"]),
            granted_at=created_at,
        ))
        # Transcripts (redacted text only): some >30d old.
        for j in range(rng.randint(0, 2)):
            tr_created = created_at + timedelta(hours=j + 1)
            if i < 2:
                tr_created = now - timedelta(days=rng.randint(31, 40))
            session.add(Transcript(
                candidate_id=cand.id,
                session_id=f"sess-{i:03d}-{j}",
                text_redacted=(
                    "〔姓名_1〕想应聘骑手，电话是〔手机号_1〕，"
                    "住在〔地址_1〕，有电动车。"
                ),
                created_at=tr_created,
            ))
            n_transcripts += 1
        n_candidates += 1

    # A couple of rights requests (one pending, one overdue).
    cand_ids = [c.id for c in session.query(Candidate.id).limit(2).all()]
    if cand_ids:
        session.add(RightsRequest(
            candidate_id=cand_ids[0], request_type="export", status="pending",
            channel="h5", created_at=now - timedelta(days=2),
            due_at=now + timedelta(days=28),
        ))
        session.add(RightsRequest(
            candidate_id=cand_ids[1], request_type="view", status="pending",
            channel="电话", created_at=now - timedelta(days=35),
            due_at=now - timedelta(days=5),
        ))
    # Starter audit entries so the hash chain is non-empty from the start.
    from backend.app.audit import write_audit

    write_audit(
        session, actor="seed-job", role="system", action="create",
        resource_type="seed",
        detail={"candidates": n_candidates, "vault_items": n_vault,
                "transcripts": n_transcripts},
        created_at=now,
    )
    write_audit(
        session, actor="seed-job", role="system", action="tokenize",
        resource_type="vault_item",
        detail={"field_type": "name", "seeded": n_candidates},
        created_at=now,
    )
    session.flush()
    return {
        "candidates": n_candidates,
        "vault_items": n_vault,
        "transcripts": n_transcripts,
        "stations": sum(len(v) for v in CITIES.values()),
        "staff_users": len(DEMO_TOKENS) + 1,
    }


def clear_tables(session):
    for model in (AuditLog, Transcript, RightsRequest, Consent,
                  VaultItem, Candidate, StaffUser, Station):
        session.execute(delete(model))
    session.flush()


def resolve_db_url(cli_db):
    if cli_db:
        return cli_db
    return os.environ.get("DATABASE_URL") or DEFAULT_DB_URL


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Seed synthetic (non-PII) data for the ClawHunt task 5/5 "
        "MVP. Candidate names/phones are encrypted into the vault at seed "
        "time; the candidates table holds tokens only.")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT)
    parser.add_argument("--db", default=None)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args(argv)

    db_url = resolve_db_url(args.db)
    if db_url.startswith("sqlite:///"):
        parent = os.path.dirname(os.path.abspath(db_url[len("sqlite:///"):]))
        os.makedirs(parent, exist_ok=True)

    engine = create_engine(db_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        if not args.append:
            clear_tables(session)
            session.commit()
            print("tables cleared")
        summary = seed(session, count=args.count, seed=args.seed)
        session.commit()
    print(f"database      : {db_url}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps({"ok": True, **summary}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
