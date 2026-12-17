# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Microsoft Teams Bot Framework helpers: JWT verification, outbound client,
command/URL parsers, and Adaptive Card v1.4 builders."""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, quote, urlparse
from uuid import UUID

import jwt
import requests
from django.conf import settings
from django.core.cache import cache

from plane.db.models.state import ON_HOLD_STATE_NAME
from plane.utils.oql import LiteralValue, OqlError, parse_duration_minutes

BOT_OPENID_CONFIG_URL = "https://login.botframework.com/v1/.well-known/openidconfiguration"
BOT_OPENID_CONFIG_URLS = (
    BOT_OPENID_CONFIG_URL,
    "https://login.microsoftonline.com/botframework.com/v2.0/.well-known/openid-configuration",
)
BOT_JWKS_CACHE_KEY = "teams_bot:jwks"
BOT_JWKS_TTL_SECONDS = 12 * 60 * 60
BOT_JWKS_REFRESH_COOLDOWN_KEY = "teams_bot:jwks_refresh_cooldown"
BOT_JWKS_REFRESH_COOLDOWN_SECONDS = 60
BOT_EMAIL_TTL_SECONDS = 60 * 60
BOT_HTTP_TIMEOUT = (3.05, 7)

_PG_INT32_MAX = 2_147_483_647
_HTTP_SESSION = requests.Session()

_EXACT_OR_SUBDOMAIN_HOSTS = (
    "botframework.com",
    "teams.microsoft.com",
    "botframework.azure.us",
    "botframework.azure.cn",
)
_SUBDOMAIN_ONLY_HOSTS = ("trafficmanager.net",)
_TRUSTED_JWKS_HOSTS = (
    "login.botframework.com",
    "login.microsoftonline.com",
    "login.microsoftonline.us",
    "login.partner.microsoftonline.cn",
)

_AT_MENTION_RE = re.compile(r"<at\b[^>]*>.*?</at>", re.IGNORECASE | re.DOTALL)
_HTML_ANCHOR_RE = re.compile(r'<a\b[^>]*href=["\'](https?://[^"\']+)["\'][^>]*>.*?</a>', re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(
    r"</?(?:p|div|span|br|b|strong|i|em|u|s|strike|code|pre|blockquote|ul|ol|li|a|img|table|thead|tbody|tr|td|th|hr|font|sub|sup)\b[^>]*>",
    re.IGNORECASE,
)
_PLAIN_MENTION_RE = re.compile(r"^@osiris(?:\s+test)?\b[\s:,-]*", re.IGNORECASE)
_MARKDOWN_LINK_RE = re.compile(r"\[[^\]]*\]\((https?://[^)\s]+)\)", re.IGNORECASE)
_HREF_LINK_RE = re.compile(r'href=["\'](https?://[^"\']+)["\']', re.IGNORECASE)
_BARE_URL_RE = re.compile(r"(https?://[^\s<>)\]]+)", re.IGNORECASE)
_ISSUE_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-(\d+)$")
_SHOW_ISSUE_RE = re.compile(r"^(?:show\s+)?([A-Za-z][A-Za-z0-9_]*)-(\d+)$", re.IGNORECASE)
_SEARCH_RE = re.compile(r"^(?:search|oql|find)\s+(.+)$", re.IGNORECASE | re.DOTALL)
_LOG_ON_RE = re.compile(
    r"^log\s+(.+?)\s+on\s+([A-Za-z][A-Za-z0-9_]*)-(\d+)(?:\s+(.*))?$",
    re.IGNORECASE | re.DOTALL,
)
_LOG_KEY_FIRST_RE = re.compile(
    r"^log\s+([A-Za-z][A-Za-z0-9_]*)-(\d+)\s+(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_LEADING_DURATION_RE = re.compile(
    r"^((?:\d+(?:\.\d+)?\s*[wdhmWDHM]\s*)+|\d+(?:\.\d+)?)(?:\s+(.*))?$",
    re.DOTALL,
)
_ACTIVITY_TAG_RE = re.compile(r"^\[([^\]]+)\](?:\s+(.*))?$", re.DOTALL)


class TeamsBotAuthError(Exception):
    """Raised when an incoming Bot Framework JWT fails validation."""


@dataclass(frozen=True)
class ParsedIssueUrl:
    workspace_slug: str
    project_identifier: str | None = None
    sequence_id: int | None = None
    project_id: UUID | None = None
    issue_id: UUID | None = None
    is_archived: bool = False


@dataclass(frozen=True)
class ParsedCommand:
    kind: str  # help | issue | my_work | search | log | error | unknown
    project_identifier: str | None = None
    sequence_id: int | None = None
    workspace_slug: str | None = None
    project_id: UUID | None = None
    issue_id: UUID | None = None
    is_archived: bool = False
    overdue_only: bool = False
    query: str = ""
    minutes: int = 0
    activity_name: str = ""
    note: str = ""
    error: str = ""


def _host_matches(host: str, trusted_domains: tuple[str, ...], subdomain_only: tuple[str, ...] = ()) -> bool:
    for domain in trusted_domains:
        if host == domain or host.endswith(f".{domain}"):
            return True
    for domain in subdomain_only:
        if host.endswith(f".{domain}"):
            return True
    return False


def is_valid_service_url(url: str | None) -> bool:
    """Return True only when *url* is HTTPS on a Microsoft Bot Framework host."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False

    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return False
    if parsed.username or parsed.password:
        return False

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False

    return _host_matches(host, _EXACT_OR_SUBDOMAIN_HOSTS, _SUBDOMAIN_ONLY_HOSTS)


def _is_valid_jwks_uri(url: str | None) -> bool:
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    return bool(host) and _host_matches(host, _TRUSTED_JWKS_HOSTS)


def _normalize_url(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _is_valid_issuer(issuer: str | None, expected_tenant_id: str | None = None) -> bool:
    if not issuer or not isinstance(issuer, str):
        return False
    norm = issuer.strip().rstrip("/")
    expected = (expected_tenant_id or "").strip().lower()

    if norm == "https://api.botframework.com":
        return True

    if norm.startswith("https://sts.windows.net/"):
        tid = norm[len("https://sts.windows.net/") :]
        if not tid or "/" in tid:
            return False
        if expected and tid.lower() != expected:
            return False
        return True

    if norm.startswith("https://login.microsoftonline.com/") and norm.endswith("/v2.0"):
        tid = norm[len("https://login.microsoftonline.com/") : -len("/v2.0")]
        if not tid or "/" in tid:
            return False
        if expected and tid.lower() != expected:
            return False
        return True

    return False


def _fetch_jwks(force_refresh: bool = False) -> list[dict[str, Any]]:
    if not force_refresh:
        cached = cache.get(BOT_JWKS_CACHE_KEY)
        if isinstance(cached, list) and cached:
            return cached

    keys_by_kid: dict[str, dict[str, Any]] = {}
    extra_keys: list[dict[str, Any]] = []
    last_error: Exception | None = None

    for config_url in BOT_OPENID_CONFIG_URLS:
        try:
            cfg_resp = _HTTP_SESSION.get(config_url, timeout=BOT_HTTP_TIMEOUT)
            cfg_resp.raise_for_status()
            jwks_uri = cfg_resp.json().get("jwks_uri")
            if not _is_valid_jwks_uri(jwks_uri):
                continue
            jwks_resp = _HTTP_SESSION.get(jwks_uri, timeout=BOT_HTTP_TIMEOUT)
            jwks_resp.raise_for_status()
            raw_keys = jwks_resp.json().get("keys")
            if not isinstance(raw_keys, list):
                continue
            for item in raw_keys:
                if not isinstance(item, dict):
                    continue
                kid = item.get("kid")
                if kid:
                    keys_by_kid.setdefault(kid, item)
                else:
                    extra_keys.append(item)
        except Exception as exc:
            last_error = exc

    keys = list(keys_by_kid.values()) + extra_keys
    if not keys:
        if last_error:
            raise TeamsBotAuthError(f"Failed to fetch Bot Framework signing keys: {last_error}") from last_error
        raise TeamsBotAuthError("Bot Framework JWKS contains no keys")

    cache.set(BOT_JWKS_CACHE_KEY, keys, timeout=BOT_JWKS_TTL_SECONDS)
    return keys


def _find_jwk(kid: str) -> dict[str, Any]:
    keys = _fetch_jwks(force_refresh=False)
    for item in keys:
        if item.get("kid") == kid:
            return item

    if cache.add(BOT_JWKS_REFRESH_COOLDOWN_KEY, 1, timeout=BOT_JWKS_REFRESH_COOLDOWN_SECONDS):
        keys = _fetch_jwks(force_refresh=True)
        for item in keys:
            if item.get("kid") == kid:
                return item
    raise TeamsBotAuthError(f"Unknown signing key id '{kid}'")


def verify_bot_framework_jwt(
    auth_header: str | None,
    app_id: str,
    service_url: str | None = None,
    expected_tenant_id: str | None = None,
    activity_tenant_id: str | None = None,
) -> dict[str, Any]:
    """Verify Microsoft Bot Framework Bearer JWT and return decoded claims."""
    if not auth_header or not isinstance(auth_header, str):
        raise TeamsBotAuthError("Missing Authorization header")

    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise TeamsBotAuthError("Invalid Authorization header format")

    token = parts[1].strip()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise TeamsBotAuthError(f"Invalid JWT header: {exc}") from exc

    kid = header.get("kid")
    if not kid:
        raise TeamsBotAuthError("JWT header missing kid")

    jwk_dict = _find_jwk(kid)
    try:
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(jwk_dict))
        payload = jwt.decode(
            token,
            key=public_key,
            algorithms=["RS256"],
            audience=app_id,
            leeway=300,
            options={"verify_exp": True, "verify_nbf": True, "require": ["exp"]},
        )
    except jwt.InvalidAudienceError as exc:
        raise TeamsBotAuthError(
            "JWT audience does not match TEAMS_BOT_APP_ID (check Bot ID vs Teams App ID)"
        ) from exc
    except jwt.PyJWTError as exc:
        raise TeamsBotAuthError(f"JWT verification failed: {exc}") from exc

    expected_tenant = (expected_tenant_id or "").strip().lower()
    if not _is_valid_issuer(payload.get("iss"), expected_tenant_id=expected_tenant):
        raise TeamsBotAuthError("Invalid Bot Framework token issuer")

    if expected_tenant:
        token_tid = str(payload.get("tid") or "").strip().lower()
        if token_tid and token_tid != expected_tenant:
            raise TeamsBotAuthError("Token tenant does not match TEAMS_BOT_TENANT_ID")
        act_tid = str(activity_tenant_id or "").strip().lower()
        if not act_tid or act_tid != expected_tenant:
            raise TeamsBotAuthError("Activity tenant does not match TEAMS_BOT_TENANT_ID")

    claim_service_url = payload.get("serviceurl")
    if claim_service_url:
        if not service_url:
            raise TeamsBotAuthError("Activity missing serviceUrl required by token claim")
        norm_claim = f"{_normalize_url(claim_service_url)}/"
        norm_activity = f"{_normalize_url(service_url)}/"
        if norm_activity != norm_claim and not norm_activity.startswith(norm_claim):
            raise TeamsBotAuthError("Token serviceurl claim does not match activity serviceUrl")

    return payload


class TeamsBotClient:
    """Client for Bot Framework Connector REST APIs (tokens, member info, replies)."""

    def __init__(self, app_id: str | None = None, app_password: str | None = None, tenant_id: str | None = None):
        self.app_id = (app_id if app_id is not None else getattr(settings, "TEAMS_BOT_APP_ID", "")).strip()
        self.app_password = (
            app_password if app_password is not None else getattr(settings, "TEAMS_BOT_APP_PASSWORD", "")
        ).strip()
        self.default_tenant_id = (
            tenant_id if tenant_id is not None else getattr(settings, "TEAMS_BOT_TENANT_ID", "")
        ).strip()

    def _effective_tenant(self, tenant_id: str | None) -> str:
        return self.default_tenant_id or (tenant_id or "").strip() or "botframework.com"

    def get_access_token(self, tenant_id: str | None = None) -> str:
        tenant = self._effective_tenant(tenant_id)
        cache_key = f"teams_bot:token:{tenant}"
        cached = cache.get(cache_key)
        if cached:
            return cached

        token_url = f"https://login.microsoftonline.com/{quote(tenant, safe='')}/oauth2/v2.0/token"
        resp = _HTTP_SESSION.post(
            token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": self.app_id,
                "client_secret": self.app_password,
                "scope": "https://api.botframework.com/.default",
            },
            timeout=BOT_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        access_token = data["access_token"]
        expires_in = int(data.get("expires_in", 3600))
        cache.set(cache_key, access_token, timeout=max(60, expires_in - 300))
        return access_token

    def get_member_email(
        self,
        service_url: str,
        conversation_id: str,
        member_id: str,
        tenant_id: str | None = None,
        aad_object_id: str | None = None,
    ) -> str:
        if not is_valid_service_url(service_url):
            raise ValueError("Invalid Bot Framework serviceUrl")
        if not conversation_id or not member_id:
            return ""

        tenant = self._effective_tenant(tenant_id)
        identity_key = (aad_object_id or "").strip() or member_id
        cache_key = f"teams_bot:email:{tenant}:{identity_key}"
        cached = cache.get(cache_key)
        if isinstance(cached, str) and cached:
            return cached

        token = self.get_access_token(tenant_id)
        url = (
            f"{service_url.rstrip('/')}/v3/conversations/"
            f"{quote(conversation_id, safe='')}/members/{quote(member_id, safe='')}"
        )
        resp = _HTTP_SESSION.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=BOT_HTTP_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        email = (data.get("email") or data.get("userPrincipalName") or "").strip().lower()
        if email:
            cache.set(cache_key, email, timeout=BOT_EMAIL_TTL_SECONDS)
        return email

    def send_reply(
        self,
        service_url: str,
        conversation_id: str,
        activity_id: str | None,
        reply_activity: dict[str, Any],
        tenant_id: str | None = None,
    ) -> None:
        if not is_valid_service_url(service_url):
            raise ValueError("Invalid Bot Framework serviceUrl")

        token = self.get_access_token(tenant_id)
        base = f"{service_url.rstrip('/')}/v3/conversations/{quote(conversation_id, safe='')}/activities"
        url = f"{base}/{quote(activity_id, safe='')}" if activity_id else base
        resp = _HTTP_SESSION.post(
            url,
            json=reply_activity,
            headers={"Authorization": f"Bearer {token}"},
            timeout=BOT_HTTP_TIMEOUT,
        )
        resp.raise_for_status()


def _parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except (TypeError, ValueError):
        return None


def _parse_sequence_id(raw: str) -> int | None:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    if 1 <= val <= _PG_INT32_MAX:
        return val
    return None


def parse_osiris_issue_url(
    url: str | None,
    allowed_hosts: set[str] | None = None,
) -> ParsedIssueUrl | None:
    """Parse an Osiris work-item URL (browse, detail, peek, archived) into workspace + identifiers."""
    if not url or not isinstance(url, str):
        return None
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None

    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None
    if allowed_hosts:
        if parsed.hostname.lower().rstrip(".") not in allowed_hosts:
            return None

    segments = [seg for seg in parsed.path.split("/") if seg]
    if not segments:
        return None

    # Browse URL: /{workspace}/browse/{PROJECT}-{SEQ}
    if len(segments) == 3 and segments[1] == "browse":
        match = _ISSUE_KEY_RE.match(segments[2])
        if match:
            seq = _parse_sequence_id(match.group(2))
            if seq is None:
                return None
            return ParsedIssueUrl(
                workspace_slug=segments[0],
                project_identifier=match.group(1),
                sequence_id=seq,
            )
        return None

    # Standard issue detail URL: /{workspace}/projects/{project_uuid}/issues/{issue_uuid}
    if len(segments) == 5 and segments[1] == "projects" and segments[3] == "issues":
        project_id = _parse_uuid(segments[2])
        issue_id = _parse_uuid(segments[4])
        if project_id and issue_id:
            return ParsedIssueUrl(
                workspace_slug=segments[0],
                project_id=project_id,
                issue_id=issue_id,
            )

    # Archived issue detail URL: /{workspace}/projects/{project_uuid}/archives/issues/{issue_uuid}
    if len(segments) == 6 and segments[1] == "projects" and segments[3] == "archives" and segments[4] == "issues":
        project_id = _parse_uuid(segments[2])
        issue_id = _parse_uuid(segments[5])
        if project_id and issue_id:
            return ParsedIssueUrl(
                workspace_slug=segments[0],
                project_id=project_id,
                issue_id=issue_id,
                is_archived=True,
            )

    # Peek URLs: ?peekId={issue_uuid} on /{workspace}/projects/{project_uuid}/... or /{workspace}/...
    peek_values = parse_qs(parsed.query).get("peekId")
    if peek_values:
        issue_id = _parse_uuid(peek_values[0])
        if issue_id:
            project_id = None
            if len(segments) >= 3 and segments[1] == "projects":
                project_id = _parse_uuid(segments[2])
            return ParsedIssueUrl(
                workspace_slug=segments[0],
                project_id=project_id,
                issue_id=issue_id,
            )

    return None


def strip_bot_mentions(raw_text: str | None) -> str:
    """Strip Teams HTML/mentions/entities, normalize &nbsp; and smart quotes, and clean whitespace."""
    if not raw_text:
        return ""
    cleaned = _AT_MENTION_RE.sub(" ", raw_text)
    cleaned = _HTML_ANCHOR_RE.sub(r" \1 ", cleaned)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = (
        cleaned.replace("\u00a0", " ")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )
    cleaned = " ".join(cleaned.split())
    cleaned = _PLAIN_MENTION_RE.sub("", cleaned, count=1)
    return " ".join(cleaned.split())


def _extract_osiris_issue_url(text: str, allowed_hosts: set[str] | None = None) -> ParsedIssueUrl | None:
    """Find the first Osiris work-item URL inside bare, markdown, or HTML link text."""
    candidates: list[str] = []
    for pattern in (_MARKDOWN_LINK_RE, _HREF_LINK_RE, _BARE_URL_RE):
        candidates.extend(pattern.findall(text))
    for candidate in candidates:
        parsed = parse_osiris_issue_url(candidate, allowed_hosts=allowed_hosts)
        if parsed is not None:
            return parsed
    return None


def _parse_duration(raw_duration: str) -> int:
    return parse_duration_minutes(LiteralValue(value=raw_duration.strip(), quoted=False, position=0))


def _extract_activity_and_note(tail: str | None) -> tuple[str, str]:
    raw = (tail or "").strip()
    if not raw:
        return "", ""
    match = _ACTIVITY_TAG_RE.match(raw)
    if match:
        return match.group(1).strip(), (match.group(2) or "").strip()
    return "", raw


def parse_bot_command(raw_text: str | None, allowed_hosts: set[str] | None = None) -> ParsedCommand:
    """Parse an incoming Teams message addressed to @Osiris."""
    text = strip_bot_mentions(raw_text)
    if not text or text.lower() in ("help", "?"):
        return ParsedCommand(kind="help")

    lowered = text.lower()
    if lowered == "my work":
        return ParsedCommand(kind="my_work", overdue_only=False)
    if lowered in ("my work overdue", "my overdue", "overdue"):
        return ParsedCommand(kind="my_work", overdue_only=True)

    show_match = _SHOW_ISSUE_RE.match(text)
    if show_match:
        seq = _parse_sequence_id(show_match.group(2))
        if seq is None:
            return ParsedCommand(kind="error", error="Invalid work item number.")
        return ParsedCommand(
            kind="issue",
            project_identifier=show_match.group(1),
            sequence_id=seq,
        )

    search_match = _SEARCH_RE.match(text)
    if search_match:
        return ParsedCommand(kind="search", query=search_match.group(1).strip())

    log_on_match = _LOG_ON_RE.match(text)
    if log_on_match:
        dur_raw, proj_ident, seq_raw, tail = log_on_match.groups()
        seq = _parse_sequence_id(seq_raw)
        if seq is None:
            return ParsedCommand(kind="error", error="Invalid work item number.")
        try:
            minutes = _parse_duration(dur_raw)
        except OqlError as exc:
            return ParsedCommand(kind="error", error=exc.message)
        if minutes <= 0:
            return ParsedCommand(kind="error", error="Duration must be greater than 0.")
        activity_name, note = _extract_activity_and_note(tail)
        return ParsedCommand(
            kind="log",
            project_identifier=proj_ident,
            sequence_id=seq,
            minutes=minutes,
            activity_name=activity_name,
            note=note,
        )

    log_key_match = _LOG_KEY_FIRST_RE.match(text)
    if log_key_match:
        proj_ident, seq_raw, rest = log_key_match.groups()
        seq = _parse_sequence_id(seq_raw)
        if seq is None:
            return ParsedCommand(kind="error", error="Invalid work item number.")
        dur_match = _LEADING_DURATION_RE.match(rest.strip())
        if not dur_match:
            return ParsedCommand(
                kind="error",
                error="Could not parse duration. Examples: `log 2h on OSI-142` or `log OSI-142 1.5h`.",
            )
        dur_raw, tail = dur_match.groups()
        try:
            minutes = _parse_duration(dur_raw)
        except OqlError as exc:
            return ParsedCommand(kind="error", error=exc.message)
        if minutes <= 0:
            return ParsedCommand(kind="error", error="Duration must be greater than 0.")
        activity_name, note = _extract_activity_and_note(tail)
        return ParsedCommand(
            kind="log",
            project_identifier=proj_ident,
            sequence_id=seq,
            minutes=minutes,
            activity_name=activity_name,
            note=note,
        )

    parsed_url = _extract_osiris_issue_url(text, allowed_hosts=allowed_hosts)
    if parsed_url is not None:
        return ParsedCommand(
            kind="issue",
            project_identifier=parsed_url.project_identifier,
            sequence_id=parsed_url.sequence_id,
            workspace_slug=parsed_url.workspace_slug,
            project_id=parsed_url.project_id,
            issue_id=parsed_url.issue_id,
            is_archived=parsed_url.is_archived,
        )

    return ParsedCommand(kind="unknown", query=text)


def _display_user(user) -> str:
    if not user:
        return "Unassigned"
    full = f"{getattr(user, 'first_name', '')} {getattr(user, 'last_name', '')}".strip()
    return full or getattr(user, "display_name", "") or getattr(user, "email", "") or "User"


def format_minutes(minutes: int) -> str:
    hrs, mins = divmod(max(0, int(minutes)), 60)
    if hrs and mins:
        return f"{hrs}h {mins}m"
    if hrs:
        return f"{hrs}h"
    return f"{mins}m"


def issue_key(issue) -> str:
    return f"{issue.project.identifier}-{issue.sequence_id}"


def build_issue_url(base_url: str, workspace_slug: str, issue) -> str:
    root = (base_url or "").rstrip("/")
    if getattr(issue, "archived_at", None) and getattr(issue, "project_id", None) and getattr(issue, "id", None):
        return f"{root}/{workspace_slug}/projects/{issue.project_id}/archives/issues/{issue.id}"
    return f"{root}/{workspace_slug}/browse/{issue_key(issue)}"


def _adaptive_card(body: list[dict[str, Any]], actions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    card: dict[str, Any] = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
    }
    if actions:
        card["actions"] = actions
    return card


def card_attachment(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "contentType": "application/vnd.microsoft.card.adaptive",
        "contentUrl": None,
        "content": card,
    }


def _active_assignees(issue) -> list[Any]:
    active_rows = getattr(issue, "active_issue_assignees", None)
    if active_rows is not None:
        return [row.assignee for row in active_rows if getattr(row, "assignee", None)]
    return list(issue.assignees.all())


def build_issue_card(issue, workspace_slug: str, base_url: str) -> dict[str, Any]:
    key = issue_key(issue)
    url = build_issue_url(base_url, workspace_slug, issue)
    state_name = issue.state.name if issue.state else "None"
    state_group = issue.state.group if issue.state else ""
    priority_label = (issue.priority or "none").capitalize()

    assignees = _active_assignees(issue)
    assignee_str = ", ".join(_display_user(a) for a in assignees) if assignees else "Unassigned"
    lead_str = _display_user(issue.lead) if issue.lead else "Unassigned"

    due_str = "None"
    if issue.target_date:
        due_str = issue.target_date.isoformat()
        today = issue._project_today() if hasattr(issue, "_project_today") else dt.date.today()
        if issue.target_date < today and state_group not in ("completed", "cancelled"):
            due_str = f"{due_str} (Overdue)"

    facts = [
        {"title": "State", "value": state_name},
        {"title": "Priority", "value": priority_label},
    ]
    if issue.type:
        facts.append({"title": "Type", "value": issue.type.name})
    facts.append({"title": "Lead", "value": lead_str})
    if issue.reviewer:
        facts.append({"title": "Reviewer", "value": _display_user(issue.reviewer)})
    facts.extend([
        {"title": "Assignees", "value": assignee_str},
        {"title": "Due date", "value": due_str},
    ])

    is_on_hold = (issue.state and issue.state.name == ON_HOLD_STATE_NAME) or issue.held_for_id is not None
    if is_on_hold:
        if issue.held_for:
            hold_val = f"Yes (for {issue_key(issue.held_for)} {issue.held_for.name})"
        else:
            hold_val = "Yes"
        facts.append({"title": "On hold", "value": hold_val})

    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": f"[{key}] {issue.name}",
            "weight": "Bolder",
            "size": "Medium",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": issue.project.name,
            "isSubtle": True,
            "spacing": "None",
            "size": "Small",
            "wrap": True,
        },
        {
            "type": "FactSet",
            "facts": facts,
            "spacing": "Medium",
        },
    ]
    actions = [{"type": "Action.OpenUrl", "title": "Open in Osiris", "url": url}]
    return _adaptive_card(body, actions=actions)


def build_link_unfurl_response(issue, workspace_slug: str, base_url: str) -> dict[str, Any]:
    key = issue_key(issue)
    state_name = issue.state.name if issue.state else "None"
    priority_label = (issue.priority or "none").capitalize()
    card = build_issue_card(issue, workspace_slug, base_url)
    attachment = card_attachment(card)
    attachment["preview"] = {
        "contentType": "application/vnd.microsoft.card.hero",
        "content": {
            "title": f"[{key}] {issue.name}",
            "text": f"{state_name} • {priority_label}",
        },
    }
    return {
        "composeExtension": {
            "type": "result",
            "attachmentLayout": "list",
            "attachments": [attachment],
        }
    }


def build_empty_unfurl_response() -> dict[str, Any]:
    return {
        "composeExtension": {
            "type": "result",
            "attachmentLayout": "list",
            "attachments": [],
        }
    }


def build_issue_list_card(
    title: str,
    issues: list[Any],
    total_count: int,
    workspace_slug: str,
    base_url: str,
    subtitle: str | None = None,
) -> dict[str, Any]:
    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": title,
            "weight": "Bolder",
            "size": "Medium",
            "wrap": True,
        }
    ]
    if subtitle:
        body.append({
            "type": "TextBlock",
            "text": subtitle,
            "isSubtle": True,
            "spacing": "None",
            "size": "Small",
            "wrap": True,
        })

    if not issues:
        body.append({
            "type": "TextBlock",
            "text": "No matching work items found.",
            "isSubtle": True,
            "wrap": True,
            "spacing": "Medium",
        })
        return _adaptive_card(body)

    for issue in issues:
        key = issue_key(issue)
        url = build_issue_url(base_url, workspace_slug, issue)
        state_name = issue.state.name if issue.state else "None"
        priority_label = (issue.priority or "none").capitalize()
        due = f" • Due {issue.target_date.isoformat()}" if issue.target_date else ""
        body.append({
            "type": "TextBlock",
            "text": f"**[{key}]({url})** {issue.name}\n{state_name} • {priority_label}{due}",
            "wrap": True,
            "separator": True,
            "spacing": "Small",
        })

    body.append({
        "type": "TextBlock",
        "text": f"Showing {len(issues)} of {total_count}",
        "isSubtle": True,
        "size": "Small",
        "spacing": "Medium",
        "wrap": True,
    })
    return _adaptive_card(body)


def build_work_log_card(
    issue,
    added_minutes: int,
    total_on_item_minutes: int,
    total_day_minutes: int,
    day: dt.date,
    note: str,
    workspace_slug: str,
    base_url: str,
    activity_name: str | None = None,
) -> dict[str, Any]:
    key = issue_key(issue)
    issue_url = build_issue_url(base_url, workspace_slug, issue)
    timesheets_url = f"{(base_url or '').rstrip('/')}/{workspace_slug}/timesheets"

    facts = [
        {"title": "Work item", "value": f"[{key}]({issue_url}) {issue.name}"},
    ]
    if activity_name:
        facts.append({"title": "Activity", "value": activity_name})
    facts.extend([
        {"title": "Added", "value": format_minutes(added_minutes)},
        {"title": "On this item today", "value": f"{format_minutes(total_on_item_minutes)} ({day.isoformat()})"},
        {"title": "Day total", "value": format_minutes(total_day_minutes)},
    ])
    if note:
        facts.append({"title": "Note", "value": note})

    body = [
        {
            "type": "TextBlock",
            "text": f"Logged {format_minutes(added_minutes)} on {key}",
            "weight": "Bolder",
            "size": "Medium",
            "color": "Good",
            "wrap": True,
        },
        {
            "type": "FactSet",
            "facts": facts,
            "spacing": "Medium",
        },
    ]
    actions = [
        {"type": "Action.OpenUrl", "title": "Open Work Item", "url": issue_url},
        {"type": "Action.OpenUrl", "title": "Open Timesheets", "url": timesheets_url},
    ]
    return _adaptive_card(body, actions=actions)


def build_help_card() -> dict[str, Any]:
    body = [
        {
            "type": "TextBlock",
            "text": "Osiris Teams Bot Commands",
            "weight": "Bolder",
            "size": "Medium",
            "wrap": True,
        },
        {
            "type": "FactSet",
            "facts": [
                {"title": "@Osiris OSI-142", "value": "Show work item details"},
                {"title": "@Osiris my work", "value": "List your open assigned/led work items"},
                {"title": "@Osiris my work overdue", "value": "List your overdue work items"},
                {"title": "@Osiris search <OQL>", "value": "Run an OQL query (e.g. priority = urgent)"},
                {"title": "@Osiris log 2h on OSI-142 [Activity] note", "value": "Log hours to today's timesheet"},
                {"title": "Paste Osiris URL", "value": "Automatically previews the work item card"},
            ],
            "spacing": "Medium",
        },
    ]
    return _adaptive_card(body)


def build_message_card(title: str, message: str, is_error: bool = False) -> dict[str, Any]:
    body = [
        {
            "type": "TextBlock",
            "text": title,
            "weight": "Bolder",
            "size": "Medium",
            "color": "Attention" if is_error else "Default",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": message,
            "wrap": True,
            "spacing": "Small",
        },
    ]
    return _adaptive_card(body)
