"""Strict privacy-gated, read-only Microsoft 365 (Outlook, Teams, Calendar) & OneCRM MCP connector.

Connects to the deployed `osione-mcp-production` server (https://osione-mcp.oneenginehq.com)
using its read-only API key (`M365_MCP_API_KEY`).

SECURITY & PRIVACY INVARIANTS (enforced in code, never solely by LLM prompting):
1. Only read-only tools in `ALLOWED_M365_READ_TOOLS` may ever be exposed or called.
   No email sending, Teams posting, reply, delete, or token-write tools are permitted.
2. Access is permitted ONLY in two strictly checked modes:
   - `mode == "presales_weekly_digest"`: Dedicated executive Presales Weekly Digest pipeline
     that outputs only sanitized, high-level business summaries (never raw private 1:1 chats).
   - `mode == "chat"`: ONLY when `sender_email` belongs to an authorized owner
     (`MAX_M365_OWNER_EMAILS`, default: sdoddi@osius.com, sdoddi@osidigital.com,
     srikanth.cloudarch@gmail.com) AND `conversation_type` is private (`personal`).
3. For ALL other users (in 1:1 or group chats) and for general non-digest questions in
   shared group chats or Team channels, `is_m365_access_allowed(...)` returns False and
   ZERO M365 tools are attached to Claude.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger("max_bot.m365_connector")

DEFAULT_M365_MCP_URL = "https://osione-mcp.oneenginehq.com"
DEFAULT_M365_OWNER_EMAILS = (
    "sdoddi@osius.com",
    "sdoddi@osidigital.com",
    "srikanth.cloudarch@gmail.com",
)
M365_TOOL_PREFIX = "m365__"

# Strict client-side allowlist of read-only tools (paired with server-side readonly API key).
ALLOWED_M365_READ_TOOLS: frozenset[str] = frozenset(
    {
        "m365_token_status",
        "osione_token_status",
        "search_teams_chats",
        "get_teams_messages",
        "list_teams_contacts",
        "get_teams_shared_file",
        "read_teams_file",
        "search_outlook_emails",
        "get_outlook_emails",
        "get_outlook_email",
        "list_mail_folders",
        "get_calendar_events",
        "onecrm_get_opportunities",
        "onecrm_get_opportunity_detail",
        "onecrm_get_opportunity_full_bundle",
        "onecrm_get_accounts",
        "onecrm_get_account_detail",
        "onecrm_get_contacts",
        "onecrm_get_estimates",
        "onecrm_get_proposals",
        "onecrm_get_activities",
        "onecrm_get_opportunity_audit_trail",
    }
)

PRIVATE_CONVERSATION_TYPES = frozenset({"personal", "api_owner_private"})


def get_m365_owner_emails() -> set[str]:
    """Return the normalized set of emails allowed to query Srikanth's M365 connector directly."""
    raw = (os.environ.get("MAX_M365_OWNER_EMAILS") or "").strip()
    if raw:
        return {e.strip().lower() for e in raw.split(",") if e.strip()}
    return set(DEFAULT_M365_OWNER_EMAILS)


def is_m365_owner(sender_email: str) -> bool:
    """Return True only if sender_email (raw or mapped) is one of the configured M365 owners."""
    clean = (sender_email or "").strip().lower()
    if not clean or "@" not in clean:
        return False
    owners = get_m365_owner_emails()
    if clean in owners:
        return True
    # Also check mapped email (e.g. sdoddi@osius.com -> srikanth.cloudarch@gmail.com)
    try:
        from mcp_agent import normalize_osiris_email

        mapped = normalize_osiris_email(clean)
        if mapped and mapped in owners:
            return True
    except Exception:
        pass
    return False


def is_m365_access_allowed(
    *,
    sender_email: str = "",
    conversation_type: str = "",
    mode: str = "chat",
) -> bool:
    """Hard code-enforced privacy gate for Outlook / Teams / Calendar / OneCRM connector."""
    clean_mode = (mode or "chat").strip().lower()
    if clean_mode == "presales_weekly_digest":
        return True

    if clean_mode == "chat":
        conv = (conversation_type or "").strip().lower()
        return conv in PRIVATE_CONVERSATION_TYPES and is_m365_owner(sender_email)

    return False


def get_m365_config() -> tuple[str, str]:
    """Return (base_url, readonly_api_key) for the deployed M365 / OneCRM MCP server."""
    raw_url = (os.environ.get("M365_MCP_URL") or "").strip()
    api_key = (os.environ.get("M365_MCP_API_KEY") or "").strip()
    if not raw_url and api_key:
        raw_url = DEFAULT_M365_MCP_URL
    base = raw_url.rstrip("/")
    if base.endswith("/mcp"):
        base = base[:-4]
    return base, api_key


def is_m365_configured() -> bool:
    base, api_key = get_m365_config()
    return bool(base and api_key)


class M365ConnectorClient:
    """Read-only HTTP client for the deployed osione-mcp-production M365 + OneCRM server."""

    def __init__(
        self,
        *,
        sender_email: str = "",
        conversation_type: str = "",
        mode: str = "chat",
        base_url: str = "",
        api_key: str = "",
    ) -> None:
        self.sender_email = sender_email
        self.conversation_type = conversation_type
        self.mode = mode
        cfg_url, cfg_key = get_m365_config()
        self.base_url = (base_url or cfg_url).rstrip("/")
        if self.base_url.endswith("/mcp"):
            self.base_url = self.base_url[:-4]
        self.api_key = (api_key or cfg_key).strip()

    def _assert_allowed(self, tool_name: str | None = None) -> None:
        if not is_m365_access_allowed(
            sender_email=self.sender_email,
            conversation_type=self.conversation_type,
            mode=self.mode,
        ):
            raise PermissionError(
                "Access to Outlook and Teams connector data is restricted to Srikanth's private 1:1 chat "
                "or the sanitized Presales Weekly Digest."
            )
        if tool_name is not None and tool_name not in ALLOWED_M365_READ_TOOLS:
            raise PermissionError(f"M365 tool '{tool_name}' is not in the read-only allowlist.")
        if not self.base_url or not self.api_key:
            raise RuntimeError("M365 connector (M365_MCP_URL / M365_MCP_API_KEY) is not configured.")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def list_anthropic_tools_async(self) -> list[dict[str, Any]]:
        """Fetch allowed read-only M365 + OneCRM tool definitions formatted for Anthropic Claude."""
        self._assert_allowed()
        url = f"{self.base_url}/tools?categories=teams,email,calendar,onecrm,system&permissions=read"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            payload = resp.json()

        tools_out: list[dict[str, Any]] = []
        for t in payload.get("tools") or []:
            if not isinstance(t, dict):
                continue
            raw_name = str(t.get("name") or "").strip()
            if raw_name not in ALLOWED_M365_READ_TOOLS:
                continue
            if str(t.get("permission") or "read").lower() != "read":
                continue
            schema = t.get("inputSchema") or {"type": "object", "properties": {}}
            if not isinstance(schema, dict):
                schema = {"type": "object", "properties": {}}
            schema.setdefault("type", "object")
            desc = str(t.get("description") or raw_name)
            tools_out.append(
                {
                    "name": f"{M365_TOOL_PREFIX}{raw_name}",
                    "description": f"[Read-Only M365/OneCRM] {desc}"[:4000],
                    "input_schema": schema,
                }
            )
        return tools_out

    async def call_tool_async(self, tool_name: str, arguments: dict[str, Any] | None = None) -> tuple[str, bool]:
        """Invoke a single read-only M365 / OneCRM tool and return (text, is_error)."""
        raw_name = tool_name[len(M365_TOOL_PREFIX) :] if tool_name.startswith(M365_TOOL_PREFIX) else tool_name
        self._assert_allowed(raw_name)
        url = f"{self.base_url}/tools/{raw_name}"
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                resp = await client.post(url, headers=self._headers(), json=arguments or {})
            data = resp.json()
            if resp.status_code >= 400 or not data.get("success", True):
                err_msg = data.get("error") or f"HTTP {resp.status_code}"
                return json.dumps({"error": err_msg, "tool": raw_name}, default=str), True
            result_obj = data.get("result", data)
            text = json.dumps(result_obj, separators=(",", ":"), default=str)
            if len(text) > 45000:
                text = text[:45000] + "\n...[truncated]"
            return text, False
        except Exception as exc:
            logger.warning("M365 tool %s failed: %s", raw_name, exc)
            return f"M365 tool error ({raw_name}): {exc}", True

    def call_tool_sync(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Synchronously invoke a read-only M365 / OneCRM tool and return parsed dict."""
        raw_name = tool_name[len(M365_TOOL_PREFIX) :] if tool_name.startswith(M365_TOOL_PREFIX) else tool_name
        self._assert_allowed(raw_name)
        url = f"{self.base_url}/tools/{raw_name}"
        resp = httpx.post(url, headers=self._headers(), json=arguments or {}, timeout=35.0)
        data = resp.json()
        if resp.status_code >= 400 or not data.get("success", True):
            raise RuntimeError(str(data.get("error") or f"HTTP {resp.status_code}"))
        return data.get("result", data)
