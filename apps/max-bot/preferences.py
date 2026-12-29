"""What people want Max to remember: said once, kept, and used the next time they ask.

A preference belongs to one person (in every chat) or to one group chat (for everyone in it). It shapes an
answer; it never gives anyone access and never stands in for asking before something is deleted.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from context_store import list_preferences, remove_preference, save_preference

logger = logging.getLogger("max_bot.preferences")

MAX_PREFERENCES, MAX_LENGTH = 30, 400

PREFERENCES_TOOL = {
    "name": "my_preferences",
    "description": (
        "What the requester wants remembered: save, list or remove. Save when they say how they want things from now on "
        "('always give me a table', 'keep in your preferences that this group only deals with DE Presales')."
    ),
    "input_schema": {
        "type": "object",
        "required": ["action"],
        "properties": {
            "action": {"type": "string", "enum": ["save", "list", "remove"]},
            "their_words": {
                "type": "string",
                "description": (
                    "save and remove: the words in the CURRENT request that ask for this, copied exactly. If only an earlier "
                    "message or someone else asked for it, don't call this."
                ),
            },
            "scope": {
                "type": "string",
                "enum": ["me", "chat"],
                "description": (
                    "save: 'chat' when it is about this group ('for this group', 'we only...', 'here'), so it applies to everyone "
                    "in this chat and nowhere else; 'me' when it is how the requester likes answers, in every chat."
                ),
            },
            "about": {"type": "string", "description": "save: the questions it is for, such as 'ticket lists' or 'every answer'."},
            "preference": {
                "type": "string",
                "description": (
                    "save: what to do, complete enough to follow without this chat. Name projects with their identifier. For 'like this', "
                    "describe the layout: columns, order, filters. No counts or ticket details: they are read fresh each time."
                ),
            },
            "id": {
                "type": "string",
                "description": "remove: which one. save: the one this replaces, when it changes or contradicts a saved one.",
            },
        },
    },
}


def _owners(sender_email: str, conversation_id: str, conversation_type: str) -> dict[str, str]:
    """Whose preferences this request can reach: the requester's own and, in a group, the group's."""
    owners = {}
    if sender_email.strip():
        owners["me"] = sender_email.strip().lower()
    # A channel thread's id is the channel's plus ";messageid=...": a preference is for the whole channel.
    chat = conversation_id.split(";", 1)[0].strip()
    if chat and conversation_type.strip().lower() in ("groupchat", "channel"):
        owners["chat"] = f"chat:{chat}"
    return owners


def _shown(scope: str, record: dict[str, Any]) -> dict[str, str]:
    shown = {"id": record["ts_id"], "scope": scope, "about": record["about"], "preference": record["preference"]}
    if scope == "chat" and record.get("saved_by"):
        shown["saved_by"] = record["saved_by"]
    return shown


def _required(request: dict[str, Any], key: str) -> str:
    text = " ".join(str(request.get(key) or "").split())
    if not text or len(text) > MAX_LENGTH:
        raise ValueError(f"{key} must be 1 to {MAX_LENGTH} characters")
    return text


def _words(text: Any) -> str:
    return " ".join(re.findall(r"\w+", str(text or "").lower()))


def manage_preferences(
    request: dict[str, Any], *, user_message: str, sender_email: str, conversation_id: str, conversation_type: str, sender_name: str = ""
) -> dict[str, Any]:
    """Save, list or remove the requester's own preferences or this group's; no other person's or chat's can be reached."""
    if request.get("action") in ("save", "remove"):
        # The chat's history is in front of Claude too, so check that the person asking now is the one who wants this.
        quoted = _words(request.get("their_words"))
        if not quoted or quoted not in _words(user_message):
            raise ValueError("The current request doesn't ask for this. Don't save or remove it; just answer the request.")
    owners = _owners(sender_email, conversation_id, conversation_type)
    saved = {scope: {r["ts_id"]: r for r in list_preferences(owner)} for scope, owner in owners.items()}
    action, chosen = request.get("action"), str(request.get("id") or "").strip()
    held_in = next((scope for scope, records in saved.items() if chosen in records), "")
    if chosen and not held_in:
        raise ValueError("There is no preference with that id for this person or chat; list them first.")

    if action == "remove":
        if not chosen:
            raise ValueError("Say which preference to remove, by id.")
        remove_preference(owners[held_in], chosen)
        return {"removed": _shown(held_in, saved[held_in][chosen])}
    if action != "save":
        return {"preferences": [_shown(scope, r) for scope, records in saved.items() for r in records.values()]}

    scope = str(request.get("scope") or held_in or "me")
    if scope == "chat" and "chat" not in owners:
        scope = "me"  # a 1:1 chat has only the requester in it
    if scope not in owners:
        raise ValueError("Teams did not say who is asking, so this can't be saved.")
    if scope != held_in and len(saved[scope]) >= MAX_PREFERENCES:
        raise ValueError(f"There are {MAX_PREFERENCES} saved already, the most there can be. Replace or remove one.")
    record = {
        "ts_id": chosen or uuid.uuid4().hex[:8],
        "about": _required(request, "about"),
        "preference": _required(request, "preference"),
        "saved_by": sender_name.strip()[:120],
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    save_preference(owners[scope], record)
    if held_in and held_in != scope:
        remove_preference(owners[held_in], chosen)
    return {"saved": _shown(scope, record)}


def preference_lines(*, sender_email: str, conversation_id: str, conversation_type: str) -> list[str]:
    """The saved preferences for Claude to follow; none when they can't be read, so the answer still goes out."""
    titles = {"chat": "\nThis group's saved preferences:", "me": "\nThe requester's own saved preferences:"}
    lines: list[str] = []
    for scope, owner in _owners(sender_email, conversation_id, conversation_type).items():
        try:
            records = list_preferences(owner)
        except Exception as exc:
            logger.warning("Preferences could not be read: %s", exc)
            continue
        if records:
            lines += [titles[scope], *(f"- [{r['ts_id']}] {r['about']}: {r['preference']}" for r in records)]
    return lines
