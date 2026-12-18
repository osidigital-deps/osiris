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
_MEM_SUBS: dict[str, dict[str, Any]] = {}
_MEM_WEEKLY_SUBS: dict[str, dict[str, Any]] = {}
_DDB_TABLE = None
SUBSCRIPTIONS_PK = "__DIGEST_SUBSCRIPTIONS__"
WEEKLY_SUBSCRIPTIONS_PK = "__WEEKLY_DIGEST_SUBSCRIPTIONS__"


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


def save_digest_subscription(
    *,
    conversation_id: str,
    service_url: str,
    tenant_id: str,
    bot_id: str,
    bot_name: str = "Max",
    conversation_name: str = "",
    owner_email: str = "",
    project_identifiers: list[str] | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """Persist a Teams chat/channel proactive daily-digest subscription (no TTL)."""
    conv = (conversation_id or "").strip()
    if not conv:
        raise ValueError("conversation_id is required")
    record: dict[str, Any] = {
        "conversation_id": SUBSCRIPTIONS_PK,
        "ts_id": conv,
        "target_conversation_id": conv,
        "service_url": (service_url or "").strip(),
        "tenant_id": (tenant_id or "").strip(),
        "bot_id": (bot_id or "").strip(),
        "bot_name": (bot_name or "Max").strip(),
        "conversation_name": (conversation_name or "").strip(),
        "owner_email": (owner_email or "").strip().lower(),
        "project_identifiers": [p.strip().upper() for p in (project_identifiers or []) if p and p.strip()],
        "enabled": bool(enabled),
        "updated_at": int(time.time()),
    }
    _MEM_SUBS[conv] = record

    table = _get_ddb_table()
    if table is not None:
        try:
            table.put_item(Item=record)
        except Exception as exc:
            logger.warning("DynamoDB save_digest_subscription failed: %s", exc)
    return record


def disable_digest_subscription(conversation_id: str) -> None:
    """Disable scheduled digests for a Teams conversation."""
    conv = (conversation_id or "").strip()
    if not conv:
        return
    if conv in _MEM_SUBS:
        _MEM_SUBS[conv]["enabled"] = False
    table = _get_ddb_table()
    if table is not None:
        try:
            table.delete_item(Key={"conversation_id": SUBSCRIPTIONS_PK, "ts_id": conv})
        except Exception as exc:
            logger.warning("DynamoDB disable_digest_subscription failed: %s", exc)


def list_digest_subscriptions() -> list[dict[str, Any]]:
    """Return all enabled Teams proactive daily-digest subscriptions."""
    table = _get_ddb_table()
    if table is not None:
        try:
            from boto3.dynamodb.conditions import Key

            resp = table.query(KeyConditionExpression=Key("conversation_id").eq(SUBSCRIPTIONS_PK))
            items = resp.get("Items") or []
            return [it for it in items if it.get("enabled", True)]
        except Exception as exc:
            logger.warning("DynamoDB list_digest_subscriptions failed, falling back to memory: %s", exc)
    return [sub for sub in _MEM_SUBS.values() if sub.get("enabled", True)]


def save_weekly_digest_subscription(
    *,
    conversation_id: str,
    service_url: str,
    tenant_id: str,
    bot_id: str,
    bot_name: str = "Max",
    conversation_name: str = "",
    owner_email: str = "",
    greeting: str = "",
    days: int = 7,
    enabled: bool = True,
) -> dict[str, Any]:
    """Persist a Teams chat/channel proactive Presales Weekly Digest subscription (no TTL)."""
    conv = (conversation_id or "").strip()
    if not conv:
        raise ValueError("conversation_id is required")
    record: dict[str, Any] = {
        "conversation_id": WEEKLY_SUBSCRIPTIONS_PK,
        "ts_id": conv,
        "target_conversation_id": conv,
        "service_url": (service_url or "").strip(),
        "tenant_id": (tenant_id or "").strip(),
        "bot_id": (bot_id or "").strip(),
        "bot_name": (bot_name or "Max").strip(),
        "conversation_name": (conversation_name or "").strip(),
        "owner_email": (owner_email or "").strip().lower(),
        "greeting": (greeting or "").strip(),
        "days": max(1, min(int(days or 7), 21)),
        "enabled": bool(enabled),
        "updated_at": int(time.time()),
    }
    _MEM_WEEKLY_SUBS[conv] = record

    table = _get_ddb_table()
    if table is not None:
        try:
            table.put_item(Item=record)
        except Exception as exc:
            logger.warning("DynamoDB save_weekly_digest_subscription failed: %s", exc)
    return record


def disable_weekly_digest_subscription(conversation_id: str) -> None:
    """Disable scheduled Presales Weekly Digests for a Teams conversation."""
    conv = (conversation_id or "").strip()
    if not conv:
        return
    if conv in _MEM_WEEKLY_SUBS:
        _MEM_WEEKLY_SUBS[conv]["enabled"] = False
    table = _get_ddb_table()
    if table is not None:
        try:
            table.delete_item(Key={"conversation_id": WEEKLY_SUBSCRIPTIONS_PK, "ts_id": conv})
        except Exception as exc:
            logger.warning("DynamoDB disable_weekly_digest_subscription failed: %s", exc)


def list_weekly_digest_subscriptions() -> list[dict[str, Any]]:
    """Return all enabled Teams proactive Presales Weekly Digest subscriptions."""
    table = _get_ddb_table()
    if table is not None:
        try:
            from boto3.dynamodb.conditions import Key

            resp = table.query(KeyConditionExpression=Key("conversation_id").eq(WEEKLY_SUBSCRIPTIONS_PK))
            items = resp.get("Items") or []
            return [it for it in items if it.get("enabled", True)]
        except Exception as exc:
            logger.warning("DynamoDB list_weekly_digest_subscriptions failed, falling back to memory: %s", exc)
    return [sub for sub in _MEM_WEEKLY_SUBS.values() if sub.get("enabled", True)]
