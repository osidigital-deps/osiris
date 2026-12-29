"""What David remembers besides recent messages: his group chat, plans waiting for a yes,
people's preferences, facts he was asked to keep, and jobs already done.

Uses the same DynamoDB table as context_store (conversation_id + ts_id). Without CONTEXT_TABLE_NAME it keeps
everything in memory, for tests and local runs. Unlike chat history, a storage error here is raised: losing a plan
or repeating a job must not pass silently.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

CHATS_PK = "__DAVID_CHATS__"
PLANS_PK = "__DAVID_PLANS__"
CLAIMS_PK = "__DAVID_CLAIMS__"
FACTS_PK = "__DAVID_FACTS__"
PLAN_DAYS = 3
CLAIM_DAYS = 3

_memory: dict[tuple[str, str], dict[str, Any]] = {}


def _table():
    name = (os.environ.get("CONTEXT_TABLE_NAME") or "").strip()
    if not name:
        return None
    import boto3

    return boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION") or "ap-south-1").Table(name)


def _put(pk: str, sk: str, value: dict[str, Any], ttl_days: int | None = None) -> None:
    item: dict[str, Any] = {"conversation_id": pk, "ts_id": sk, "value": json.dumps(value)}
    if ttl_days:
        item["ttl"] = int(time.time()) + ttl_days * 86400
    table = _table()
    if table is None:
        _memory[(pk, sk)] = item
    else:
        table.put_item(Item=item)


def _take(pk: str, sk: str) -> dict[str, Any] | None:
    """Remove and return an item, so only one caller can ever act on it."""
    table = _table()
    if table is None:
        item = _memory.pop((pk, sk), None)
    else:
        item = table.delete_item(Key={"conversation_id": pk, "ts_id": sk}, ReturnValues="ALL_OLD").get("Attributes")
    # DynamoDB can take days to remove expired items.
    if not item or int(item.get("ttl") or time.time() + 1) < time.time():
        return None
    return json.loads(item["value"])


def register_chat(chat: dict[str, Any]) -> None:
    _put(CHATS_PK, chat["conversation_id"], chat)


def unregister_chat(conversation_id: str) -> None:
    _take(CHATS_PK, conversation_id)


def _list(pk: str) -> list[dict[str, Any]]:
    table = _table()
    if table is None:
        items = [item for (item_pk, _), item in _memory.items() if item_pk == pk]
    else:
        from boto3.dynamodb.conditions import Key

        items = table.query(KeyConditionExpression=Key("conversation_id").eq(pk)).get("Items") or []
    return [json.loads(item["value"]) for item in items]


def registered_chats() -> list[dict[str, Any]]:
    return _list(CHATS_PK)


def is_registered(conversation_id: str) -> bool:
    return any(chat["conversation_id"] == conversation_id for chat in registered_chats())


def save_plan(conversation_id: str, plan: dict[str, Any]) -> None:
    """One plan per chat: a newer draft replaces the older one."""
    _put(PLANS_PK, conversation_id, plan, PLAN_DAYS)


def take_plan(conversation_id: str, plan_id: str = "") -> dict[str, Any] | None:
    """Remove and return the waiting plan. With `plan_id`, only if it is still that one."""
    plan = _take(PLANS_PK, conversation_id)
    if plan and plan_id and plan["id"] != plan_id:
        save_plan(conversation_id, plan)
        return None
    return plan


def claim(key: str) -> bool:
    """True the first time a job or message is seen. Lambda may deliver the same event more than once."""
    table = _table()
    if table is None:
        if (CLAIMS_PK, key) in _memory:
            return False
        _put(CLAIMS_PK, key, {}, CLAIM_DAYS)
        return True
    from botocore.exceptions import ClientError

    try:
        table.put_item(
            Item={"conversation_id": CLAIMS_PK, "ts_id": key, "ttl": int(time.time()) + CLAIM_DAYS * 86400},
            ConditionExpression="attribute_not_exists(ts_id)",
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def release(key: str) -> None:
    """Undo a claim whose job failed before it did anything."""
    table = _table()
    if table is None:
        _memory.pop((CLAIMS_PK, key), None)
    else:
        table.delete_item(Key={"conversation_id": CLAIMS_PK, "ts_id": key})


def list_facts() -> list[dict[str, Any]]:
    """Facts the roadmap doesn't hold, such as booking targets: {"id", "title", "text"}. Everyone David answers can see them."""
    return _list(FACTS_PK)


def save_fact(fact_id: str, title: str, text: str) -> None:
    _put(FACTS_PK, fact_id, {"id": fact_id, "title": title, "text": text})


def remove_fact(fact_id: str) -> None:
    _take(FACTS_PK, fact_id)


def _preferences_pk(plane_email: str) -> str:
    return f"__DAVID_PREFERENCES__#{plane_email}"


def list_preferences(plane_email: str) -> list[dict[str, Any]]:
    return _list(_preferences_pk(plane_email))


def save_preference(plane_email: str, record: dict[str, Any]) -> None:
    _put(_preferences_pk(plane_email), record["ts_id"], record)


def remove_preference(plane_email: str, preference_id: str) -> None:
    _take(_preferences_pk(plane_email), preference_id)
