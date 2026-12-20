"""Proactive daily deadline digest (Overdue, Due Today, Due Tomorrow) for Microsoft Teams group chats.

Triggered by AWS EventBridge at 9:00 AM IST and 4:00 PM IST every day (or on demand
via `@Max digest now` / `POST /digest/run`). Queries Osiris `/api/v1/workspaces/<slug>/work-items/`
using server-side PQL with zero LLM token cost and posts a clean, clickable Teams summary.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from context_store import list_digest_subscriptions
from mcp_agent import resolve_plane_api_credential
from teams_auth import send_teams_activity

logger = logging.getLogger("max_bot.daily_digest")

PRIORITY_RANK = {"urgent": 0, "high": 1, "medium": 2, "low": 3, "none": 4, "": 5}
PRIORITY_BADGE = {
    "urgent": "URGENT",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
    "none": "None",
}


def _digest_today() -> dt.date:
    tz_name = (os.environ.get("MAX_DIGEST_TIMEZONE") or "Asia/Kolkata").strip()
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    return dt.datetime.now(tz).date()


def _plane_get_paginated(
    base_url: str,
    path: str,
    api_key: str,
    params: dict[str, Any] | None = None,
    max_pages: int = 8,
) -> list[dict[str, Any]]:
    headers = {"X-Api-Key": api_key, "Accept": "application/json"}
    results: list[dict[str, Any]] = []
    cursor = ""
    base_params = dict(params or {})

    for _ in range(max_pages):
        req_params = dict(base_params)
        if cursor:
            req_params["cursor"] = cursor
        resp = None
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = httpx.get(
                    f"{base_url.rstrip('/')}{path}",
                    headers=headers,
                    params=req_params,
                    timeout=25.0,
                    follow_redirects=True,
                )
                if resp.status_code in (502, 503, 504) and attempt < 2:
                    logger.warning("Plane API transient %s on %s (attempt %d), retrying...", resp.status_code, path, attempt + 1)
                    time.sleep(1.0 * (attempt + 1))
                    continue
                resp.raise_for_status()
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise
        if last_exc is not None or resp is None:
            raise last_exc or RuntimeError(f"Plane API request failed for {path}")
        data = resp.json()
        if isinstance(data, list):
            results.extend(data)
            break
        page_items = data.get("results") or []
        results.extend(page_items)
        if not data.get("next_page_results") or not data.get("next_cursor"):
            break
        cursor = str(data["next_cursor"])
    return results


def fetch_due_work_items(
    *,
    owner_email: str,
    workspace_slug: str = "",
    project_identifiers: list[str] | None = None,
    today: dt.date | None = None,
) -> dict[str, Any]:
    """Query Osiris for all open tickets overdue, due today, or due tomorrow."""
    base_url = (os.environ.get("PLANE_BASE_URL") or "https://d3go7t1io89c7p.cloudfront.net").strip()
    slug = (workspace_slug or os.environ.get("PLANE_WORKSPACE_SLUG") or "de-presales").strip()
    api_key = resolve_plane_api_credential(owner_email)

    ref_today = today or _digest_today()
    ref_tomorrow = ref_today + dt.timedelta(days=1)

    # Fetch projects & workspace members to map UUIDs -> human names & identifiers
    projects = _plane_get_paginated(base_url, f"/api/v1/workspaces/{slug}/projects/", api_key, {"per_page": 100})
    proj_by_id = {str(p.get("id")): p for p in projects if isinstance(p, dict)}

    members = _plane_get_paginated(base_url, f"/api/v1/workspaces/{slug}/members/", api_key, {"per_page": 100})
    member_name_by_id: dict[str, str] = {}
    for m in members:
        if not isinstance(m, dict):
            continue
        uid = str(m.get("id") or "")
        first = str(m.get("first_name") or "").strip()
        last = str(m.get("last_name") or "").strip()
        display = str(m.get("display_name") or "").strip()
        email = str(m.get("email") or "").strip()
        full = f"{first} {last}".strip() or display or email.split("@")[0]
        if uid:
            member_name_by_id[uid] = full

    # Single workspace-wide server-side PQL query: all open work items due on or before tomorrow
    pql = f'stateGroup IN openStates() AND dueDate <= "{ref_tomorrow.isoformat()}"'
    items = _plane_get_paginated(
        base_url,
        f"/api/v1/workspaces/{slug}/work-items/",
        api_key,
        {"pql": pql, "per_page": 100, "order_by": "target_date"},
    )

    allowed_idents = {p.strip().upper() for p in (project_identifiers or []) if p and p.strip()}

    overdue: list[dict[str, Any]] = []
    due_today: list[dict[str, Any]] = []
    due_tomorrow: list[dict[str, Any]] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        raw_due = str(item.get("target_date") or "").strip()[:10]
        if not raw_due:
            continue
        try:
            due_date = dt.date.fromisoformat(raw_due)
        except ValueError:
            continue

        proj = proj_by_id.get(str(item.get("project") or ""), {})
        ident = str(proj.get("identifier") or "ITEM").upper()
        if allowed_idents and ident not in allowed_idents:
            continue

        seq = item.get("sequence_id")
        key = f"{ident}-{seq}" if seq is not None else str(item.get("id") or "")[:8]
        url = f"{base_url.rstrip('/')}/{slug}/browse/{key}/" if seq is not None else f"{base_url.rstrip('/')}/{slug}/"

        assignee_ids = item.get("assignees") or []
        assignees = [member_name_by_id.get(str(uid), "") for uid in assignee_ids if member_name_by_id.get(str(uid))]
        lead_name = member_name_by_id.get(str(item.get("lead") or ""), "") if item.get("lead") else ""
        if assignees:
            owner_label = ", ".join(assignees)
        elif lead_name:
            owner_label = f"{lead_name} (Lead)"
        else:
            owner_label = "Unassigned"

        priority = str(item.get("priority") or "none").lower()
        entry = {
            "key": key,
            "name": str(item.get("name") or "Untitled").strip(),
            "project_name": str(proj.get("name") or ident),
            "project_identifier": ident,
            "priority": priority,
            "priority_rank": PRIORITY_RANK.get(priority, 5),
            "assignees": assignees,
            "lead": lead_name,
            "owner": owner_label,
            "due_date": due_date,
            "days_overdue": max(0, (ref_today - due_date).days),
            "url": url,
        }

        if due_date < ref_today:
            overdue.append(entry)
        elif due_date == ref_today:
            due_today.append(entry)
        elif due_date == ref_tomorrow:
            due_tomorrow.append(entry)

    overdue.sort(key=lambda x: (x["priority_rank"], -x["days_overdue"], x["key"]))
    due_today.sort(key=lambda x: (x["priority_rank"], x["key"]))
    due_tomorrow.sort(key=lambda x: (x["priority_rank"], x["key"]))

    return {
        "today": ref_today,
        "tomorrow": ref_tomorrow,
        "overdue": overdue,
        "due_today": due_today,
        "due_tomorrow": due_tomorrow,
        "workspace_slug": slug,
        "base_url": base_url,
    }


def _group_digest_by_assignee(digest: dict[str, Any]) -> list[tuple[str, list[tuple[int, dict[str, Any]]]]]:
    """Group due_today (0), overdue (1), and due_tomorrow (2) items by assignee, with Unassigned last."""
    tagged_items: list[tuple[int, dict[str, Any]]] = []
    for it in digest["due_today"]:
        tagged_items.append((0, it))
    for it in digest["overdue"]:
        tagged_items.append((1, it))
    for it in digest["due_tomorrow"]:
        tagged_items.append((2, it))

    grouped: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for bucket, item in tagged_items:
        raw_assignees = item.get("assignees")
        if isinstance(raw_assignees, list):
            names = [str(n).strip() for n in raw_assignees if str(n).strip()]
        else:
            owner_str = str(item.get("owner") or "").strip()
            if not owner_str or owner_str.lower() == "unassigned" or owner_str.endswith("(Lead)"):
                names = []
            else:
                names = [p.strip() for p in owner_str.split(",") if p.strip()]
        if not names:
            names = ["Unassigned"]
        for person in names:
            grouped.setdefault(person, []).append((bucket, item))

    def _assignee_sort_key(pair: tuple[str, list[tuple[int, dict[str, Any]]]]) -> tuple[int, int, int, str]:
        person, entries = pair
        is_unassigned = 1 if person == "Unassigned" else 0
        best_prio = min(PRIORITY_RANK.get(str(e[1].get("priority") or "none").lower(), 5) for e in entries)
        return (is_unassigned, -len(entries), best_prio, person.lower())

    ordered: list[tuple[str, list[tuple[int, dict[str, Any]]]]] = []
    for person, entries in sorted(grouped.items(), key=_assignee_sort_key):
        entries.sort(
            key=lambda pair: (
                pair[0],
                PRIORITY_RANK.get(str(pair[1].get("priority") or "none").lower(), 5),
                -int(pair[1].get("days_overdue") or 0),
                str(pair[1].get("key") or ""),
            )
        )
        ordered.append((person, entries))
    return ordered


def _digest_header_text(today: dt.date, slot: str) -> tuple[str, str]:
    """Return (title, subtitle) for the deadline digest."""
    date_lbl = today.strftime("%a, %b %d")
    if slot == "morning":
        return f"Osiris 9:00 AM Deadline Check-in ({date_lbl})", "Good morning team! Open tickets grouped by assignee."
    if slot == "afternoon":
        return f"Osiris 4:00 PM Deadline Update ({date_lbl})", "Afternoon check-in! Open tickets grouped by assignee."
    return f"Osiris Deadline Digest ({date_lbl})", "Open tickets grouped by assignee."


def format_digest_adaptive_card(
    digest: dict[str, Any],
    slot: str = "morning",
    max_per_section: int = 12,
) -> dict[str, Any]:
    """Render a full-width Microsoft Teams Adaptive Card (1.4) with semantic color highlights.

    Color palette (adapts automatically to Teams Dark & Light themes):
    - Attention (Red): Overdue tickets, URGENT priority, and Unassigned heading
    - Warning (Amber): Due Today tickets and High priority
    - Accent (Blue): Due Tomorrow tickets and clickable ticket links
    - Good (Green): All-clear status when nothing is due
    """
    today: dt.date = digest["today"]
    overdue = digest["overdue"]
    due_today = digest["due_today"]
    due_tomorrow = digest["due_tomorrow"]
    total = len(overdue) + len(due_today) + len(due_tomorrow)
    title, subtitle = _digest_header_text(today, slot)

    body: list[dict[str, Any]] = [
        {
            "type": "Container",
            "style": "emphasis",
            "bleed": True,
            "items": [
                {
                    "type": "TextBlock",
                    "text": title,
                    "weight": "Bolder",
                    "size": "Large",
                    "wrap": True,
                },
                {
                    "type": "TextBlock",
                    "text": subtitle,
                    "isSubtle": True,
                    "spacing": "None",
                    "size": "Small",
                    "wrap": True,
                },
            ],
        }
    ]

    if total == 0:
        body.append(
            {
                "type": "Container",
                "style": "good",
                "spacing": "Medium",
                "items": [
                    {
                        "type": "TextBlock",
                        "text": "All clear! No open tickets are overdue, due today, or due tomorrow.",
                        "color": "Good",
                        "weight": "Bolder",
                        "wrap": True,
                    }
                ],
            }
        )
        return {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard",
            "version": "1.4",
            "msteams": {"width": "Full"},
            "body": body,
        }

    # 3-column colored KPI strip
    def _kpi_col(count: int, label: str, active_style: str, active_color: str) -> dict[str, Any]:
        is_active = count > 0
        return {
            "type": "Column",
            "width": "stretch",
            "style": active_style if is_active else "default",
            "padding": "Small",
            "items": [
                {
                    "type": "TextBlock",
                    "text": str(count),
                    "size": "ExtraLarge",
                    "weight": "Bolder",
                    "color": active_color if is_active else "Default",
                    "horizontalAlignment": "Center",
                    "spacing": "None",
                },
                {
                    "type": "TextBlock",
                    "text": label,
                    "size": "Small",
                    "weight": "Bolder" if is_active else "Default",
                    "color": active_color if is_active else "Default",
                    "isSubtle": not is_active,
                    "horizontalAlignment": "Center",
                    "spacing": "None",
                },
            ],
        }

    body.append(
        {
            "type": "ColumnSet",
            "spacing": "Medium",
            "columns": [
                _kpi_col(len(overdue), "Overdue", "attention", "Attention"),
                _kpi_col(len(due_today), "Due Today", "warning", "Warning"),
                _kpi_col(len(due_tomorrow), "Due Tomorrow", "accent", "Accent"),
            ],
        }
    )

    # Assignee groups
    for person, entries in _group_digest_by_assignee(digest):
        ov_cnt = sum(1 for b, _ in entries if b == 1)
        td_cnt = sum(1 for b, _ in entries if b == 0)
        tm_cnt = sum(1 for b, _ in entries if b == 2)

        badge_runs: list[dict[str, Any]] = []
        if td_cnt:
            badge_runs.append({"type": "TextRun", "text": f"{td_cnt} due today", "color": "Warning", "weight": "Bolder", "size": "Small"})
        if ov_cnt:
            if badge_runs:
                badge_runs.append({"type": "TextRun", "text": "  |  ", "isSubtle": True, "size": "Small"})
            badge_runs.append({"type": "TextRun", "text": f"{ov_cnt} overdue", "color": "Attention", "weight": "Bolder", "size": "Small"})
        if tm_cnt:
            if badge_runs:
                badge_runs.append({"type": "TextRun", "text": "  |  ", "isSubtle": True, "size": "Small"})
            badge_runs.append({"type": "TextRun", "text": f"{tm_cnt} due tomorrow", "color": "Accent", "weight": "Bolder", "size": "Small"})

        group_items: list[dict[str, Any]] = [
            {
                "type": "ColumnSet",
                "columns": [
                    {
                        "type": "Column",
                        "width": "stretch",
                        "items": [
                            {
                                "type": "TextBlock",
                                "text": f"{person} ({len(entries)})",
                                "weight": "Bolder",
                                "size": "Medium",
                                "color": "Attention" if person == "Unassigned" else "Default",
                                "wrap": True,
                            }
                        ],
                    },
                    {
                        "type": "Column",
                        "width": "auto",
                        "verticalContentAlignment": "Center",
                        "items": [
                            {
                                "type": "RichTextBlock",
                                "horizontalAlignment": "Right",
                                "inlines": badge_runs,
                            }
                        ],
                    },
                ],
            }
        ]

        for bucket, item in entries[:max_per_section]:
            left_inlines: list[dict[str, Any]] = [
                {
                    "type": "TextRun",
                    "text": item["key"],
                    "weight": "Bolder",
                    "color": "Accent",
                    "selectAction": {"type": "Action.OpenUrl", "url": item["url"]},
                },
                {"type": "TextRun", "text": f"  {item['name']}"},
            ]

            prio_key = str(item.get("priority") or "none").lower()
            if prio_key == "urgent":
                left_inlines.append({"type": "TextRun", "text": "  [URGENT]", "color": "Attention", "weight": "Bolder"})
            elif prio_key == "high":
                left_inlines.append({"type": "TextRun", "text": "  [High]", "color": "Warning", "weight": "Bolder"})

            if person == "Unassigned":
                lead_name = str(item.get("lead") or "").strip()
                if not lead_name and str(item.get("owner") or "").endswith("(Lead)"):
                    lead_name = str(item["owner"]).replace("(Lead)", "").strip()
                if lead_name:
                    left_inlines.append({"type": "TextRun", "text": f"  (Lead: {lead_name})", "isSubtle": True, "italic": True})

            due_str = item["due_date"].strftime("%b %d")
            if bucket == 0:
                right_inlines = [
                    {"type": "TextRun", "text": "Due Today", "color": "Warning", "weight": "Bolder", "size": "Small"},
                    {"type": "TextRun", "text": f" ({due_str})", "isSubtle": True, "size": "Small"},
                ]
            elif bucket == 1:
                right_inlines = [
                    {"type": "TextRun", "text": f"{item['days_overdue']}d overdue", "color": "Attention", "weight": "Bolder", "size": "Small"},
                    {"type": "TextRun", "text": f" (due {due_str})", "isSubtle": True, "size": "Small"},
                ]
            else:
                right_inlines = [
                    {"type": "TextRun", "text": "Due Tomorrow", "color": "Accent", "weight": "Bolder", "size": "Small"},
                    {"type": "TextRun", "text": f" ({due_str})", "isSubtle": True, "size": "Small"},
                ]

            group_items.append(
                {
                    "type": "ColumnSet",
                    "spacing": "Small",
                    "columns": [
                        {
                            "type": "Column",
                            "width": "stretch",
                            "items": [{"type": "RichTextBlock", "inlines": left_inlines}],
                        },
                        {
                            "type": "Column",
                            "width": "auto",
                            "verticalContentAlignment": "Center",
                            "items": [
                                {
                                    "type": "RichTextBlock",
                                    "horizontalAlignment": "Right",
                                    "inlines": right_inlines,
                                }
                            ],
                        },
                    ],
                }
            )

        if len(entries) > max_per_section:
            group_items.append(
                {
                    "type": "TextBlock",
                    "text": f"...and {len(entries) - max_per_section} more in Osiris",
                    "isSubtle": True,
                    "italic": True,
                    "size": "Small",
                    "spacing": "Small",
                }
            )

        body.append(
            {
                "type": "Container",
                "separator": True,
                "spacing": "Medium",
                "items": group_items,
            }
        )

    body.append(
        {
            "type": "TextBlock",
            "text": "Reply with @Max update <TICKET-ID> ... or @Max create a ticket for this to take action right here.",
            "separator": True,
            "spacing": "Medium",
            "isSubtle": True,
            "size": "Small",
            "wrap": True,
        }
    )

    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "msteams": {"width": "Full"},
        "body": body,
    }


def format_digest_summary(digest: dict[str, Any], slot: str = "morning") -> str:
    """Compact one-line summary used for Teams notifications and sidebar previews."""
    title, _ = _digest_header_text(digest["today"], slot)
    return (
        f"{title}: {len(digest['overdue'])} overdue | "
        f"{len(digest['due_today'])} due today | {len(digest['due_tomorrow'])} due tomorrow"
    )


def format_digest_markdown(
    digest: dict[str, Any],
    slot: str = "morning",
    max_per_section: int = 15,
    group_by: str = "assignee",
) -> str:
    """Render a crisp, executive-ready Microsoft Teams Markdown digest grouped by assignee (zero em dashes)."""
    today: dt.date = digest["today"]
    tomorrow: dt.date = digest["tomorrow"]
    overdue = digest["overdue"]
    due_today = digest["due_today"]
    due_tomorrow = digest["due_tomorrow"]

    if slot == "morning":
        header = f"Good morning team! **Osiris 9:00 AM Deadline Check-in ({today.strftime('%a, %b %d')})**"
    elif slot == "afternoon":
        header = f"Afternoon check-in! **Osiris 4:00 PM Deadline Update ({today.strftime('%a, %b %d')})**"
    else:
        header = f"**Osiris Deadline Digest ({today.strftime('%a, %b %d')})**"

    total = len(overdue) + len(due_today) + len(due_tomorrow)
    if total == 0:
        return (
            f"{header}\n\n"
            "All clear! No open tickets are overdue, due today, or due tomorrow."
        )

    lines = [
        header,
        "",
        f"**Summary:** {len(overdue)} overdue | {len(due_today)} due today | {len(due_tomorrow)} due tomorrow (grouped by assignee)",
        "",
    ]

    if group_by == "assignee":
        for person, entries in _group_digest_by_assignee(digest):
            lines.append(f"**{person} ({len(entries)})**")
            for bucket, item in entries[:max_per_section]:
                prio_key = str(item.get("priority") or "none").lower()
                prio_part = f" | **{PRIORITY_BADGE[prio_key]}**" if prio_key in ("urgent", "high") else ""
                if bucket == 0:
                    status_part = f"**Due Today** ({item['due_date'].strftime('%b %d')})"
                elif bucket == 1:
                    status_part = f"**{item['days_overdue']}d overdue** (due {item['due_date'].strftime('%b %d')})"
                else:
                    status_part = f"**Due Tomorrow** ({item['due_date'].strftime('%b %d')})"

                lead_part = ""
                if person == "Unassigned":
                    lead_name = str(item.get("lead") or "").strip()
                    if not lead_name and str(item.get("owner") or "").endswith("(Lead)"):
                        lead_name = str(item["owner"]).replace("(Lead)", "").strip()
                    if lead_name:
                        lead_part = f" | Lead: {lead_name}"

                lines.append(
                    f"- [**{item['key']}**]({item['url']}): {item['name']}{prio_part} | {status_part}{lead_part}"
                )
            if len(entries) > max_per_section:
                lines.append(f"- *...and {len(entries) - max_per_section} more in Osiris*")
            lines.append("")
    else:
        def _append_section(title: str, rows: list[dict[str, Any]], show_overdue: bool = False) -> None:
            if not rows:
                return
            lines.append(f"**{title} ({len(rows)})**")
            for item in rows[:max_per_section]:
                prio = PRIORITY_BADGE.get(item["priority"], item["priority"].title())
                extra = (
                    f" ({item['days_overdue']}d overdue, due {item['due_date'].strftime('%b %d')})"
                    if show_overdue
                    else f" (due {item['due_date'].strftime('%b %d')})"
                )
                lines.append(
                    f"- [**{item['key']}**]({item['url']}): {item['name']} | "
                    f"**{prio}** | Owner: {item['owner']}{extra}"
                )
            if len(rows) > max_per_section:
                lines.append(f"- *...and {len(rows) - max_per_section} more in Osiris*")
            lines.append("")

        _append_section("Due Today", due_today)
        _append_section(f"Due Tomorrow ({tomorrow.strftime('%a, %b %d')})", due_tomorrow)
        _append_section("Overdue", overdue, show_overdue=True)

    lines.append(
        "Reply with `@Max update <TICKET-ID> ...` or `@Max create a ticket for this` to take action right here."
    )
    return "\n".join(lines).strip()


def post_proactive_digest_to_subscription(
    sub: dict[str, Any],
    *,
    slot: str = "morning",
    dry_run: bool = False,
    skip_if_empty: bool = True,
) -> dict[str, Any]:
    """Build and proactively post the deadline digest into one subscribed Teams group chat."""
    app_id = (os.environ.get("TEAMS_BOT_APP_ID") or "").strip()
    app_password = (os.environ.get("TEAMS_BOT_APP_PASSWORD") or "").strip()
    tenant_id = str(sub.get("tenant_id") or os.environ.get("TEAMS_BOT_TENANT_ID") or "").strip()
    owner_email = str(
        sub.get("owner_email") or os.environ.get("MAX_DIGEST_OWNER_EMAIL") or "sdoddi@osius.com"
    ).strip()
    conv_id = str(sub.get("target_conversation_id") or sub.get("ts_id") or "").strip()
    service_url = str(sub.get("service_url") or "https://smba.trafficmanager.net/in/").strip()

    digest = fetch_due_work_items(
        owner_email=owner_email,
        project_identifiers=sub.get("project_identifiers") or None,
    )
    total = len(digest["overdue"]) + len(digest["due_today"]) + len(digest["due_tomorrow"])
    markdown = format_digest_markdown(digest, slot=slot)
    card = format_digest_adaptive_card(digest, slot=slot)
    summary = format_digest_summary(digest, slot=slot)

    if skip_if_empty and total == 0 and not dry_run:
        return {
            "conversation_id": conv_id,
            "posted": False,
            "reason": "no_due_items",
            "counts": {"overdue": 0, "due_today": 0, "due_tomorrow": 0},
        }

    if not dry_run:
        use_card = len(json.dumps(card).encode("utf-8")) <= 26000
        if use_card:
            payload: dict[str, Any] = {
                "type": "message",
                "summary": summary[:300],
                "attachments": [
                    {
                        "contentType": "application/vnd.microsoft.card.adaptive",
                        "content": card,
                    }
                ],
                "from": {
                    "id": str(sub.get("bot_id") or f"28:{app_id}"),
                    "name": str(sub.get("bot_name") or "Max"),
                },
                "conversation": {"id": conv_id},
            }
        else:
            payload = {
                "type": "message",
                "textFormat": "markdown",
                "text": markdown,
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

    return {
        "conversation_id": conv_id,
        "conversation_name": sub.get("conversation_name") or "",
        "posted": not dry_run,
        "counts": {
            "overdue": len(digest["overdue"]),
            "due_today": len(digest["due_today"]),
            "due_tomorrow": len(digest["due_tomorrow"]),
        },
        "preview": markdown if dry_run else markdown[:300],
        "card_size_bytes": len(json.dumps(card).encode("utf-8")),
    }


def run_scheduled_digests(
    *,
    slot: str = "morning",
    dry_run: bool = False,
    target_conversation_id: str = "",
) -> dict[str, Any]:
    """Run proactive digests across all enabled subscriptions (or one specific conversation_id)."""
    subs = list_digest_subscriptions()
    if target_conversation_id:
        subs = [
            s
            for s in subs
            if str(s.get("target_conversation_id") or s.get("ts_id") or "") == target_conversation_id
        ]

    outcomes: list[dict[str, Any]] = []
    for sub in subs:
        try:
            outcomes.append(
                post_proactive_digest_to_subscription(
                    sub,
                    slot=slot,
                    dry_run=dry_run,
                    skip_if_empty=(slot != "manual"),
                )
            )
        except Exception as exc:
            logger.exception("Failed posting digest to %s", sub.get("ts_id"))
            outcomes.append(
                {
                    "conversation_id": str(sub.get("ts_id") or ""),
                    "posted": False,
                    "error": str(exc),
                }
            )
    return {"slot": slot, "subscriptions_processed": len(subs), "results": outcomes}
