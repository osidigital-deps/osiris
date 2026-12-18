"""AWS Lambda entrypoint for Max (Microsoft Teams Bot + Token-Authenticated Agent API).

Routes (via Lambda Function URL or API Gateway HTTP API v2):
  - GET  /health    -> Health check
  - POST /agent     -> Token-authenticated direct LLM + Plane MCP invocation (Authorization: Bearer <MAX_LAMBDA_AUTH_TOKEN>)
  - POST /teams/bot -> Microsoft Teams Bot Framework webhook (validates Bot Framework JWT, buffers group chat context,
                       and dispatches async self-invocation so Claude + Plane MCP never hits Teams' 15s timeout)
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import os
import re
from typing import Any

from context_store import get_recent_messages, merge_chat_context, record_message
from mcp_agent import run_max_agent
from teams_auth import (
    TeamsAuthError,
    extract_quoted_context,
    fetch_recent_graph_messages,
    get_teams_member_email,
    send_teams_reply,
    send_typing_indicator,
    strip_html,
    verify_bot_framework_jwt,
)

logger = logging.getLogger("max_bot")
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def _json_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def _header(headers: dict[str, Any], name: str) -> str:
    target = name.lower()
    for k, v in (headers or {}).items():
        if str(k).lower() == target:
            return str(v or "")
    return ""


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded") and isinstance(raw, str):
        raw = base64.b64decode(raw).decode("utf-8", errors="replace")
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _strip_bot_mention(text: str, activity: dict[str, Any]) -> str:
    """Remove <at>Max</at> mentions from incoming Teams message text."""
    cleaned = text or ""
    recipient_id = str((activity.get("recipient") or {}).get("id") or "")
    for entity in activity.get("entities") or []:
        if not isinstance(entity, dict) or entity.get("type") != "mention":
            continue
        mentioned_id = str((entity.get("mentioned") or {}).get("id") or "")
        mention_text = str(entity.get("text") or "")
        if mention_text and (not recipient_id or mentioned_id == recipient_id):
            cleaned = cleaned.replace(mention_text, "")
    cleaned = re.sub(r"<at>.*?</at>", "", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip()


def _bot_was_mentioned(activity: dict[str, Any]) -> bool:
    recipient = activity.get("recipient") or {}
    recipient_id = str(recipient.get("id") or "").lower()
    recipient_name = str(recipient.get("name") or "max").lower()

    for entity in activity.get("entities") or []:
        if not isinstance(entity, dict) or entity.get("type") != "mention":
            continue
        mentioned = entity.get("mentioned") or {}
        if recipient_id and str(mentioned.get("id") or "").lower() == recipient_id:
            return True
        m_name = str(mentioned.get("name") or "").lower()
        if m_name and m_name == recipient_name:
            return True

    raw_text = str(activity.get("text") or "").lower()
    if f"<at>{recipient_name}</at>" in raw_text:
        return True
    return False


def _handle_agent_endpoint(headers: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Token-authenticated direct invocation of Max (Anthropic Claude + Plane MCP)."""
    expected_token = (os.environ.get("MAX_LAMBDA_AUTH_TOKEN") or "").strip()
    if not expected_token:
        return _json_response(503, {"error": "MAX_LAMBDA_AUTH_TOKEN is not configured"})

    auth_header = _header(headers, "authorization")
    provided = ""
    if auth_header.lower().startswith("bearer "):
        provided = auth_header.split(" ", 1)[1].strip()
    elif _header(headers, "x-max-token"):
        provided = _header(headers, "x-max-token").strip()

    if not provided or not hmac.compare_digest(provided, expected_token):
        return _json_response(401, {"error": "Unauthorized"})

    message = str(body.get("message") or body.get("prompt") or "").strip()
    if not message:
        return _json_response(400, {"error": "message is required"})

    chat_history = body.get("chat_history") if isinstance(body.get("chat_history"), list) else []
    try:
        result = run_max_agent(
            user_message=message,
            chat_history=chat_history,
            sender_name=str(body.get("sender_name") or ""),
            sender_email=str(body.get("sender_email") or ""),
            conversation_type=str(body.get("conversation_type") or "api"),
            workspace_slug=str(body.get("workspace_slug") or ""),
        )
    except PermissionError as exc:
        return _json_response(403, {"error": str(exc)})
    return _json_response(200, result)


def _process_teams_activity_async(activity: dict[str, Any]) -> dict[str, Any]:
    """Run inside the async Lambda self-invocation so Teams never times out."""
    app_id = (os.environ.get("TEAMS_BOT_APP_ID") or "").strip()
    app_password = (os.environ.get("TEAMS_BOT_APP_PASSWORD") or "").strip()
    tenant_id = (os.environ.get("TEAMS_BOT_TENANT_ID") or "").strip()

    conv = activity.get("conversation") or {}
    conv_id = str(conv.get("id") or "")
    conv_type = str(conv.get("conversationType") or "personal")
    sender_obj = activity.get("from") or {}
    sender_name = str(sender_obj.get("name") or "Team Member")
    raw_html_text = str(activity.get("text") or "")
    user_message = strip_html(_strip_bot_mention(raw_html_text, activity)) or strip_html(raw_html_text)

    if not user_message:
        send_teams_reply(
            activity,
            "Hi! Ask me anything about Osiris or say **create a ticket for this** after a group discussion and I will capture the full context into a Plane ticket.",
            app_id,
            app_password,
            tenant_id,
        )
        return {"status": "empty_help_sent"}

    send_typing_indicator(activity, app_id, app_password, tenant_id)

    # Resolve the requester's verified corporate email from Teams Bot Framework
    sender_email = get_teams_member_email(activity, app_id, app_password, tenant_id)

    # Gather full discussion context: Microsoft Graph (RSC) + rolling DynamoDB buffer + quoted reply
    graph_history = fetch_recent_graph_messages(activity, app_id, app_password, tenant_id, limit=25)
    buffered_history = get_recent_messages(conv_id, limit=25)
    quoted_text = extract_quoted_context(activity)
    merged_history = merge_chat_context(graph_history, buffered_history, quoted_text=quoted_text, limit=28)

    # Record current user message in rolling buffer for future follow-ups
    record_message(conv_id, sender_name, user_message, message_id=str(activity.get("id") or ""))

    try:
        result = run_max_agent(
            user_message=user_message,
            chat_history=merged_history,
            sender_name=sender_name,
            sender_email=sender_email,
            conversation_type=conv_type,
        )
        reply_text = result["reply"]
    except PermissionError as exc:
        reply_text = str(exc)
    except Exception as exc:
        logger.exception("Max agent execution failed")
        reply_text = f"Sorry, I hit an error while working on that in Osiris: `{exc}`"

    record_message(conv_id, "Max", reply_text[:1500])
    send_teams_reply(activity, reply_text, app_id, app_password, tenant_id)
    return {"status": "replied"}


def _dispatch_async_teams_worker(activity: dict[str, Any], context: Any) -> bool:
    """Invoke this same Lambda asynchronously (Event) so Teams webhook responds in <300ms."""
    fn_name = getattr(context, "function_name", None) or (os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or "").strip()
    if not fn_name or os.environ.get("MAX_SYNC_TEAMS") == "1":
        return False
    try:
        import boto3

        region = (os.environ.get("AWS_REGION") or "ap-south-1").strip()
        lam = boto3.client("lambda", region_name=region)
        lam.invoke(
            FunctionName=fn_name,
            InvocationType="Event",
            Payload=json.dumps({"_max_async_activity": activity}).encode("utf-8"),
        )
        return True
    except Exception as exc:
        logger.warning("Async Lambda self-invoke failed, running synchronously: %s", exc)
        return False


def _handle_teams_webhook(headers: dict[str, Any], activity: dict[str, Any], context: Any) -> dict[str, Any]:
    app_id = (os.environ.get("TEAMS_BOT_APP_ID") or "").strip()
    app_password = (os.environ.get("TEAMS_BOT_APP_PASSWORD") or "").strip()
    tenant_id = (os.environ.get("TEAMS_BOT_TENANT_ID") or "").strip()

    if not app_id or not app_password:
        return _json_response(503, {"error": "Teams bot credentials are not configured"})

    activity_tenant = str(((activity.get("channelData") or {}).get("tenant") or {}).get("id") or "")
    try:
        verify_bot_framework_jwt(
            auth_header=_header(headers, "authorization"),
            app_id=app_id,
            expected_tenant_id=tenant_id,
            activity_tenant_id=activity_tenant,
        )
    except TeamsAuthError as exc:
        return _json_response(401, {"error": str(exc)})

    act_type = str(activity.get("type") or "").lower()

    if act_type == "conversationupdate":
        recipient_id = str((activity.get("recipient") or {}).get("id") or "")
        added = activity.get("membersAdded") or []
        bot_added = any(str(m.get("id") or "") == recipient_id for m in added if isinstance(m, dict))
        if bot_added:
            try:
                send_teams_reply(
                    activity,
                    "Hi! I'm **Max**, your AI assistant for **Osiris** (Plane). "
                    "In 1:1 chat, message me directly. In group chats or Team channels, mention **@Max** "
                    "(for example: `@Max create a ticket for this and assign it to Srikanth`) and I'll read the discussion context and handle it in Osiris!",
                    app_id,
                    app_password,
                    tenant_id,
                )
            except Exception as exc:
                logger.warning("Welcome message skipped: %s", exc)
        return _json_response(200, {"status": "ok"})

    if act_type != "message":
        return _json_response(200, {"status": "ignored", "type": act_type})

    conv = activity.get("conversation") or {}
    conv_id = str(conv.get("id") or "")
    conv_type = str(conv.get("conversationType") or "personal").lower()
    sender_name = str((activity.get("from") or {}).get("name") or "Team Member")
    raw_text = strip_html(str(activity.get("text") or ""))

    # In group chats / channels: if RSC delivers non-mentioned messages, passively record them into context without replying!
    if conv_type in ("groupchat", "channel") and not _bot_was_mentioned(activity):
        if raw_text:
            record_message(conv_id, sender_name, raw_text, message_id=str(activity.get("id") or ""))
        return _json_response(200, {"status": "context_buffered"})

    # Active request for Max: dispatch async Lambda worker so Teams gets immediate 200 OK
    if _dispatch_async_teams_worker(activity, context):
        return _json_response(200, {"status": "accepted"})

    _process_teams_activity_async(activity)
    return _json_response(200, {"status": "ok"})


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for Function URL, API Gateway v2, and async self-invocation."""
    # 1. Async self-invocation payload
    if isinstance(event, dict) and "_max_async_activity" in event:
        return _process_teams_activity_async(event["_max_async_activity"])

    http = (event.get("requestContext") or {}).get("http") or {}
    method = str(http.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(http.get("path") or event.get("rawPath") or event.get("path") or "/").rstrip("/") or "/"
    headers = event.get("headers") or {}

    if method == "GET" and path in ("/", "/health"):
        return _json_response(
            200,
            {
                "status": "ok",
                "bot": "Max",
                "mcp_mode": "http" if (os.environ.get("PLANE_MCP_URL") or "").strip() else "in-process",
                "workspace": os.environ.get("PLANE_WORKSPACE_SLUG", "de-presales"),
            },
        )

    if method == "POST" and path == "/agent":
        return _handle_agent_endpoint(headers, _parse_body(event))

    if method == "POST" and path in ("/", "/teams/bot", "/api/teams/bot"):
        return _handle_teams_webhook(headers, _parse_body(event), context)

    return _json_response(404, {"error": f"Not found: {method} {path}"})
