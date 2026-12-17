# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Microsoft Teams Bot Framework webhook endpoint (messages + URL link unfurling)."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

import pytz
from django.conf import settings
from django.db import transaction
from django.db.models import Case, Exists, F, IntegerField, OuterRef, Prefetch, Q, Sum, Value, When
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.bgtasks.teams_bot_task import process_teams_bot_message
from plane.db.models import (
    Issue,
    IssueAssignee,
    IssueWorkLog,
    ProjectMember,
    TimesheetActivity,
    TimesheetWeek,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.db.models.project import ROLE
from plane.db.models.state import StateGroup
from plane.db.models.timesheet import MINUTES_PER_DAY
from plane.throttles.teams_bot import TeamsBotRateThrottle
from plane.utils.exception_logger import log_exception
from plane.utils.oql import OqlError, compile_oql
from plane.utils.order_queryset import PRIORITY_ORDER, order_issue_queryset
from plane.utils.teams_bot import (
    TeamsBotAuthError,
    TeamsBotClient,
    build_empty_unfurl_response,
    build_help_card,
    build_issue_card,
    build_issue_list_card,
    build_link_unfurl_response,
    build_message_card,
    build_work_log_card,
    card_attachment,
    format_minutes,
    issue_key,
    is_valid_service_url,
    parse_bot_command,
    parse_osiris_issue_url,
    verify_bot_framework_jwt,
)
from plane.utils.timesheets import MEMBER_ROLE, week_start

MAX_LIST_ITEMS = 10
logger = logging.getLogger("plane.api.request")


def _base_url(request) -> str:
    url = (getattr(settings, "APP_BASE_URL", None) or getattr(settings, "WEB_URL", None) or "").strip()
    if url:
        return url.rstrip("/")
    return f"{request.scheme}://{request.get_host()}".rstrip("/")


def _allowed_hosts(request, base_url: str) -> set[str]:
    hosts: set[str] = set()
    for candidate in (
        getattr(settings, "APP_BASE_URL", None),
        getattr(settings, "WEB_URL", None),
        base_url,
    ):
        if candidate:
            parsed = urlparse(str(candidate).strip())
            if parsed.hostname:
                hosts.add(parsed.hostname.lower().rstrip("."))
    req_host = (request.get_host() or "").split(":")[0].lower().rstrip(".")
    if req_host:
        hosts.add(req_host)
    for extra in getattr(settings, "TEAMS_BOT_ALLOWED_HOSTS", ()) or ():
        host = str(extra).strip().lower().rstrip(".")
        if host:
            hosts.add(host)
    return hosts


def _user_today(user: User):
    try:
        zone = pytz.timezone(getattr(user, "user_timezone", None) or "UTC")
    except (pytz.UnknownTimeZoneError, AttributeError):
        zone = pytz.UTC
    return timezone.now().astimezone(zone).date()


def _visible_project_split(workspace: Workspace, user: User) -> tuple[list, list]:
    """Return (full_project_ids, own_only_project_ids) for active non-archived projects."""
    full_ids = []
    own_only_ids = []
    rows = ProjectMember.objects.filter(
        workspace=workspace,
        member=user,
        is_active=True,
        project__archived_at__isnull=True,
    ).values_list("project_id", "role", "project__guest_view_all_features")
    for project_id, role, guest_view_all in rows:
        if role > ROLE.GUEST.value or guest_view_all:
            full_ids.append(project_id)
        else:
            own_only_ids.append(project_id)
    return full_ids, own_only_ids


def _visible_issues_queryset(workspace: Workspace, user: User, include_archived: bool = False):
    full_ids, own_only_ids = _visible_project_split(workspace, user)
    if include_archived:
        base = Issue.objects.filter(archived_at__isnull=False, is_draft=False).exclude(
            state__group=StateGroup.TRIAGE.value
        )
    else:
        base = Issue.issue_objects.all()

    base = base.select_related(
        "project",
        "state",
        "type",
        "lead",
        "reviewer",
        "held_for",
        "held_for__project",
    ).prefetch_related(
        Prefetch(
            "issue_assignee",
            queryset=IssueAssignee.objects.select_related("assignee"),
            to_attr="active_issue_assignees",
        )
    )
    if not full_ids and not own_only_ids:
        return base.none(), []
    perm_q = Q(project_id__in=full_ids) if full_ids else Q(pk__in=[])
    if own_only_ids:
        perm_q |= Q(project_id__in=own_only_ids, created_by=user)
    return base.filter(workspace=workspace).filter(perm_q), full_ids + own_only_ids


@method_decorator(csrf_exempt, name="dispatch")
class TeamsBotWebhookEndpoint(APIView):
    """Receives Bot Framework activities (chat commands and composeExtension/queryLink)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [TeamsBotRateThrottle]

    def post(self, request):
        app_id = (getattr(settings, "TEAMS_BOT_APP_ID", "") or "").strip()
        app_password = (getattr(settings, "TEAMS_BOT_APP_PASSWORD", "") or "").strip()
        if not app_id or not app_password:
            return Response({"error": "Teams bot is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        activity = request.data if isinstance(request.data, dict) else {}
        service_url = activity.get("serviceUrl")
        tenant_id = ((activity.get("channelData") or {}).get("tenant") or {}).get("id")
        expected_tenant = (getattr(settings, "TEAMS_BOT_TENANT_ID", "") or "").strip()

        try:
            verify_bot_framework_jwt(
                request.META.get("HTTP_AUTHORIZATION", ""),
                app_id=app_id,
                service_url=service_url,
                expected_tenant_id=expected_tenant,
                activity_tenant_id=tenant_id,
            )
        except TeamsBotAuthError as exc:
            logger.warning("Teams bot auth rejected: %s", exc)
            return Response({"error": str(exc)}, status=status.HTTP_401_UNAUTHORIZED)

        activity_type = activity.get("type")
        logger.info("Teams bot activity received: type=%s name=%s", activity_type, activity.get("name"))

        if activity_type in ("conversationUpdate", "installationUpdate"):
            return Response({}, status=status.HTTP_200_OK)

        if activity_type in ("invoke", "message") and not is_valid_service_url(service_url):
            logger.warning("Teams bot rejected invalid serviceUrl")
            return Response({"error": "Invalid serviceUrl"}, status=status.HTTP_401_UNAUTHORIZED)

        client = TeamsBotClient(app_id=app_id, app_password=app_password)
        base_url = _base_url(request)
        allowed_hosts = _allowed_hosts(request, base_url)

        if activity_type == "invoke" and activity.get("name") == "composeExtension/queryLink":
            payload = self._handle_link_unfurl(activity, client, tenant_id, base_url, allowed_hosts)
            return Response(payload, status=status.HTTP_200_OK)

        if activity_type == "message":
            if getattr(settings, "TEAMS_BOT_ASYNC_MESSAGES", False):
                process_teams_bot_message.delay(
                    activity=activity,
                    tenant_id=tenant_id,
                    base_url=base_url,
                    app_id=app_id,
                    allowed_hosts=sorted(allowed_hosts),
                )
            else:
                self.handle_message(activity, client, tenant_id, base_url, allowed_hosts=allowed_hosts)
            return Response({}, status=status.HTTP_200_OK)

        return Response({}, status=status.HTTP_200_OK)

    def _resolve_member_email(self, activity: dict, client: TeamsBotClient, tenant_id: str | None) -> str:
        from_obj = activity.get("from") or {}
        member_id = from_obj.get("id")
        aad_object_id = from_obj.get("aadObjectId")
        conv_id = (activity.get("conversation") or {}).get("id")
        service_url = activity.get("serviceUrl")
        if not (member_id and conv_id and service_url):
            return ""
        try:
            return client.get_member_email(
                service_url,
                conv_id,
                member_id,
                tenant_id=tenant_id,
                aad_object_id=aad_object_id,
            )
        except Exception as exc:
            logger.error("Teams bot outbound call failed (get_member_email): %s", exc)
            log_exception(exc)
            return ""

    def _resolve_user(self, activity: dict, client: TeamsBotClient, tenant_id: str | None) -> User | None:
        email = self._resolve_member_email(activity, client, tenant_id)
        if not email:
            return None
        return User.objects.filter(email__iexact=email, is_active=True, is_bot=False).first()

    def _active_workspaces(self, user: User) -> list[Workspace]:
        memberships = (
            WorkspaceMember.objects.filter(member=user, is_active=True)
            .select_related("workspace")
            .order_by("created_at")
        )
        return [m.workspace for m in memberships]

    def _resolve_workspace(self, user: User) -> Workspace | None:
        workspaces = self._active_workspaces(user)
        if not workspaces:
            return None
        default_slug = (getattr(settings, "TEAMS_BOT_DEFAULT_WORKSPACE", "") or "").strip()
        if default_slug:
            for ws in workspaces:
                if ws.slug == default_slug:
                    return ws
        return workspaces[0]

    def _handle_link_unfurl(
        self,
        activity: dict,
        client: TeamsBotClient,
        tenant_id: str | None,
        base_url: str,
        allowed_hosts: set[str] | None = None,
    ) -> dict:
        url = (activity.get("value") or {}).get("url", "")
        parsed = parse_osiris_issue_url(url, allowed_hosts=allowed_hosts)
        if not parsed:
            logger.info("Teams link unfurl skipped: unparsed_url")
            return build_empty_unfurl_response()

        user = self._resolve_user(activity, client, tenant_id)
        if not user:
            logger.info("Teams link unfurl skipped: user_not_resolved")
            return build_empty_unfurl_response()

        membership = (
            WorkspaceMember.objects.filter(
                workspace__slug=parsed.workspace_slug,
                member=user,
                is_active=True,
            )
            .select_related("workspace")
            .first()
        )
        if not membership:
            logger.info("Teams link unfurl skipped: workspace_access_denied workspace=%s", parsed.workspace_slug)
            return build_empty_unfurl_response()

        qs, _ = _visible_issues_queryset(membership.workspace, user, include_archived=parsed.is_archived)
        if parsed.project_identifier and parsed.sequence_id is not None:
            issue = qs.filter(
                project__identifier__iexact=parsed.project_identifier,
                sequence_id=parsed.sequence_id,
            ).first()
        elif parsed.project_id and parsed.issue_id:
            issue = qs.filter(project_id=parsed.project_id, id=parsed.issue_id).first()
        elif parsed.issue_id:
            issue = qs.filter(id=parsed.issue_id).first()
        else:
            issue = None

        if not issue:
            logger.info("Teams link unfurl skipped: issue_not_found workspace=%s", parsed.workspace_slug)
            return build_empty_unfurl_response()

        logger.info("Teams link unfurl matched: key=%s-%s", issue.project.identifier, issue.sequence_id)
        return build_link_unfurl_response(issue, parsed.workspace_slug, base_url)

    def _send_card(
        self,
        activity: dict,
        client: TeamsBotClient,
        tenant_id: str | None,
        card: dict,
    ) -> None:
        service_url = activity.get("serviceUrl")
        conv_id = (activity.get("conversation") or {}).get("id")
        activity_id = activity.get("id")
        if not service_url or not conv_id:
            return

        first_block = next(
            (b.get("text") for b in (card.get("body") or []) if isinstance(b, dict) and b.get("text")),
            None,
        )
        reply = {
            "type": "message",
            "summary": first_block or "Osiris",
            "attachments": [card_attachment(card)],
        }
        try:
            client.send_reply(service_url, conv_id, activity_id, reply, tenant_id=tenant_id)
        except Exception as exc:
            logger.error("Teams bot outbound call failed (send_reply): %s", exc)
            log_exception(exc)

    def handle_message(
        self,
        activity: dict,
        client: TeamsBotClient,
        tenant_id: str | None,
        base_url: str,
        allowed_hosts: set[str] | None = None,
    ) -> None:
        cmd = parse_bot_command(activity.get("text", ""), allowed_hosts=allowed_hosts)
        if cmd.kind == "help":
            self._send_card(activity, client, tenant_id, build_help_card())
            return

        if cmd.kind == "error":
            self._send_card(
                activity,
                client,
                tenant_id,
                build_message_card("Invalid command", cmd.error, is_error=True),
            )
            return

        if cmd.kind == "unknown":
            self._send_card(
                activity,
                client,
                tenant_id,
                build_message_card(
                    "Unrecognized command",
                    "Try `@Osiris OSI-142`, `@Osiris my work`, `@Osiris search priority = urgent`, "
                    "`@Osiris log 2h on OSI-142`, or `@Osiris help`.",
                    is_error=True,
                ),
            )
            return

        email = self._resolve_member_email(activity, client, tenant_id)
        user = User.objects.filter(email__iexact=email, is_active=True, is_bot=False).first() if email else None
        if not user:
            detail = (
                f"No active Osiris user found matching `{email}`."
                if email
                else "Could not find an active Osiris user matching your Teams email address."
            )
            self._send_card(
                activity,
                client,
                tenant_id,
                build_message_card("Osiris account not found", detail, is_error=True),
            )
            return

        workspace = self._resolve_workspace(user)
        if not workspace:
            self._send_card(
                activity,
                client,
                tenant_id,
                build_message_card(
                    "No workspace access",
                    "Your Osiris user is not an active member of any workspace.",
                    is_error=True,
                ),
            )
            return

        if cmd.kind == "issue":
            card = self._cmd_issue(
                workspace,
                user,
                cmd.project_identifier,
                cmd.sequence_id,
                base_url,
                explicit_workspace_slug=cmd.workspace_slug,
                project_id=cmd.project_id,
                issue_id=cmd.issue_id,
                is_archived=cmd.is_archived,
            )
        elif cmd.kind == "my_work":
            card = self._cmd_my_work(workspace, user, cmd.overdue_only, base_url)
        elif cmd.kind == "search":
            card = self._cmd_search(workspace, user, cmd.query, base_url)
        elif cmd.kind == "log":
            card = self._cmd_log(
                workspace,
                user,
                cmd.project_identifier,
                cmd.sequence_id,
                cmd.minutes,
                cmd.activity_name,
                cmd.note,
                base_url,
            )
        else:
            card = build_help_card()

        self._send_card(activity, client, tenant_id, card)

    def _find_issue_across_workspaces(
        self,
        default_workspace: Workspace,
        user: User,
        project_identifier: str | None,
        sequence_id: int | None,
    ) -> tuple[Workspace | None, Issue | None, list[str]]:
        """Look up KEY in default_workspace first; fall back across other user workspaces if unique."""
        qs, _ = _visible_issues_queryset(default_workspace, user)
        issue = qs.filter(project__identifier__iexact=project_identifier, sequence_id=sequence_id).first()
        if issue:
            return default_workspace, issue, []

        matches: list[tuple[Workspace, Issue]] = []
        for ws in self._active_workspaces(user):
            if ws.id == default_workspace.id:
                continue
            ws_qs, _ = _visible_issues_queryset(ws, user)
            found = ws_qs.filter(project__identifier__iexact=project_identifier, sequence_id=sequence_id).first()
            if found:
                matches.append((ws, found))

        if len(matches) == 1:
            return matches[0][0], matches[0][1], []
        if len(matches) > 1:
            return None, None, [ws.slug for ws, _ in matches]
        return default_workspace, None, []

    def _cmd_issue(
        self,
        workspace: Workspace,
        user: User,
        project_identifier: str | None,
        sequence_id: int | None,
        base_url: str,
        explicit_workspace_slug: str | None = None,
        project_id=None,
        issue_id=None,
        is_archived: bool = False,
    ) -> dict:
        if explicit_workspace_slug:
            membership = (
                WorkspaceMember.objects.filter(
                    member=user,
                    is_active=True,
                    workspace__slug=explicit_workspace_slug,
                )
                .select_related("workspace")
                .first()
            )
            if not membership:
                return build_message_card(
                    "Work item not found",
                    f"You do not have access to workspace `{explicit_workspace_slug}`.",
                    is_error=True,
                )
            target_ws = membership.workspace
            qs, _ = _visible_issues_queryset(target_ws, user, include_archived=is_archived)
            if project_id and issue_id:
                issue = qs.filter(project_id=project_id, id=issue_id).first()
                label = str(issue_id)
            elif issue_id:
                issue = qs.filter(id=issue_id).first()
                label = str(issue_id)
            else:
                issue = qs.filter(project__identifier__iexact=project_identifier, sequence_id=sequence_id).first()
                label = f"{project_identifier}-{sequence_id}"
            if not issue:
                return build_message_card(
                    "Work item not found",
                    f"No accessible work item found for `{label}` in `{target_ws.slug}`.",
                    is_error=True,
                )
            return build_issue_card(issue, target_ws.slug, base_url)

        target_ws, issue, ambiguous_slugs = self._find_issue_across_workspaces(
            workspace, user, project_identifier, sequence_id
        )
        if ambiguous_slugs:
            return build_message_card(
                "Multiple matching workspaces",
                f"`{project_identifier}-{sequence_id}` exists in multiple workspaces: "
                f"{', '.join(ambiguous_slugs)}. Paste the full Osiris URL or set `TEAMS_BOT_DEFAULT_WORKSPACE`.",
                is_error=True,
            )
        if not issue or not target_ws:
            return build_message_card(
                "Work item not found",
                f"No accessible work item found for `{project_identifier}-{sequence_id}`.",
                is_error=True,
            )
        return build_issue_card(issue, target_ws.slug, base_url)

    def _cmd_my_work(
        self,
        workspace: Workspace,
        user: User,
        overdue_only: bool,
        base_url: str,
    ) -> dict:
        assignee_exists = Exists(
            IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=user, deleted_at__isnull=True)
        )
        qs, _ = _visible_issues_queryset(workspace, user)
        qs = qs.filter(assignee_exists | Q(lead=user)).exclude(state__group__in=["completed", "cancelled"])

        if overdue_only:
            qs = qs.filter(target_date__lt=_user_today(user))

        qs = qs.annotate(
            priority_order=Case(
                *[When(priority=p, then=Value(i)) for i, p in enumerate(PRIORITY_ORDER)],
                default=Value(len(PRIORITY_ORDER)),
                output_field=IntegerField(),
            )
        ).order_by(F("target_date").asc(nulls_last=True), "priority_order", "-created_at")

        total = qs.count()
        items = list(qs[:MAX_LIST_ITEMS])
        title = "My Overdue Work" if overdue_only else "My Open Work"
        return build_issue_list_card(
            title=title,
            issues=items,
            total_count=total,
            workspace_slug=workspace.slug,
            base_url=base_url,
            subtitle=workspace.name,
        )

    def _cmd_search(
        self,
        workspace: Workspace,
        user: User,
        query: str,
        base_url: str,
    ) -> dict:
        qs, visible_project_ids = _visible_issues_queryset(workspace, user)
        if not visible_project_ids:
            return build_issue_list_card(
                title="OQL Search Results",
                issues=[],
                total_count=0,
                workspace_slug=workspace.slug,
                base_url=base_url,
                subtitle=query,
            )

        try:
            compiled = compile_oql(
                query,
                workspace_id=workspace.id,
                project_id=[str(pid) for pid in visible_project_ids],
                user=user,
            )
        except OqlError as exc:
            return build_message_card("OQL syntax error", exc.message, is_error=True)

        if compiled.has_filter and compiled.q is not None:
            qs = qs.filter(compiled.q)

        order_by = compiled.order_by or "-updated_at"
        qs, _ = order_issue_queryset(qs, order_by)

        total = qs.count()
        items = list(qs[:MAX_LIST_ITEMS])
        return build_issue_list_card(
            title="OQL Search Results",
            issues=items,
            total_count=total,
            workspace_slug=workspace.slug,
            base_url=base_url,
            subtitle=query,
        )

    def _resolve_log_activity(
        self,
        issue: Issue,
        activity_name: str,
        minutes: int,
    ) -> tuple[TimesheetActivity | None, dict | None]:
        activities = list(
            TimesheetActivity.objects.filter(project_id=issue.project_id, is_active=True).order_by(
                "sort_order", "name"
            )
        )
        if not activities:
            if activity_name:
                return None, build_message_card(
                    "Activity not configured",
                    f"Project `{issue.project.name}` has no active timesheet activities.",
                    is_error=True,
                )
            return None, None

        names_list = ", ".join(f"`{a.name}`" for a in activities)
        key = issue_key(issue)
        dur = format_minutes(minutes)

        if not activity_name:
            if len(activities) == 1:
                return activities[0], None
            return None, build_message_card(
                "Activity required",
                f"Project `{issue.project.name}` requires an activity. Valid options: {names_list}.\n\n"
                f"Example: `@Osiris log {dur} on {key} [{activities[0].name}] optional note`",
                is_error=True,
            )

        lowered = activity_name.lower()
        exact = [a for a in activities if a.name.lower() == lowered]
        if len(exact) == 1:
            return exact[0], None
        partial = [a for a in activities if lowered in a.name.lower()]
        if len(partial) == 1:
            return partial[0], None

        return None, build_message_card(
            "Unknown activity",
            f"Could not uniquely match activity `[{activity_name}]`. Valid options for `{issue.project.name}`: {names_list}.",
            is_error=True,
        )

    def _cmd_log(
        self,
        workspace: Workspace,
        user: User,
        project_identifier: str | None,
        sequence_id: int | None,
        minutes: int,
        activity_name: str,
        note: str,
        base_url: str,
    ) -> dict:
        target_ws, issue, ambiguous_slugs = self._find_issue_across_workspaces(
            workspace, user, project_identifier, sequence_id
        )
        if ambiguous_slugs:
            return build_message_card(
                "Multiple matching workspaces",
                f"`{project_identifier}-{sequence_id}` exists in multiple workspaces: "
                f"{', '.join(ambiguous_slugs)}. Set `TEAMS_BOT_DEFAULT_WORKSPACE` to disambiguate.",
                is_error=True,
            )
        if not issue or not target_ws:
            return build_message_card(
                "Work item not found",
                f"No accessible work item found for `{project_identifier}-{sequence_id}`.",
                is_error=True,
            )

        membership = ProjectMember.objects.filter(
            workspace=target_ws,
            project=issue.project,
            member=user,
            is_active=True,
        ).first()
        if not membership or membership.role < MEMBER_ROLE:
            return build_message_card(
                "Permission denied",
                "Guests cannot log time on work items.",
                is_error=True,
            )

        activity, activity_err_card = self._resolve_log_activity(issue, activity_name, minutes)
        if activity_err_card is not None:
            return activity_err_card

        day = issue._project_today()
        monday = week_start(day)
        week = TimesheetWeek.objects.filter(workspace=target_ws, member=user, week_start=monday).first()
        if week and week.is_locked:
            return build_message_card(
                "Timesheet locked",
                f"Your timesheet for the week of {monday.isoformat()} is {week.status}. "
                "Withdraw it in Osiris before logging more hours.",
                is_error=True,
            )

        with transaction.atomic():
            day_total = IssueWorkLog.objects.filter(member=user, day=day).aggregate(total=Sum("minutes"))["total"] or 0
            if day_total + minutes > MINUTES_PER_DAY:
                return build_message_card(
                    "Daily limit exceeded",
                    f"Adding {minutes}m would exceed 24 hours logged on {day.isoformat()}.",
                    is_error=True,
                )

            existing = (
                IssueWorkLog.objects.select_for_update()
                .filter(issue=issue, member=user, day=day, activity=activity)
                .first()
            )
            if existing:
                existing.minutes += minutes
                if note:
                    existing.note = f"{existing.note}; {note}".strip("; ") if existing.note else note
                existing.save(update_fields=["minutes", "note", "updated_at"])
                total_on_item = existing.minutes
            else:
                IssueWorkLog.objects.create(
                    workspace_id=target_ws.id,
                    project_id=issue.project_id,
                    issue=issue,
                    member=user,
                    activity=activity,
                    day=day,
                    minutes=minutes,
                    note=note,
                )
                total_on_item = minutes

        return build_work_log_card(
            issue=issue,
            added_minutes=minutes,
            total_on_item_minutes=total_on_item,
            total_day_minutes=day_total + minutes,
            day=day,
            note=note,
            workspace_slug=target_ws.slug,
            base_url=base_url,
            activity_name=activity.name if activity else None,
        )
