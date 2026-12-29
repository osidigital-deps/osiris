"""The people David works for: the executives in DAVID_EXECUTIVES, and anyone in the roadmap chat.

DAVID_EXECUTIVES is a JSON list: [{"name": "Asha", "teams_email": "...", "plane_email": "..."}].
plane_email is only needed when it differs from the Teams address.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from mcp_agent import normalize_osiris_email


@dataclass(frozen=True)
class Person:
    name: str
    teams_email: str
    plane_email: str


def load_executives() -> list[Person]:
    raw = (os.environ.get("DAVID_EXECUTIVES") or "").strip()
    if not raw:
        return []
    people = []
    for entry in json.loads(raw):
        teams_email = str(entry["teams_email"]).strip().lower()
        plane_email = str(entry.get("plane_email") or normalize_osiris_email(teams_email)).strip().lower()
        people.append(Person(str(entry["name"]).strip(), teams_email, plane_email))
    return people


def find_executive(teams_email: str) -> Person | None:
    """Match a verified Teams address. Teams may report either corporate domain, so compare the mapped one too."""
    email = (teams_email or "").strip().lower()
    if not email:
        return None
    mapped = normalize_osiris_email(email)
    for person in load_executives():
        if mapped in (person.plane_email, normalize_osiris_email(person.teams_email)):
            return person
    return None


def chat_member(name: str, teams_email: str) -> Person:
    """Someone in the roadmap chat who isn't on the executive list."""
    email = (teams_email or "").strip().lower()
    return Person(name or "Someone", email, normalize_osiris_email(email))


def owner() -> Person | None:
    """The person who sets David up and whose account the scheduled jobs read with."""
    return find_executive(os.environ.get("DAVID_OWNER_EMAIL") or "")
