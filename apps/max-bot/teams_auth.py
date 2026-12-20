"""Microsoft Teams Bot Framework JWT verification, reply client, and Graph RSC chat-history fetcher."""

from __future__ import annotations

import logging
import os
import re
import time
from html import unescape
from typing import Any
from urllib.parse import quote, urlparse

import httpx
import jwt
from jwt import PyJWKClient

logger = logging.getLogger("max_bot.teams_auth")

OPENID_METADATA_URL = "https://login.botframework.com/v1/.well-known/openidconfiguration"
BOTFRAMEWORK_SCOPE = "https://api.botframework.com/.default"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
TRUSTED_SERVICE_HOST_SUFFIXES = (
    ".botframework.com",
    ".trafficmanager.net",
    ".teams.microsoft.com",
    ".teams.cloud.microsoft",
)

_jwks_client_cache: dict[str, Any] = {"client": None, "fetched_at": 0.0, "issuers": set()}
_token_cache: dict[str, tuple[str, float]] = {}
_member_email_cache: dict[str, tuple[str, float]] = {}


class TeamsAuthError(Exception):
    """Raised when an incoming Bot Framework JWT fails validation."""


def is_trusted_service_url(service_url: str) -> bool:
    if not service_url:
        return False
    try:
        parsed = urlparse(service_url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host.endswith(suffix) for suffix in TRUSTED_SERVICE_HOST_SUFFIXES)


def _get_jwks_client() -> PyJWKClient:
    now = time.time()
    cached = _jwks_client_cache.get("client")
    if cached is not None and (now - float(_jwks_client_cache.get("fetched_at", 0.0))) < 3600:
        return cached
    resp = httpx.get(OPENID_METADATA_URL, timeout=10.0)
    resp.raise_for_status()
    meta = resp.json()
    jwks_uri = meta["jwks_uri"]
    client = PyJWKClient(jwks_uri)
    _jwks_client_cache["client"] = client
    _jwks_client_cache["fetched_at"] = now
    return client


def verify_bot_framework_jwt(
    auth_header: str,
    app_id: str,
    expected_tenant_id: str = "",
    activity_tenant_id: str = "",
) -> dict[str, Any]:
    """Validate incoming Authorization: Bearer <JWT> from Microsoft Bot Framework."""
    if not auth_header or not auth_header.lower().startswith("bearer "):
        raise TeamsAuthError("Missing Bearer token")
    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        raise TeamsAuthError("Empty Bearer token")

    try:
        jwks_client = _get_jwks_client()
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=app_id,
            options={"verify_iss": False},
        )
    except Exception as exc:
        raise TeamsAuthError(f"Invalid Bot Framework JWT: {exc}") from exc

    issuer = str(claims.get("iss") or "")
    valid_iss_prefixes = (
        "https://api.botframework.com",
        "https://sts.windows.net/",
        "https://login.microsoftonline.com/",
    )
    if not issuer.startswith(valid_iss_prefixes):
        raise TeamsAuthError(f"Untrusted JWT issuer: {issuer}")

    if expected_tenant_id:
        if activity_tenant_id and activity_tenant_id.lower() != expected_tenant_id.lower():
            raise TeamsAuthError("Activity tenant does not match TEAMS_BOT_TENANT_ID")
        token_tid = str(claims.get("tid") or "")
        if token_tid and token_tid.lower() != expected_tenant_id.lower():
            raise TeamsAuthError("Token tenant does not match TEAMS_BOT_TENANT_ID")

    return claims


def acquire_oauth_token(
    app_id: str,
    app_password: str,
    tenant_id: str,
    scope: str = BOTFRAMEWORK_SCOPE,
) -> str:
    """Acquire and cache an Azure AD / Entra v2 client-credentials token."""
    cache_key = f"{tenant_id}:{app_id}:{scope}"
    cached = _token_cache.get(cache_key)
    now = time.time()
    if cached and cached[1] > now + 60:
        return cached[0]

    authority = tenant_id.strip() if tenant_id.strip() else "botframework.com"
    token_url = f"https://login.microsoftonline.com/{authority}/oauth2/v2.0/token"
    resp = httpx.post(
        token_url,
        data={
            "grant_type": "client_credentials",
            "client_id": app_id,
            "client_secret": app_password,
            "scope": scope,
        },
        timeout=15.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    access_token = payload["access_token"]
    expires_in = int(payload.get("expires_in", 3600))
    _token_cache[cache_key] = (access_token, now + expires_in)
    return access_token


def send_teams_activity(
    service_url: str,
    conversation_id: str,
    payload: dict[str, Any],
    app_id: str,
    app_password: str,
    tenant_id: str,
    reply_to_id: str = "",
) -> dict[str, Any]:
    """Post an activity (typing indicator or reply message) back to Microsoft Teams."""
    if not is_trusted_service_url(service_url):
        raise TeamsAuthError(f"Untrusted serviceUrl: {service_url}")

    token = acquire_oauth_token(app_id, app_password, tenant_id, scope=BOTFRAMEWORK_SCOPE)
    base = service_url.rstrip("/")
    if reply_to_id:
        url = f"{base}/v3/conversations/{conversation_id}/activities/{reply_to_id}"
    else:
        url = f"{base}/v3/conversations/{conversation_id}/activities"

    resp = httpx.post(
        url,
        json=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        timeout=20.0,
    )
    if resp.status_code >= 400:
        logger.warning("Teams reply failed (%s): %s", resp.status_code, resp.text[:500])
        resp.raise_for_status()
    return resp.json() if resp.content else {}


def get_teams_member_email(
    activity: dict[str, Any],
    app_id: str,
    app_password: str,
    tenant_id: str,
) -> str:
    """Resolve the verified corporate email of the Teams sender via Bot Framework conversation members API."""
    service_url = str(activity.get("serviceUrl") or "")
    conv_id = str((activity.get("conversation") or {}).get("id") or "")
    sender = activity.get("from") or {}
    member_id = str(sender.get("id") or "")
    aad_id = str(sender.get("aadObjectId") or "")

    direct_email = str(sender.get("email") or sender.get("userPrincipalName") or "").strip().lower()
    if direct_email and "@" in direct_email:
        return direct_email

    if not (service_url and conv_id and member_id and app_id and app_password):
        return ""
    if not is_trusted_service_url(service_url):
        raise TeamsAuthError(f"Untrusted serviceUrl: {service_url}")

    cache_key = f"{tenant_id}:{aad_id or member_id}"
    cached = _member_email_cache.get(cache_key)
    now = time.time()
    if cached and cached[1] > now:
        return cached[0]

    try:
        token = acquire_oauth_token(app_id, app_password, tenant_id, scope=BOTFRAMEWORK_SCOPE)
        url = (
            f"{service_url.rstrip('/')}/v3/conversations/"
            f"{quote(conv_id, safe='')}/members/{quote(member_id, safe='')}"
        )
        resp = httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=10.0)
        resp.raise_for_status()
        data = resp.json()
        email = str(data.get("email") or data.get("userPrincipalName") or "").strip().lower()
        if email:
            _member_email_cache[cache_key] = (email, now + 3600)
        return email
    except Exception as exc:
        logger.warning("Failed to resolve Teams member email for %s: %s", member_id, exc)
        return ""


def send_typing_indicator(activity: dict[str, Any], app_id: str, app_password: str, tenant_id: str) -> None:
    service_url = str(activity.get("serviceUrl") or "")
    conv_id = str((activity.get("conversation") or {}).get("id") or "")
    if not service_url or not conv_id:
        return
    try:
        send_teams_activity(
            service_url=service_url,
            conversation_id=conv_id,
            payload={
                "type": "typing",
                "from": activity.get("recipient"),
                "recipient": activity.get("from"),
                "conversation": activity.get("conversation"),
            },
            app_id=app_id,
            app_password=app_password,
            tenant_id=tenant_id,
        )
    except Exception as exc:
        logger.debug("Typing indicator skipped: %s", exc)


def send_teams_reply(
    activity: dict[str, Any],
    text: str,
    app_id: str,
    app_password: str,
    tenant_id: str,
) -> None:
    service_url = str(activity.get("serviceUrl") or "")
    conv_id = str((activity.get("conversation") or {}).get("id") or "")
    reply_to_id = str(activity.get("id") or "")
    payload = {
        "type": "message",
        "textFormat": "markdown",
        "text": text,
        "from": activity.get("recipient"),
        "recipient": activity.get("from"),
        "conversation": activity.get("conversation"),
        "replyToId": reply_to_id,
    }
    send_teams_activity(
        service_url=service_url,
        conversation_id=conv_id,
        payload=payload,
        app_id=app_id,
        app_password=app_password,
        tenant_id=tenant_id,
        reply_to_id=reply_to_id,
    )


def send_teams_card_reply(
    activity: dict[str, Any],
    card: dict[str, Any],
    summary: str,
    app_id: str,
    app_password: str,
    tenant_id: str,
) -> None:
    """Reply to a Teams message with a full-width colored Adaptive Card."""
    service_url = str(activity.get("serviceUrl") or "")
    conv_id = str((activity.get("conversation") or {}).get("id") or "")
    reply_to_id = str(activity.get("id") or "")
    payload = {
        "type": "message",
        "summary": summary[:300],
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": card,
            }
        ],
        "from": activity.get("recipient"),
        "recipient": activity.get("from"),
        "conversation": activity.get("conversation"),
        "replyToId": reply_to_id,
    }
    send_teams_activity(
        service_url=service_url,
        conversation_id=conv_id,
        payload=payload,
        app_id=app_id,
        app_password=app_password,
        tenant_id=tenant_id,
        reply_to_id=reply_to_id,
    )


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_quoted_context(activity: dict[str, Any]) -> str:
    """Extract quoted reply text if the user replied to a specific message in Teams."""
    quotes: list[str] = []
    for att in activity.get("attachments") or []:
        if not isinstance(att, dict):
            continue
        if att.get("contentType") == "text/html" and isinstance(att.get("content"), str):
            raw = att["content"]
            for match in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", raw, flags=re.I | re.S):
                cleaned = strip_html(match)
                if cleaned:
                    quotes.append(cleaned)
    return "\n---\n".join(quotes)


def fetch_recent_graph_messages(
    activity: dict[str, Any],
    app_id: str,
    app_password: str,
    tenant_id: str,
    limit: int = 25,
) -> list[dict[str, str]]:
    """Fetch recent group chat or channel messages via Microsoft Graph (when RSC permissions are granted).

    Returns chronological list of {"sender": ..., "text": ..., "timestamp": ...}.
    Fails gracefully to [] if RSC / Graph permissions are not yet enabled in the chat.
    """
    if not (app_id and app_password and tenant_id):
        return []
    conv = activity.get("conversation") or {}
    conv_id = str(conv.get("id") or "")
    conv_type = str(conv.get("conversationType") or "").lower()
    channel_data = activity.get("channelData") or {}
    team_id = str((channel_data.get("team") or {}).get("aadGroupId") or (channel_data.get("team") or {}).get("id") or "")
    channel_id = str((channel_data.get("channel") or {}).get("id") or "")

    url = ""
    if conv_type == "channel" and team_id and channel_id:
        url = f"https://graph.microsoft.com/v1.0/teams/{team_id}/channels/{channel_id}/messages?$top={limit}"
    elif conv_id and ("@thread" in conv_id or conv_type in ("groupchat", "personal")):
        base_chat_id = conv_id.split(";")[0]
        url = f"https://graph.microsoft.com/v1.0/chats/{base_chat_id}/messages?$top={limit}"

    if not url:
        return []

    try:
        token = acquire_oauth_token(app_id, app_password, tenant_id, scope=GRAPH_SCOPE)
        resp = httpx.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=10.0,
        )
        if resp.status_code != 200:
            logger.info("Graph message history unavailable (%s) for %s", resp.status_code, conv_type or "chat")
            return []
        items = resp.json().get("value") or []
    except Exception as exc:
        logger.info("Graph message history fetch skipped: %s", exc)
        return []

    messages: list[dict[str, str]] = []
    for item in reversed(items):
        if item.get("messageType") not in ("message", None):
            continue
        body = (item.get("body") or {}).get("content") or ""
        text = strip_html(body)
        if not text:
            continue
        sender_obj = item.get("from") or {}
        user_obj = sender_obj.get("user") or sender_obj.get("application") or {}
        sender = str(user_obj.get("displayName") or "Team Member")
        ts = str(item.get("createdDateTime") or "")
        messages.append({"sender": sender, "text": text[:1500], "timestamp": ts})
    return messages[-limit:]
