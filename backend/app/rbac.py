"""RBAC + city/station data scope, as FastAPI dependencies.

Roles (contract task 5/5):
- recruiter （招聘专员）: own station(s) only
- station_manager （站长）: own station only
- operator （运营）: own city (all its stations)
- admin （管理员）: everything
- auditor （审计员）: read-only, audit log + masked data only — NO detokenize

MVP auth: static demo Bearer tokens (one per role) mapped to StaffUser
rows seeded by scripts/generate_data.py. Production replaces
`get_current_user` with the real JWT/OIDC verifier — the dependency
signatures (require_role / require_scope) stay the same.

Every denial is written to the audit log (action=auth_denied) by the
dependency itself, so criteria 3/6 are audited even when the request
never reaches the handler.
"""
from __future__ import annotations

import os
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .audit import write_audit
from .database import get_db
from .models import StaffUser

ROLES = ("recruiter", "station_manager", "operator", "admin", "auditor")

# Demo tokens (MVP only — see module docstring). One token per role so
# every role's scope can be exercised by tests and by the demo UI.
DEMO_TOKENS: dict[str, dict] = {
    "demo-recruiter": {
        "username": "recruiter-cd",
        "role": "recruiter",
        "cities": ["成都"],
        "stations": ["ST-001", "ST-002"],
    },
    "demo-station-manager": {
        "username": "manager-cd-001",
        "role": "station_manager",
        "cities": ["成都"],
        "stations": ["ST-001"],
    },
    "demo-operator": {
        "username": "operator-cd",
        "role": "operator",
        "cities": ["成都"],
        "stations": [],
    },
    "demo-admin": {
        "username": "admin",
        "role": "admin",
        "cities": [],
        "stations": [],
    },
    "demo-auditor": {
        "username": "auditor",
        "role": "auditor",
        "cities": [],
        "stations": [],
    },
}

# Staff auth can be a single shared demo token via env (back-compat with
# the task 4 MVP's STAFF_TOKEN), but role-scoped tokens above are the
# primary mechanism for this task.
STAFF_TOKEN = os.environ.get("STAFF_TOKEN") or "demo-staff-token"


class CurrentUser:
    def __init__(self, username: str, role: str, cities: list, stations: list):
        self.username = username
        self.role = role
        self.scope_cities = cities
        self.scope_stations = stations

    def can_access(self, city: str | None, station_id: str | None) -> bool:
        """City/station scope check. Empty scope list = all (admin/auditor)."""
        if self.role in ("admin", "auditor"):
            return True
        if self.role == "operator":
            return city is not None and city in self.scope_cities
        # recruiter / station_manager: station-scoped
        if station_id is not None:
            return station_id in self.scope_stations
        if city is not None:
            return city in self.scope_cities
        return False


def _deny(db: Session, user: CurrentUser | None, reason: str) -> None:
    if user is not None:
        write_audit(
            db,
            actor=user.username,
            role=user.role,
            action="auth_denied",
            resource_type="access",
            detail={"reason": reason},
        )
        db.commit()


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="unauthorized")
    token = authorization.removeprefix("Bearer ").strip()
    demo = DEMO_TOKENS.get(token)
    if demo is not None:
        return CurrentUser(
            demo["username"], demo["role"], demo["cities"], demo["stations"]
        )
    if token == STAFF_TOKEN:
        # Back-compat shared token = admin scope.
        return CurrentUser("admin", "admin", [], [])
    # Fall back to the staff_users table (seeded demo accounts).
    row = db.query(StaffUser).filter(StaffUser.token == token).first()
    if row is None:
        raise HTTPException(status_code=401, detail="unauthorized")
    return CurrentUser(row.username, row.role, row.scope_cities, row.scope_stations)


def require_role(*roles: str):
    def _dep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CurrentUser:
        if user.role not in roles:
            _deny(db, user, f"role {user.role} not in {list(roles)}")
            raise HTTPException(status_code=403, detail="forbidden: role not allowed")
        return user

    return _dep


def require_scope(city: str | None = None, station_id: str | None = None):
    """Dependency factory: deny when the current user is outside the
    requested city/station scope. Call with concrete values from the
    handler's path/query params via a closure in the router."""

    def _dep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CurrentUser:
        if not user.can_access(city, station_id):
            _deny(
                db,
                user,
                f"out of scope: city={city} station={station_id}",
            )
            raise HTTPException(
                status_code=403, detail="forbidden: outside data scope"
            )
        return user

    return _dep


def check_scope_or_403(
    db: Session, user: CurrentUser, city: str | None, station_id: str | None
) -> None:
    """Imperative version for handlers that resolve the candidate first
    and only then know its city/station."""
    if not user.can_access(city, station_id):
        _deny(db, user, f"out of scope: city={city} station={station_id}")
        raise HTTPException(status_code=403, detail="forbidden: outside data scope")
