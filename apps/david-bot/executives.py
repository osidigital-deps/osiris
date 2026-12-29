"""The executives David works for, read from DAVID_EXECUTIVES.

DAVID_EXECUTIVES is a JSON list: [{"name": "Asha", "teams_email": "...", "plane_email": "..."}].
plane_email is only needed when it differs from the Teams address.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from mcp_agent import normalize_osiris_email


@dataclass(frozen=True)
class Executive:
    name: str
    teams_email: str
    plane_email: str


def load_executives() -> list[Executive]:
    raw = (os.environ.get("DAVID_EXECUTIVES") or "").strip()
    if not raw:
        return []
    people = []
    for entry in json.loads(raw):
        teams_email = str(entry["teams_email"]).strip().lower()
        plane_email = str(entry.get("plane_email") or normalize_osiris_email(teams_email)).strip().lower()
        people.append(Executive(str(entry["name"]).strip(), teams_email, plane_email))
    return people


def find_executive(teams_email: str) -> Executive | None:
    """Match a verified Teams address. Teams may report either corporate domain, so compare the mapped one too."""
    email = (teams_email or "").strip().lower()
    if not email:
        return None
    for person in load_executives():
        if email == person.teams_email or normalize_osiris_email(email) == person.plane_email:
            return person
    return None


def owner() -> Executive | None:
    """The person who sets David up and whose account the scheduled jobs read with."""
    return find_executive(os.environ.get("DAVID_OWNER_EMAIL") or "")
