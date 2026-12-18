"""Rolling per-conversation chat context buffer (DynamoDB with in-memory fallback).

Stores recent group chat / channel messages so when a teammate says
'@Max create a ticket for this', Max has the complete surrounding discussion
even if Microsoft Graph RSC history is unavailable or slow.
"""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from typing import Any

logger = logging.getLogger("max_bot.context_store")

_MEM_STORE: dict[str, deque[dict[str, str]]] = defaultdict(lambda: deque(maxlen=40))
_DDB_TABLE = None


def _get_ddb_table():
    global _DDB_TABLE
    table_name = (os.environ.get("CONTEXT_TABLE_NAME") or "").strip()
    if not table_name:
        return None
    if _DDB_TABLE is None:
        try:
            import boto3

            region = (os.environ.get("AWS_REGION") or "ap-south-1").strip()
            _DDB_TABLE = boto3.resource("dynamodb", region_name=region).Table(table_name)
        except Exception as exc:
            logger.warning("DynamoDB context table init failed, using memory: %s", exc)
            return None
    return _DDB_TABLE


def record_message(conversation_id: str, sender: str, text: str, message_id: str = "") -> None:
    """Append one message into the conversation's rolling context buffer."""
    conv = (conversation_id or "").strip()
    clean = (text or "").strip()
    if not conv or not clean:
        return
    now_ms = int(time.time() * 1000)
    entry = {
        "sender": (sender or "User").strip()[:120],
        "text": clean[:2000],
        "timestamp": str(now_ms),
    }
    _MEM_STORE[conv].append(entry)

    table = _get_ddb_table()
    if table is None:
        return
    try:
        ttl_epoch = int(time.time()) + 7 * 24 * 3600
        sort_key = f"{now_ms:015d}#{(message_id or '')[:24]}"
        table.put_item(
            Item={
                "conversation_id": conv,
                "ts_id": sort_key,
                "sender": entry["sender"],
                "text": entry["text"],
                "ttl": ttl_epoch,
            }
        )
    except Exception as exc:
        logger.warning("DynamoDB record_message failed: %s", exc)


def get_recent_messages(conversation_id: str, limit: int = 25) -> list[dict[str, str]]:
    """Return chronological recent messages for this conversation."""
    conv = (conversation_id or "").strip()
    if not conv:
        return []

    table = _get_ddb_table()
    if table is not None:
        try:
            from boto3.dynamodb.conditions import Key

            resp = table.query(
                KeyConditionExpression=Key("conversation_id").eq(conv),
                ScanIndexForward=False,
                Limit=limit,
            )
            items = resp.get("Items") or []
            if items:
                return [
                    {
                        "sender": str(it.get("sender") or "User"),
                        "text": str(it.get("text") or ""),
                        "timestamp": str(it.get("ts_id") or ""),
                    }
                    for it in reversed(items)
                ]
        except Exception as exc:
            logger.warning("DynamoDB get_recent_messages failed, falling back to memory: %s", exc)

    return list(_MEM_STORE.get(conv, []))[-limit:]


def merge_chat_context(
    graph_messages: list[dict[str, str]],
    buffered_messages: list[dict[str, str]],
    quoted_text: str = "",
    limit: int = 30,
) -> list[dict[str, str]]:
    """Combine Microsoft Graph history, rolling buffer, and quoted message text without duplicates."""
    combined: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for source in (graph_messages, buffered_messages):
        for msg in source:
            sender = str(msg.get("sender") or "Team Member").strip()
            text = str(msg.get("text") or "").strip()
            if not text:
                continue
            key = (sender.lower(), text[:160].lower())
            if key in seen:
                continue
            seen.add(key)
            combined.append({"sender": sender, "text": text})

    if quoted_text.strip():
        q_key = ("quoted", quoted_text[:160].lower())
        if q_key not in seen:
            combined.append({"sender": "Quoted message", "text": quoted_text.strip()})

    return combined[-limit:]
