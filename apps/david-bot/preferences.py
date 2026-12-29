"""How each person likes David's answers: said once, kept, and used the next time they ask.

A preference belongs to the person, in every chat. It shapes an answer; it never stands in for
asking before a plan is saved.

Brought over from Friday, PRISM's Teams bot (packages/friday-bot in the PRISM repo).
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from david_store import list_preferences, remove_preference, save_preference

logger = logging.getLogger("david_bot.preferences")

MAX_PREFERENCES, MAX_LENGTH = 30, 400

PREFERENCES_TOOL = {
    "name": "my_preferences",
    "description": (
        "What the person asking wants remembered about how you answer them: save, list or remove. Save when they say how they want "
        "an answer from now on ('next time show me status like this', 'always give me a table'). It is kept for them in every chat."
    ),
    "input_schema": {
        "type": "object",
        "required": ["action"],
        "properties": {
            "action": {"type": "string", "enum": ["save", "list", "remove"]},
            "about": {"type": "string", "description": "save: the questions it is for, such as 'status questions' or 'every answer'."},
            "preference": {
                "type": "string",
                "description": "save: what to do, complete enough to follow without this chat. For 'like this', describe the layout: blocks, columns, order, filters. No figures: they are read fresh each time.",
            },
            "id": {"type": "string", "description": "remove: which one. save: the one this replaces, when it changes or contradicts a saved one."},
        },
    },
}


def _shown(record: dict[str, Any]) -> dict[str, str]:
    return {"id": record["ts_id"], "about": record["about"], "preference": record["preference"]}


def _required(request: dict[str, Any], key: str) -> str:
    text = " ".join(str(request.get(key) or "").split())
    if not text or len(text) > MAX_LENGTH:
        raise ValueError(f"{key} must be 1 to {MAX_LENGTH} characters")
    return text


def manage_preferences(request: dict[str, Any], sender_email: str) -> dict[str, Any]:
    """Save, list or remove the sender's own preferences; nobody can reach another person's."""
    person = sender_email.strip().lower()
    if not person:
        raise ValueError("Teams did not say who is asking, so preferences can't be saved or read here. Ask them to try in a 1:1 chat.")
    action, chosen = request.get("action"), str(request.get("id") or "").strip()
    saved = {record["ts_id"]: record for record in list_preferences(person)}
    if chosen and chosen not in saved:
        raise ValueError("This person has no preference with that id; list them first.")
    if action == "remove":
        if not chosen:
            raise ValueError("Say which preference to remove, by id.")
        remove_preference(person, chosen)
        return {"removed": _shown(saved[chosen])}
    if action != "save":
        return {"preferences": [_shown(record) for record in saved.values()]}
    if not chosen and len(saved) >= MAX_PREFERENCES:
        raise ValueError(f"They have {MAX_PREFERENCES} saved, the most there can be. Replace or remove one.")
    record = {
        "ts_id": chosen or uuid.uuid4().hex[:8], "about": _required(request, "about"), "preference": _required(request, "preference"),
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    save_preference(person, record)
    return {"saved": _shown(record)}


def preference_lines(sender_email: str) -> list[str]:
    """The sender's preferences for Claude to follow; none when they can't be read, so the answer still goes out."""
    person = sender_email.strip().lower()
    if not person:
        return []
    try:
        saved = list_preferences(person)
    except Exception as exc:
        logger.warning("Preferences could not be read: %s", exc)
        return []
    if not saved:
        return []
    return ["\nHow the requester likes answers (their saved preferences):", *(f"- [{r['ts_id']}] {r['about']}: {r['preference']}" for r in saved)]
