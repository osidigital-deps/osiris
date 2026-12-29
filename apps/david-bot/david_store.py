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
SCHEDULES_PK = "__DAVID_SCHEDULES__"
LINKS_PK = "__DAVID_SHEETS__"
LINK_DAYS = 30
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

        items, page = [], {}
        while True:
            found = table.query(KeyConditionExpression=Key("conversation_id").eq(pk), **page)
            items += found.get("Items") or []
            if not found.get("LastEvaluatedKey"):
                break
            page = {"ExclusiveStartKey": found["LastEvaluatedKey"]}
    return [json.loads(item["value"]) for item in items]


def registered_chats() -> list[dict[str, Any]]:
    return _list(CHATS_PK)


def is_registered(conversation_id: str) -> bool:
    return any(chat["conversation_id"] == conversation_id for chat in registered_chats())


def save_plan(conversation_id: str, plan: dict[str, Any]) -> None:
    """Keep a plan until someone says yes: {"id", "ops", "by", "name"}. One per person: their newer draft replaces their older."""
    for other in list_plans(conversation_id):
        if other["by"] == plan["by"] and other["id"] != plan["id"]:
            take_plan(conversation_id, other["id"])
    kept = {**plan, "conversation_id": conversation_id, "drafted": int(time.time())}
    _put(PLANS_PK, f"{conversation_id}|{plan['id']}", kept, PLAN_DAYS)


def list_plans(conversation_id: str) -> list[dict[str, Any]]:
    """The plans waiting in a chat, newest first."""
    oldest = time.time() - PLAN_DAYS * 86400
    found = [p for p in _list(PLANS_PK) if p.get("conversation_id") == conversation_id and p["drafted"] > oldest]
    return sorted(found, key=lambda p: p["drafted"], reverse=True)


def take_plan(conversation_id: str, plan_id: str) -> dict[str, Any] | None:
    """Remove and return a waiting plan, so it can only ever be saved once."""
    return _take(PLANS_PK, f"{conversation_id}|{plan_id}")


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


def save_link(link_id: str, link: dict[str, Any]) -> None:
    """What a file button opens: a finished file, or a ticket sheet with the chat its changes go back to."""
    _put(LINKS_PK, link_id, {**link, "expires": int(time.time()) + LINK_DAYS * 86400}, LINK_DAYS)


def find_link(link_id: str) -> dict[str, Any] | None:
    table = _table()
    if table is None:
        item = _memory.get((LINKS_PK, link_id))
    else:
        from boto3.dynamodb.conditions import Key

        found = table.query(KeyConditionExpression=Key("conversation_id").eq(LINKS_PK) & Key("ts_id").eq(link_id))
        item = next(iter(found.get("Items") or []), None)
    link = json.loads(item["value"]) if item else None
    # DynamoDB can take days to remove expired items.
    return link if link and link["expires"] > time.time() else None


def save_schedule(schedule: dict[str, Any]) -> None:
    _put(SCHEDULES_PK, schedule["id"], schedule)


def list_schedules(conversation_id: str = "") -> list[dict[str, Any]]:
    """Every schedule, or one chat's."""
    return [s for s in _list(SCHEDULES_PK) if not conversation_id or s["conversation_id"] == conversation_id]


def remove_schedule(schedule_id: str) -> None:
    _take(SCHEDULES_PK, schedule_id)


def find_chat(conversation_id: str) -> dict[str, Any] | None:
    return next((chat for chat in registered_chats() if chat["conversation_id"] == conversation_id), None)
