"""Strict privacy-gated, read-only Microsoft 365 (Outlook, Teams, Calendar) & OneCRM MCP connector.

Connects to the deployed `osione-mcp-production` server (https://osione-mcp.oneenginehq.com)
using its read-only API key (`M365_MCP_API_KEY`).

SECURITY & PRIVACY TIERS (enforced in Python code, never solely by LLM prompting):
1. `owner_private` (`mode == "chat"`, owner email in `personal` 1:1 chat):
   - Read-only Outlook, Teams, Calendar, and FULL OneCRM (including estimates, costs, deal values).
2. `presales_weekly_digest` (`mode == "presales_weekly_digest"`):
   - Read-only Outlook, Teams, Calendar, and OneCRM strictly for the sanitized 5-section
     Presales Weekly Digest (redacts financial figures when posted to a shared group chat).
3. `crm_public_redacted` (`mode == "chat"` in group chats/channels, or any non-owner teammate):
   - ZERO Outlook, Teams, or Calendar tools (private M365 data is 100% unreachable).
   - Read-only OneCRM account/engagement history tools ONLY (`ALLOWED_PUBLIC_CRM_TOOLS`;
     excludes `onecrm_get_estimates`).
   - Every OneCRM payload is recursively scrubbed by `redact_crm_financials()` in Python
     to strip all deal values, costs, rates, margins, budgets, and currency strings BEFORE
     Claude ever sees the data.
4. No write/send/reply/delete/update tools are ever allowed in any tier.
"""

from __future__ import annotations

import json
import logging
import os
import re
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

# Read-only OneCRM tools allowed in group chats / non-owner chats (work history & accounts ONLY; NO estimates).
ALLOWED_PUBLIC_CRM_TOOLS: frozenset[str] = frozenset(
    {
        "osione_token_status",
        "onecrm_get_accounts",
        "onecrm_get_account_detail",
        "onecrm_get_opportunities",
        "onecrm_get_opportunity_detail",
        "onecrm_get_opportunity_full_bundle",
        "onecrm_get_contacts",
        "onecrm_get_proposals",
        "onecrm_get_activities",
        "onecrm_get_opportunity_audit_trail",
    }
)

# Full read-only M365 + OneCRM tool allowlist (owner private 1:1 chat & presales weekly digest ONLY).
ALLOWED_M365_READ_TOOLS: frozenset[str] = ALLOWED_PUBLIC_CRM_TOOLS | frozenset(
    {
        "m365_token_status",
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
        "onecrm_get_estimates",
    }
)

PRIVATE_CONVERSATION_TYPES = frozenset({"personal", "api_owner_private"})

# Financial / commercial key tokens stripped from OneCRM payloads in public/non-owner mode.
_FINANCIAL_KEY_RE = re.compile(
    r"(?:^|_|-)(?:"
    r"value|amount|revenue|cost|costs|margin|margins|rate|rates|price|pricing|budget|"
    r"fee|fees|billing|billrate|costrate|salary|ctc|tcv|acv|arr|mrr|profit|discount|"
    r"currency|quote|invoice|hourly|weighted|forecast|spend|expense|expenses|estimate|estimates"
    r")(?:$|_|-)|"
    r"(?:dealvalue|estimatedvalue|expectedrevenue|grossmargin|netmargin|totalprice|totalcost|"
    r"totalrevenue|pipelinevalue|sowvalue|contractvalue|billableamount|effortcost|totalvalue|"
    r"opportunityvalue|expectedvalue|closedvalue|wonvalue|currencycode|currencyid|currencysymbol|"
    r"exchangerate|fxrate|unitprice|listprice|netprice|grossrevenue|netrevenue)",
    re.IGNORECASE,
)

# Currency amounts inside free-text descriptions/notes (e.g., "$24K", "$2.7M", "USD 150,000", "INR 50L")
_CURRENCY_TEXT_RE = re.compile(
    r"(?:(?:\$|€|£|₹)\s*\d[\d,]*(?:\.\d+)?\s*(?:[kmbKMB]|million|billion|thousand|lakhs?|crores?)?\b)"
    r"|(?:\b(?:USD|EUR|GBP|INR|CAD|AUD|SGD)\s*\d[\d,]*(?:\.\d+)?\s*(?:[kmbKMB]|million|billion|thousand)?\b)"
    r"|(?:\b\d[\d,]*(?:\.\d+)?\s*(?:USD|EUR|GBP|INR|dollars?)\b)",
    re.IGNORECASE,
)


def get_m365_owner_emails() -> set[str]:
    """Return the normalized set of emails allowed full private M365 + unredacted OneCRM access."""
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
    try:
        from mcp_agent import normalize_osiris_email

        mapped = normalize_osiris_email(clean)
        if mapped and mapped in owners:
            return True
    except Exception:
        pass
    return False


def resolve_m365_access_tier(
    *,
    sender_email: str = "",
    conversation_type: str = "",
    mode: str = "chat",
) -> str:
    """Return one of: 'owner_private', 'presales_weekly_digest', 'crm_public_redacted', or 'none'."""
    clean_mode = (mode or "chat").strip().lower()
    if clean_mode == "presales_weekly_digest":
        return "presales_weekly_digest"

    if clean_mode == "chat":
        conv = (conversation_type or "").strip().lower()
        if conv in PRIVATE_CONVERSATION_TYPES and is_m365_owner(sender_email):
            return "owner_private"
        # In group chats, channels, or non-owner chats: allow redacted OneCRM work history ONLY
        # (zero Outlook/Teams/Calendar access, zero costs/deal values/estimates).
        if (sender_email or "").strip():
            return "crm_public_redacted"
    return "none"


def is_m365_access_allowed(
    *,
    sender_email: str = "",
    conversation_type: str = "",
    mode: str = "chat",
) -> bool:
    """Return True ONLY when full private M365 (Outlook + Teams + Calendar) access is allowed."""
    tier = resolve_m365_access_tier(
        sender_email=sender_email,
        conversation_type=conversation_type,
        mode=mode,
    )
    return tier in ("owner_private", "presales_weekly_digest")


def redact_crm_financials(obj: Any) -> Any:
    """Recursively strip all financial/cost/deal-value keys and currency figures from OneCRM payloads."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_str = str(k)
            if _FINANCIAL_KEY_RE.search(key_str):
                continue
            cleaned[key_str] = redact_crm_financials(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_crm_financials(item) for item in obj]
    if isinstance(obj, str):
        return _CURRENCY_TEXT_RE.sub("[financial figure redacted]", obj)
    return obj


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
    """Read-only, tier-gated HTTP client for the deployed osione-mcp-production server."""

    def __init__(
        self,
        *,
        sender_email: str = "",
        conversation_type: str = "",
        mode: str = "chat",
        base_url: str = "",
        api_key: str = "",
        force_redact_financials: bool = False,
    ) -> None:
        self.sender_email = sender_email
        self.conversation_type = conversation_type
        self.mode = mode
        self.tier = resolve_m365_access_tier(
            sender_email=sender_email,
            conversation_type=conversation_type,
            mode=mode,
        )
        self.redact_financials = bool(force_redact_financials or self.tier == "crm_public_redacted")
        cfg_url, cfg_key = get_m365_config()
        self.base_url = (base_url or cfg_url).rstrip("/")
        if self.base_url.endswith("/mcp"):
            self.base_url = self.base_url[:-4]
        self.api_key = (api_key or cfg_key).strip()

    @property
    def allowed_tools(self) -> frozenset[str]:
        if self.tier in ("owner_private", "presales_weekly_digest"):
            return ALLOWED_M365_READ_TOOLS
        if self.tier == "crm_public_redacted":
            return ALLOWED_PUBLIC_CRM_TOOLS
        return frozenset()

    def _assert_allowed(self, tool_name: str | None = None) -> None:
        if self.tier == "none":
            raise PermissionError(
                "Access to Outlook, Teams, and OneCRM connector data requires an authenticated corporate email."
            )
        if tool_name is not None and tool_name not in self.allowed_tools:
            if self.tier == "crm_public_redacted":
                raise PermissionError(
                    f"Tool '{tool_name}' is restricted to Srikanth's private 1:1 chat. "
                    "In shared chats, only non-financial OneCRM account and engagement lookups are allowed."
                )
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
        """Fetch tier-appropriate read-only tool definitions formatted for Anthropic Claude."""
        self._assert_allowed()
        categories = (
            "onecrm,system"
            if self.tier == "crm_public_redacted"
            else "teams,email,calendar,onecrm,system"
        )
        url = f"{self.base_url}/tools?categories={categories}&permissions=read"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            payload = resp.json()

        allowed = self.allowed_tools
        tag = "[Read-Only OneCRM, No Financials]" if self.tier == "crm_public_redacted" else "[Read-Only M365/OneCRM]"
        tools_out: list[dict[str, Any]] = []
        for t in payload.get("tools") or []:
            if not isinstance(t, dict):
                continue
            raw_name = str(t.get("name") or "").strip()
            if raw_name not in allowed:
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
                    "description": f"{tag} {desc}"[:4000],
                    "input_schema": schema,
                }
            )
        return tools_out

    async def call_tool_async(self, tool_name: str, arguments: dict[str, Any] | None = None) -> tuple[str, bool]:
        """Invoke a single allowed read-only tool and redact financials when required."""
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
            if self.redact_financials:
                result_obj = redact_crm_financials(result_obj)
            text = json.dumps(result_obj, separators=(",", ":"), default=str)
            if len(text) > 45000:
                text = text[:45000] + "\n...[truncated]"
            return text, False
        except Exception as exc:
            logger.warning("M365/CRM tool %s failed: %s", raw_name, exc)
            return f"M365/CRM tool error ({raw_name}): {exc}", True

    def call_tool_sync(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Synchronously invoke a single allowed read-only tool and return parsed dict."""
        raw_name = tool_name[len(M365_TOOL_PREFIX) :] if tool_name.startswith(M365_TOOL_PREFIX) else tool_name
        self._assert_allowed(raw_name)
        url = f"{self.base_url}/tools/{raw_name}"
        resp = httpx.post(url, headers=self._headers(), json=arguments or {}, timeout=35.0)
        data = resp.json()
        if resp.status_code >= 400 or not data.get("success", True):
            raise RuntimeError(str(data.get("error") or f"HTTP {resp.status_code}"))
        result_obj = data.get("result", data)
        if self.redact_financials:
            result_obj = redact_crm_financials(result_obj)
        return result_obj
