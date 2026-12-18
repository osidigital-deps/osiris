"""Executive 5-section Presales Weekly Digest powered by Osiris (Plane) + M365 Outlook/Teams/Calendar + OneCRM.

Privacy & Security Invariant:
- Consumes Srikanth's read-only M365 connector (`osione-mcp-production`) ONLY under
  `mode="presales_weekly_digest"` to synthesize a sanitized executive business update.
- Never dumps raw private 1:1 chats, verbatim sensitive quotes, HR/personal items,
  or credentials into the output.
- Produces the exact 5-section Presales Weekly Digest structure:
    Section 1: Executive Snapshot (Wins & Major Moves, Active Delivery, New Pipeline, Needs Your Input)
    Section 2: Presales Updates (Account | Status | Weekly Update | Next Step + quiet/freshness note)
    Section 3: Initiatives (Initiative | Weekly Update | Next Step)
    Section 4: Delivery (Engagement | Weekly Update | Next Step)
    Section 5: Key Dates Next Week
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from context_store import list_weekly_digest_subscriptions
from daily_digest import _digest_today, _plane_get_paginated
from m365_connector import M365ConnectorClient, is_m365_configured, redact_crm_financials
from mcp_agent import (
    DEFAULT_CLAUDE_EFFORT,
    DEFAULT_CLAUDE_MODEL,
    FALLBACK_CLAUDE_MODEL,
    _call_anthropic_with_fallback,
    resolve_plane_api_credential,
)
from teams_auth import send_teams_activity

logger = logging.getLogger("max_bot.presales_digest")


def _fmt_short_date(d: dt.date) -> str:
    """Format a date like 'Fri 4 Dec' (matching executive digest style without leading zeros)."""
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


def _next_thursday(after_date: dt.date) -> dt.date:
    """Return the next Thursday strictly after `after_date`."""
    days_ahead = (3 - after_date.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return after_date + dt.timedelta(days=days_ahead)


def _strip_em_dashes(text: str) -> str:
    return (text or "").replace("\u2014", " - ").replace("\u2013", " to ")


def _parse_iso_date(raw: Any) -> dt.date | None:
    s = str(raw or "").strip()[:10]
    if not s or len(s) < 10:
        return None
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        return None


def _collect_plane_snapshot(
    *,
    owner_email: str,
    workspace_slug: str,
    start_date: dt.date,
    end_date: dt.date,
) -> dict[str, Any]:
    """Gather recent and active projects, work items, meetings, and boards from Osiris (Plane)."""
    base_url = (os.environ.get("PLANE_BASE_URL") or "https://d3go7t1io89c7p.cloudfront.net").strip()
    slug = (workspace_slug or os.environ.get("PLANE_WORKSPACE_SLUG") or "de-presales").strip()
    api_key = resolve_plane_api_credential(owner_email)

    projects = _plane_get_paginated(base_url, f"/api/v1/workspaces/{slug}/projects/", api_key, {"per_page": 100})
    proj_by_id = {str(p.get("id")): p for p in projects if isinstance(p, dict)}

    members = _plane_get_paginated(base_url, f"/api/v1/workspaces/{slug}/members/", api_key, {"per_page": 100})
    member_by_id: dict[str, str] = {}
    for m in members:
        if not isinstance(m, dict):
            continue
        uid = str(m.get("id") or "")
        full = f"{m.get('first_name') or ''} {m.get('last_name') or ''}".strip() or str(m.get("display_name") or "")
        if uid and full:
            member_by_id[uid] = full

    def _compact_item(item: dict[str, Any]) -> dict[str, Any]:
        proj = proj_by_id.get(str(item.get("project") or ""), {})
        ident = str(proj.get("identifier") or "ITEM").upper()
        seq = item.get("sequence_id")
        key = f"{ident}-{seq}" if seq is not None else str(item.get("id") or "")[:8]
        owners = [member_by_id[str(uid)] for uid in (item.get("assignees") or []) if str(uid) in member_by_id]
        lead_name = member_by_id.get(str(item.get("lead") or ""), "")
        state_detail = item.get("state_detail") or {}
        state_name = state_detail.get("name") if isinstance(state_detail, dict) else ""
        desc = re.sub(r"<[^>]+>", " ", str(item.get("description_html") or item.get("description_stripped") or ""))
        desc = re.sub(r"\s+", " ", desc).strip()[:220]
        return {
            "key": key,
            "project": str(proj.get("name") or ident),
            "project_id": ident,
            "name": str(item.get("name") or "").strip(),
            "priority": str(item.get("priority") or "none"),
            "state": state_name or str(item.get("state") or "")[:12],
            "owners": owners,
            "lead": lead_name,
            "target_date": str(item.get("target_date") or "")[:10],
            "updated_at": str(item.get("updated_at") or "")[:10],
            "completed_at": str(item.get("completed_at") or "")[:10],
            "snippet": desc,
        }

    open_raw = _plane_get_paginated(
        base_url,
        f"/api/v1/workspaces/{slug}/work-items/",
        api_key,
        {"pql": "stateGroup IN openStates()", "per_page": 100, "order_by": "-updated_at"},
        max_pages=4,
    )
    closed_raw = _plane_get_paginated(
        base_url,
        f"/api/v1/workspaces/{slug}/work-items/",
        api_key,
        {"pql": "stateGroup IN closedStates()", "per_page": 100, "order_by": "-updated_at"},
        max_pages=2,
    )

    next_week_end = end_date + dt.timedelta(days=10)
    active_items: list[dict[str, Any]] = []
    upcoming_items: list[dict[str, Any]] = []
    for raw in open_raw:
        if not isinstance(raw, dict):
            continue
        upd = _parse_iso_date(raw.get("updated_at"))
        due = _parse_iso_date(raw.get("target_date"))
        entry = _compact_item(raw)
        if (upd and upd >= start_date) or (due and due <= next_week_end) or len(active_items) < 40:
            active_items.append(entry)
        if due and end_date <= due <= next_week_end:
            upcoming_items.append(entry)

    recently_completed: list[dict[str, Any]] = []
    for raw in closed_raw:
        if not isinstance(raw, dict):
            continue
        comp = _parse_iso_date(raw.get("completed_at")) or _parse_iso_date(raw.get("updated_at"))
        if comp and comp >= start_date:
            recently_completed.append(_compact_item(raw))

    # Optional: Meetings & Boards updated in window
    recent_meetings: list[dict[str, Any]] = []
    try:
        meetings_raw = _plane_get_paginated(
            base_url, f"/api/v1/workspaces/{slug}/meetings/", api_key, {"per_page": 30}, max_pages=1
        )
        for mt in meetings_raw[:20]:
            if not isinstance(mt, dict):
                continue
            mdate = _parse_iso_date(mt.get("updated_at") or mt.get("created_at"))
            if mdate and mdate >= start_date:
                recent_meetings.append(
                    {
                        "title": str(mt.get("title") or "Meeting"),
                        "date": str(mt.get("created_at") or "")[:10],
                        "summary": str(mt.get("summary") or "")[:350],
                        "visibility": str(mt.get("visibility") or "public"),
                    }
                )
    except Exception as exc:
        logger.debug("Meetings fetch skipped for weekly digest: %s", exc)

    recent_boards: list[dict[str, Any]] = []
    try:
        boards_raw = _plane_get_paginated(
            base_url, f"/api/v1/workspaces/{slug}/boards/", api_key, {"per_page": 30}, max_pages=1
        )
        for bd in boards_raw[:20]:
            if not isinstance(bd, dict):
                continue
            bdate = _parse_iso_date(bd.get("updated_at") or bd.get("created_at"))
            if bdate and bdate >= start_date:
                recent_boards.append(
                    {
                        "title": str(bd.get("title") or bd.get("name") or "Board"),
                        "updated_at": str(bd.get("updated_at") or "")[:10],
                    }
                )
    except Exception as exc:
        logger.debug("Boards fetch skipped for weekly digest: %s", exc)

    return {
        "ok": True,
        "workspace_slug": slug,
        "projects": [
            {"identifier": p.get("identifier"), "name": p.get("name"), "description": str(p.get("description") or "")[:140]}
            for p in projects
            if isinstance(p, dict)
        ],
        "recently_completed_items": recently_completed[:50],
        "active_open_items": active_items[:80],
        "upcoming_due_items": upcoming_items[:30],
        "recent_meetings": recent_meetings[:15],
        "recent_boards": recent_boards[:15],
    }


def _compact_teams_messages(raw: Any) -> list[dict[str, Any]]:
    items = raw if isinstance(raw, list) else (raw.get("messages") or raw.get("results") or raw.get("items") or []) if isinstance(raw, dict) else []
    out: list[dict[str, Any]] = []
    for msg in items[:180]:
        if not isinstance(msg, dict):
            continue
        text = re.sub(r"<[^>]+>", " ", str(msg.get("content") or msg.get("text") or msg.get("body") or ""))
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        out.append(
            {
                "chat": str(msg.get("chat_name") or msg.get("topic") or msg.get("conversation_name") or msg.get("channel") or "")[:80],
                "sender": str(msg.get("sender") or msg.get("from") or msg.get("author") or "")[:60],
                "ts": str(msg.get("timestamp") or msg.get("created_at") or msg.get("time") or "")[:16],
                "snippet": text[:240],
            }
        )
    return out


def _compact_outlook_emails(raw: Any) -> list[dict[str, Any]]:
    items = raw if isinstance(raw, list) else (raw.get("emails") or raw.get("messages") or raw.get("results") or raw.get("value") or []) if isinstance(raw, dict) else []
    out: list[dict[str, Any]] = []
    for em in items[:100]:
        if not isinstance(em, dict):
            continue
        subj = str(em.get("subject") or "").strip()
        preview = re.sub(r"\s+", " ", str(em.get("bodyPreview") or em.get("preview") or em.get("snippet") or "")).strip()
        sender = em.get("sender") or em.get("from") or ""
        if isinstance(sender, dict):
            sender = (sender.get("emailAddress") or {}).get("name") or (sender.get("emailAddress") or {}).get("address") or ""
        out.append(
            {
                "subject": subj[:140],
                "from": str(sender)[:70],
                "date": str(em.get("receivedDateTime") or em.get("date") or em.get("received_at") or "")[:16],
                "preview": preview[:220],
            }
        )
    return out


def _compact_calendar_events(raw: Any) -> list[dict[str, Any]]:
    items = raw if isinstance(raw, list) else (raw.get("events") or raw.get("results") or raw.get("value") or []) if isinstance(raw, dict) else []
    out: list[dict[str, Any]] = []
    for ev in items[:60]:
        if not isinstance(ev, dict):
            continue
        start = ev.get("start")
        if isinstance(start, dict):
            start = start.get("dateTime") or start.get("date") or ""
        out.append(
            {
                "subject": str(ev.get("subject") or ev.get("title") or "")[:120],
                "start": str(start or "")[:16],
                "organizer": str(ev.get("organizer") or "")[:60],
            }
        )
    return out


def _compact_onecrm_opportunities(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict):
        items = raw.get("opportunities") or raw.get("content") or raw.get("results") or raw.get("items") or []
    elif isinstance(raw, list):
        items = raw
    else:
        items = []
    out: list[dict[str, Any]] = []
    for opp in items[:45]:
        if not isinstance(opp, dict):
            continue
        out.append(
            {
                "account": str(opp.get("accountName") or opp.get("account") or "")[:80],
                "name": str(opp.get("opportunityName") or opp.get("name") or "")[:100],
                "stage": str(opp.get("stageName") or opp.get("stage") or "")[:40],
                "value": opp.get("dealValue") or opp.get("amount") or opp.get("estimatedValue") or "",
                "close_date": str(opp.get("expectedCloseDate") or opp.get("closeDate") or "")[:10],
                "owner": str(opp.get("opportunityOwnerName") or opp.get("owner") or "")[:50],
                "practice": str(opp.get("practiceName") or opp.get("practice") or "")[:40],
                "updated": str(opp.get("modifiedDate") or opp.get("updatedAt") or "")[:10],
            }
        )
    return out


def _collect_m365_snapshot(days: int, redact_financials: bool = False) -> dict[str, Any]:
    """Safely collect read-only Outlook, Teams, Calendar, and OneCRM signals under presales_weekly_digest mode."""
    if not is_m365_configured():
        return {
            "configured": False,
            "m365_healthy": False,
            "onecrm_healthy": False,
            "freshness_notes": ["Outlook/Teams/OneCRM connector is not configured on this Lambda."],
            "teams_messages": [],
            "outlook_emails": [],
            "calendar_events": [],
            "onecrm_opportunities": [],
        }

    client = M365ConnectorClient(
        mode="presales_weekly_digest",
        force_redact_financials=redact_financials,
    )
    since_hours = max(24, min(days * 24, 21 * 24))
    freshness_notes: list[str] = []

    def _safe_call(tool_name: str, args: dict[str, Any]) -> tuple[Any, str | None]:
        try:
            return client.call_tool_sync(tool_name, args), None
        except Exception as exc:
            return None, str(exc)

    # First check token health in parallel so we skip doomed calls cleanly and record exact freshness status
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_m365 = pool.submit(_safe_call, "m365_token_status", {})
        f_crm = pool.submit(_safe_call, "osione_token_status", {})
        m365_status, m365_status_err = f_m365.result()
        crm_status, crm_status_err = f_crm.result()

    m365_ok = bool(isinstance(m365_status, dict) and (m365_status.get("healthy") or (m365_status.get("graph_api") or {}).get("ok") or (m365_status.get("outlook_api") or {}).get("ok")))
    crm_ok = bool(isinstance(crm_status, dict) and (crm_status.get("healthy") or (crm_status.get("onecrm_api") or {}).get("ok")))

    if not m365_ok:
        freshness_notes.append(
            "Outlook and Teams connector tokens are currently expired (run /m365-refresh to include Outlook emails, Teams chats, and Calendar in the next digest)."
        )
    if not crm_ok:
        freshness_notes.append("OneCRM pipeline figures could not be refreshed (token issue).")

    teams_msgs: list[dict[str, Any]] = []
    emails: list[dict[str, Any]] = []
    cal_events: list[dict[str, Any]] = []
    opps: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=4) as pool:
        fut_teams = pool.submit(_safe_call, "get_teams_messages", {"since_hours": since_hours, "limit": 200}) if m365_ok else None
        fut_emails = pool.submit(_safe_call, "get_outlook_emails", {"since_hours": since_hours, "limit": 100, "include_body": False}) if m365_ok else None
        fut_cal = pool.submit(_safe_call, "get_calendar_events", {"days_past": days, "days_ahead": 7}) if m365_ok else None
        fut_crm = pool.submit(_safe_call, "onecrm_get_opportunities", {"page": 0, "size": 40}) if crm_ok else None

        if fut_teams:
            res, err = fut_teams.result()
            if res and not err:
                teams_msgs = _compact_teams_messages(res)
            elif err:
                freshness_notes.append(f"Teams chats fetch partial/unavailable ({err[:90]}).")
        if fut_emails:
            res, err = fut_emails.result()
            if res and not err:
                emails = _compact_outlook_emails(res)
            elif err:
                freshness_notes.append(f"Outlook email fetch partial/unavailable ({err[:90]}).")
        if fut_cal:
            res, err = fut_cal.result()
            if res and not err:
                cal_events = _compact_calendar_events(res)
            elif err:
                freshness_notes.append(f"Calendar fetch partial/unavailable ({err[:90]}).")
        if fut_crm:
            res, err = fut_crm.result()
            if res and not err:
                opps = _compact_onecrm_opportunities(res)
            elif err:
                freshness_notes.append(f"OneCRM opportunities fetch unavailable ({err[:90]}).")

    return {
        "configured": True,
        "m365_healthy": m365_ok,
        "onecrm_healthy": crm_ok,
        "freshness_notes": freshness_notes,
        "teams_messages": teams_msgs,
        "outlook_emails": emails,
        "calendar_events": cal_events,
        "onecrm_opportunities": opps,
    }


def collect_presales_digest_sources(
    *,
    owner_email: str = "",
    workspace_slug: str = "",
    days: int = 7,
    today: dt.date | None = None,
    redact_financials: bool = False,
) -> dict[str, Any]:
    """Collect Osiris (Plane) + M365 Outlook/Teams/Calendar + OneCRM signals in parallel."""
    end_date = today or _digest_today()
    window_days = max(1, min(int(days or 7), 21))
    start_date = end_date - dt.timedelta(days=window_days)
    next_thu = _next_thursday(end_date)

    eff_owner = (owner_email or os.environ.get("MAX_DIGEST_OWNER_EMAIL") or "sdoddi@osius.com").strip()
    eff_slug = (workspace_slug or os.environ.get("PLANE_WORKSPACE_SLUG") or "de-presales").strip()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_plane = pool.submit(
            _collect_plane_snapshot,
            owner_email=eff_owner,
            workspace_slug=eff_slug,
            start_date=start_date,
            end_date=end_date,
        )
        f_m365 = pool.submit(_collect_m365_snapshot, window_days, redact_financials)

        try:
            plane_data = f_plane.result()
        except Exception as exc:
            logger.exception("Plane source collection failed for presales weekly digest")
            plane_data = {"ok": False, "error": str(exc)}

        try:
            m365_data = f_m365.result()
        except Exception as exc:
            logger.exception("M365 source collection failed for presales weekly digest")
            m365_data = {
                "configured": False,
                "m365_healthy": False,
                "onecrm_healthy": False,
                "freshness_notes": [f"M365 connector error: {exc}"],
                "teams_messages": [],
                "outlook_emails": [],
                "calendar_events": [],
                "onecrm_opportunities": [],
            }

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "start_label": _fmt_short_date(start_date),
        "end_label": _fmt_short_date(end_date),
        "next_thursday_label": _fmt_short_date(next_thu),
        "days": window_days,
        "plane": plane_data,
        "m365": m365_data,
    }


def _build_weekly_digest_prompt(
    sources: dict[str, Any],
    greeting: str = "",
    redact_financials: bool = False,
) -> tuple[str, str]:
    greeting_instruction = (
        f"Start the very first line with `{greeting.strip()}` followed by a newline, then the opening update line."
        if greeting.strip()
        else "Do NOT add a personal greeting line; start directly with the opening update line."
    )
    financial_rule = (
        "\n- PUBLIC FORUM FINANCIAL RESTRICTION (CRITICAL): This digest is being posted in a shared group chat. "
        "Do NOT include ANY dollar amounts, contract values, deal sizes, costs, budgets, rates, margins, or currency numbers anywhere in the output."
        if redact_financials
        else ""
    )

    system_prompt = f"""You are **Max**, OSI Digital's Digital Engineering (DE) Presales Executive Assistant.
Your job is to synthesize live data from **Osiris (Plane)**, **Microsoft Outlook**, **Microsoft Teams**, **Calendar**, and **OneCRM** into an executive **Presales Weekly Digest** matching the exact 5-section format used by DE leadership.

STRICT FORMATTING REQUIREMENTS:
1. {greeting_instruction}
2. Opening line: `Here is our presales update for {sources['start_label']} to {sources['end_label']} (IST).`
3. Use EXACTLY these 5 sections and headings in Markdown:
   - `**Section 1: Executive Snapshot**`
     - `**Wins & Major Moves**` (concise bullet list: `- **Account / Deal:** what closed, shipped, or moved with dates`)
     - `**Active Delivery**` (concise bullet list of active client engagements and concrete milestones achieved)
     - `**New Pipeline**` (concise bullet list of new RFPs, RFQs, proposals, demos, and Opportunity Radar highlights)
     - `**Needs Your Input**` (concise bullet list of executive decisions, approvals, blockers, or overdue reviews needing leadership attention)
   - `**Section 2: Presales Updates**`
     - Markdown table with columns: `| Account | Status | Weekly Update | Next Step |`
     - Status values like `Active`, `New`, `Closed`, `At Risk`, `On Hold`.
     - Immediately below the table, include ONE concise plain sentence noting any quiet/no-activity accounts AND any data-freshness note from `m365.freshness_notes` (if any connector token was expired or unavailable, report that transparently!).
   - `**Section 3: Initiatives**`
     - Markdown table with columns: `| Initiative | Weekly Update | Next Step |` (internal DE initiatives such as PRISM / Presync, DE AI Enablement, OneScan, Osiris / Max Bot, Opportunity Radar, DE 2027 Growth Plan, etc. that appear in the data).
   - `**Section 4: Delivery**`
     - Markdown table with columns: `| Engagement | Weekly Update | Next Step |` (active delivery projects such as Genomic Life, JS Unitrade / EIS, SSP ProcureAI, UEI OneScan, or other active delivery projects in Osiris/M365).
   - `**Section 5: Key Dates Next Week**`
     - Concise bullet list grouped by day/date (e.g. `- **Mon 21 Dec:** ...`) drawn from upcoming Osiris target dates, calendar events, and next steps.
     - Always end Section 5 with: `- **{sources['next_thursday_label']}:** Next regular presales update`

STRICT ACCURACY & PRIVACY RULES:
- Ground EVERY fact, account, deal value, date, and name strictly in the provided JSON data. NEVER invent accounts, dollar values, or events that are not in the data! If a subsection has no items in the data, write one honest bullet like `- No major updates recorded in this window.`
- PRIVACY SANITIZATION (CRITICAL): The M365 data comes from Srikanth's private Outlook and Teams connector. Summarize ONLY high-level business presales, initiative, and delivery updates. NEVER include verbatim private 1:1 chat quotes, personal/HR/compensation/leave discussions, phone numbers, credentials, or sensitive personal messages.{financial_rule}
- STYLE: Crisp, executive, factual, scannable in Microsoft Teams. NEVER use em dashes (U+2014); use commas, colons, semicolons, parentheses, or standard hyphens only."""

    # Compact payload so it comfortably fits within prompt limits
    compact_payload = json.dumps(sources, separators=(",", ":"), default=str)
    if len(compact_payload) > 95000:
        compact_payload = compact_payload[:95000] + "...[truncated]"

    user_prompt = (
        f"Generate the 5-section Presales Weekly Digest for {sources['start_label']} to {sources['end_label']} (IST) "
        f"using the live multi-source snapshot below:\n\n{compact_payload}"
    )
    return system_prompt, user_prompt


def generate_presales_weekly_digest(
    *,
    owner_email: str = "",
    workspace_slug: str = "",
    days: int = 7,
    greeting: str = "",
    today: dt.date | None = None,
    sources_override: dict[str, Any] | None = None,
    redact_financials: bool = False,
) -> dict[str, Any]:
    """Collect multi-source data and synthesize the 5-section Presales Weekly Digest with Claude."""
    sources = sources_override or collect_presales_digest_sources(
        owner_email=owner_email,
        workspace_slug=workspace_slug,
        days=days,
        today=today,
        redact_financials=redact_financials,
    )
    if redact_financials and sources_override is not None:
        sources = {**sources, "m365": redact_crm_financials(sources.get("m365") or {})}

    api_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured on Max Lambda")

    preferred_model = (os.environ.get("MAX_CLAUDE_MODEL") or DEFAULT_CLAUDE_MODEL).strip()
    effort = (os.environ.get("MAX_CLAUDE_EFFORT") or DEFAULT_CLAUDE_EFFORT).strip().lower()
    model_candidates = [preferred_model]
    for fallback in (DEFAULT_CLAUDE_MODEL, FALLBACK_CLAUDE_MODEL, "claude-sonnet-5"):
        if fallback not in model_candidates:
            model_candidates.append(fallback)

    system_prompt, user_prompt = _build_weekly_digest_prompt(
        sources,
        greeting=greeting,
        redact_financials=redact_financials,
    )

    import anthropic

    client = anthropic.Anthropic(api_key=api_key, timeout=90.0)
    resp, model_used = _call_anthropic_with_fallback(
        client=client,
        model_candidates=model_candidates,
        system_prompt=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        tools=[],
        effort=effort,
        max_tokens=4096,
    )

    text_parts = [
        block.text.strip()
        for block in resp.content
        if getattr(block, "type", "") == "text" and getattr(block, "text", "").strip()
    ]
    markdown = _strip_em_dashes("\n\n".join(text_parts).strip())

    plane_info = sources.get("plane") or {}
    m365_info = sources.get("m365") or {}
    return {
        "markdown": markdown,
        "model": model_used,
        "window": {
            "start_date": sources["start_date"],
            "end_date": sources["end_date"],
            "days": sources["days"],
        },
        "sources_summary": {
            "plane_ok": bool(plane_info.get("ok")),
            "plane_open_items": len(plane_info.get("active_open_items") or []),
            "plane_completed_items": len(plane_info.get("recently_completed_items") or []),
            "plane_meetings": len(plane_info.get("recent_meetings") or []),
            "m365_configured": bool(m365_info.get("configured")),
            "m365_healthy": bool(m365_info.get("m365_healthy")),
            "onecrm_healthy": bool(m365_info.get("onecrm_healthy")),
            "teams_messages": len(m365_info.get("teams_messages") or []),
            "outlook_emails": len(m365_info.get("outlook_emails") or []),
            "calendar_events": len(m365_info.get("calendar_events") or []),
            "onecrm_opportunities": len(m365_info.get("onecrm_opportunities") or []),
            "freshness_notes": m365_info.get("freshness_notes") or [],
        },
    }


def run_scheduled_weekly_digests(
    *,
    dry_run: bool = False,
    days: int = 7,
    target_conversation_id: str = "",
    greeting: str = "",
) -> dict[str, Any]:
    """Generate and proactively post the Thursday Presales Weekly Digest to subscribed chats."""
    subs = list_weekly_digest_subscriptions()
    if target_conversation_id:
        subs = [
            s
            for s in subs
            if str(s.get("target_conversation_id") or s.get("ts_id") or "") == target_conversation_id
        ]

    # For dry_run previews without any subscription yet, still generate the digest cleanly!
    if not subs:
        if dry_run:
            digest = generate_presales_weekly_digest(days=days, greeting=greeting)
            return {
                "dry_run": True,
                "subscriptions_processed": 0,
                "results": [
                    {
                        "conversation_id": "preview",
                        "posted": False,
                        "model": digest["model"],
                        "sources_summary": digest["sources_summary"],
                        "preview": digest["markdown"],
                    }
                ],
            }
        return {"dry_run": False, "subscriptions_processed": 0, "results": []}

    app_id = (os.environ.get("TEAMS_BOT_APP_ID") or "").strip()
    app_password = (os.environ.get("TEAMS_BOT_APP_PASSWORD") or "").strip()

    # Collect multi-source snapshot ONCE and reuse across subscriptions (saves API & LLM calls)
    shared_sources = collect_presales_digest_sources(days=days)
    cached_by_greeting: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []

    for sub in subs:
        conv_id = str(sub.get("target_conversation_id") or sub.get("ts_id") or "").strip()
        service_url = str(sub.get("service_url") or "https://smba.trafficmanager.net/amer/").strip()
        tenant_id = str(sub.get("tenant_id") or os.environ.get("TEAMS_BOT_TENANT_ID") or "").strip()
        eff_greeting = greeting or str(sub.get("greeting") or "")
        is_group_chat = conv_id.startswith("19:")
        cache_key = f"{eff_greeting}|{'redacted' if is_group_chat else 'full'}"
        try:
            if cache_key not in cached_by_greeting:
                cached_by_greeting[cache_key] = generate_presales_weekly_digest(
                    days=days,
                    greeting=eff_greeting,
                    sources_override=shared_sources,
                    redact_financials=is_group_chat,
                )
            digest = cached_by_greeting[cache_key]
            if not dry_run:
                payload = {
                    "type": "message",
                    "textFormat": "markdown",
                    "text": digest["markdown"],
                    "from": {
                        "id": str(sub.get("bot_id") or f"28:{app_id}"),
                        "name": str(sub.get("bot_name") or "Max"),
                    },
                    "conversation": {"id": conv_id},
                }
                send_teams_activity(
                    service_url=service_url,
                    conversation_id=conv_id,
                    payload=payload,
                    app_id=app_id,
                    app_password=app_password,
                    tenant_id=tenant_id,
                )
            results.append(
                {
                    "conversation_id": conv_id,
                    "conversation_name": sub.get("conversation_name", ""),
                    "posted": not dry_run,
                    "model": digest["model"],
                    "sources_summary": digest["sources_summary"],
                    "preview": digest["markdown"] if dry_run else "",
                }
            )
        except Exception as exc:
            logger.exception("Presales weekly digest failed for %s", conv_id)
            results.append({"conversation_id": conv_id, "posted": False, "error": str(exc)})

    return {
        "dry_run": dry_run,
        "subscriptions_processed": len(results),
        "results": results,
    }
