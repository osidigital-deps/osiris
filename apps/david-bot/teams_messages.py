"""Sending to Teams: text and cards together, and plain text when Teams refuses the cards."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from replies import tables_as_lists
from teams_auth import send_teams_activity

logger = logging.getLogger("david_bot.teams")


def teams_credentials() -> tuple[str, str, str]:
    app_id, password, tenant = (
        (os.environ.get(f"TEAMS_BOT_{name}") or "").strip() for name in ("APP_ID", "APP_PASSWORD", "TENANT_ID")
    )
    return app_id, password, tenant


def send_message(
    *,
    service_url: str,
    conversation_id: str,
    bot: dict[str, Any],
    text: str = "",
    cards: list[dict[str, Any]] | None = None,
    entities: list[dict[str, Any]] | None = None,
    reply_to_id: str = "",
) -> None:
    """Send one message. Each card is {"content", "text"}, where text is the same card in markdown."""
    message: dict[str, Any] = {"type": "message", "from": bot, "conversation": {"id": conversation_id}}
    if reply_to_id:
        message["replyToId"] = reply_to_id
    if entities:
        message["entities"] = entities

    def send(payload: dict[str, Any]) -> None:
        send_teams_activity(service_url, conversation_id, payload, *teams_credentials(), reply_to_id=reply_to_id)

    def as_text(words: str) -> dict[str, Any]:
        return {**message, "textFormat": "markdown", "text": tables_as_lists(words)}

    if not cards:
        send(as_text(text))
        return
    attachments = [{"contentType": "application/vnd.microsoft.card.adaptive", "content": c["content"]} for c in cards]
    with_cards = {**message, "summary": cards[0]["content"]["fallbackText"][:300], "attachments": attachments}
    if text:
        with_cards.update(textFormat="markdown", text=tables_as_lists(text))
    try:
        send(with_cards)
    except httpx.HTTPStatusError as exc:
        # Only a refusal is sent again: after a timeout or a 5xx the cards may already be in the chat.
        if exc.response.status_code >= 500 or exc.response.status_code == 429:
            raise
        logger.warning("Teams refused the card (%s); sending it as text", exc.response.status_code)
        send(as_text("\n\n".join(part for part in (text, *(c["text"] for c in cards)) if part)))
