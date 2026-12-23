# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Infinite canvas whiteboards (fork feature). See plane/db/models/board.py.

GET    boards/                            list boards in workspace
POST   boards/                            create board
GET    boards/<id>/                       full board + live hydrated linked Plane work items
PATCH  boards/<id>/                       update board metadata, star, or canvas data
DELETE boards/<id>/                       delete board
POST   boards/<id>/duplicate/             duplicate board
GET    boards/issues/search/              search workspace work items to link on canvas
POST   boards/issues/quick-create/        create a real Plane work item from the canvas
PATCH  boards/issues/<issue_id>/          quick-update a linked work item's state/priority/title
"""

# Python imports
import copy
import re
import uuid

# Django imports
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response

# Module imports
from . import BaseAPIView
from plane.app.permissions import ROLE, allow_permission
from plane.db.models import (
    Board,
    Issue,
    IssueAssignee,
    Project,
    ProjectMember,
    State,
    Workspace,
    WorkspaceMember,
)

MAX_NAME_LENGTH = 255
VALID_PRIORITIES = {"urgent", "high", "medium", "low", "none"}
DEFAULT_BOARD_DATA = {"version": 1, "nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}}


def _user_display_name(user):
    if not user:
        return None
    full = f"{getattr(user, 'first_name', '') or ''} {getattr(user, 'last_name', '') or ''}".strip()
    return getattr(user, "display_name", None) or full or getattr(user, "email", None)


def _compute_thumbnail_summary(data):
    """Build a compact summary so the boards list renders rich previews without loading full canvas JSON."""
    if not isinstance(data, dict):
        return {"node_count": 0, "ticket_count": 0, "sticky_count": 0, "frame_count": 0, "colors": []}
    nodes = data.get("nodes") if isinstance(data.get("nodes"), list) else []
    edges = data.get("edges") if isinstance(data.get("edges"), list) else []
    ticket_count = 0
    sticky_count = 0
    frame_count = 0
    colors = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_type = node.get("type")
        if node_type == "ticket":
            ticket_count += 1
        elif node_type == "sticky":
            sticky_count += 1
        elif node_type == "frame":
            frame_count += 1
        fill = node.get("fill")
        if isinstance(fill, str) and fill and fill != "transparent" and fill not in colors and len(colors) < 6:
            colors.append(fill)
    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "ticket_count": ticket_count,
        "sticky_count": sticky_count,
        "frame_count": frame_count,
        "colors": colors,
    }


def _extract_ticket_issue_ids(data):
    if not isinstance(data, dict):
        return []
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        return []
    ids = []
    seen = set()
    for node in nodes:
        if not isinstance(node, dict) or node.get("type") != "ticket":
            continue
        raw_id = node.get("issueId")
        if not raw_id or raw_id in seen:
            continue
        try:
            parsed = str(uuid.UUID(str(raw_id)))
            seen.add(parsed)
            ids.append(parsed)
        except ValueError:
            continue
    return ids


def _accessible_project_ids(workspace_slug, user):
    return list(
        ProjectMember.objects.filter(
            workspace__slug=workspace_slug,
            member=user,
            is_active=True,
            project__archived_at__isnull=True,
        ).values_list("project_id", flat=True)
    )


def _serialize_issue_summary(issue):
    assignees = []
    for member in issue.assignees.all():
        assignees.append(
            {
                "id": str(member.id),
                "display_name": _user_display_name(member) or "",
                "avatar_url": getattr(member, "avatar_url", None) or getattr(member, "avatar", None) or "",
            }
        )
    return {
        "id": str(issue.id),
        "name": issue.name,
        "sequence_id": issue.sequence_id,
        "identifier": f"{issue.project.identifier}-{issue.sequence_id}",
        "project_id": str(issue.project_id),
        "project_name": issue.project.name,
        "project_identifier": issue.project.identifier,
        "priority": issue.priority or "none",
        "state_id": str(issue.state_id) if issue.state_id else None,
        "state_name": issue.state.name if issue.state else "Backlog",
        "state_color": issue.state.color if issue.state else "#60646C",
        "state_group": issue.state.group if issue.state else "backlog",
        "start_date": issue.start_date.isoformat() if issue.start_date else None,
        "target_date": issue.target_date.isoformat() if issue.target_date else None,
        "assignees": assignees,
    }


def _hydrate_linked_issues(workspace_slug, user, data):
    issue_ids = _extract_ticket_issue_ids(data)
    if not issue_ids:
        return {}, {}
    project_ids = _accessible_project_ids(workspace_slug, user)
    issues = (
        Issue.issue_objects.filter(
            workspace__slug=workspace_slug,
            project_id__in=project_ids,
            pk__in=issue_ids,
        )
        .select_related("project", "state")
        .prefetch_related("assignees")
    )
    linked = {}
    used_project_ids = set()
    for issue in issues:
        linked[str(issue.id)] = _serialize_issue_summary(issue)
        used_project_ids.add(issue.project_id)

    project_states = {}
    if used_project_ids:
        states = State.objects.filter(project_id__in=used_project_ids, is_triage=False).order_by("sequence")
        for st in states:
            pid = str(st.project_id)
            project_states.setdefault(pid, []).append(
                {
                    "id": str(st.id),
                    "name": st.name,
                    "color": st.color,
                    "group": st.group,
                }
            )
    return linked, project_states


def _hydrate_embedded_boards(workspace_slug, data, user, exclude_board_id=None):
    """Hydrate referenced Boards / Architecture Diagrams embedded as `type: "embed"` nodes.

    Only resolves boards visible to `user`, so embedding can't be used to read a private board's
    canvas content you don't otherwise have access to.
    """
    if not isinstance(data, dict):
        return {}
    nodes = data.get("nodes") or []
    board_ids = []
    seen = set()
    for node in nodes:
        if not isinstance(node, dict) or node.get("type") != "embed":
            continue
        bid = str(node.get("sourceBoardId") or "").strip()
        if not bid or bid in seen or (exclude_board_id and bid == str(exclude_board_id)):
            continue
        try:
            uuid.UUID(bid)
            seen.add(bid)
            board_ids.append(bid)
        except ValueError:
            continue
    if not board_ids:
        return {}

    embedded = {}
    for ref in _visible_boards_qs(workspace_slug, user).filter(pk__in=board_ids):
        ref_data = ref.data if isinstance(ref.data, dict) else {}
        ref_nodes = [
            n for n in (ref_data.get("nodes") or []) if isinstance(n, dict) and n.get("type") != "embed"
        ]
        ref_edges = [e for e in (ref_data.get("edges") or []) if isinstance(e, dict)]
        embedded[str(ref.id)] = {
            "id": str(ref.id),
            "name": ref.name,
            "icon_color": ref.icon_color,
            "updated_at": ref.updated_at.isoformat() if ref.updated_at else None,
            "renderStyle": ref_data.get("renderStyle") or "clean",
            "nodes": ref_nodes,
            "edges": ref_edges,
        }
    return embedded


def _visible_boards_qs(workspace_slug, user):
    """Return boards in this workspace visible to `user`: all public boards plus the user's own private boards."""
    return Board.objects.filter(workspace__slug=workspace_slug).filter(Q(is_public=True) | Q(created_by=user))


def _is_workspace_admin(workspace_slug, user) -> bool:
    return WorkspaceMember.objects.filter(
        workspace__slug=workspace_slug,
        member=user,
        is_active=True,
        role=ROLE.ADMIN.value,
    ).exists()


def _parse_is_public(data, default=None):
    if "is_public" in data and data.get("is_public") is not None:
        val = data.get("is_public")
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() in ("true", "1", "yes", "public")
    if "visibility" in data and data.get("visibility") is not None:
        vis = str(data.get("visibility") or "").strip().lower()
        if vis == "public":
            return True
        if vis == "private":
            return False
    return default


def _get_visible_board_or_404(workspace_slug, user, pk):
    """Fetch a board by pk, 404'ing if it doesn't exist OR is private and owned by someone else."""
    return get_object_or_404(
        _visible_boards_qs(workspace_slug, user).select_related("project", "created_by", "updated_by"),
        pk=pk,
    )


def _board_summary_json(board, user, workspace_slug=None):
    starred_list = board.starred_by if isinstance(board.starred_by, list) else []
    is_owner = bool(board.created_by_id and str(board.created_by_id) == str(user.id))
    payload = {
        "id": str(board.id),
        "name": board.name,
        "description": board.description,
        "icon_color": board.icon_color,
        "template_key": board.template_key,
        "project_id": str(board.project_id) if board.project_id else None,
        "project_name": board.project.name if board.project else None,
        "project_identifier": board.project.identifier if board.project else None,
        "is_starred": str(user.id) in starred_list,
        "is_public": bool(board.is_public),
        "visibility": "public" if board.is_public else "private",
        "is_owner": is_owner,
        "thumbnail_summary": board.thumbnail_summary or _compute_thumbnail_summary(board.data),
        "created_at": board.created_at.isoformat() if board.created_at else None,
        "updated_at": board.updated_at.isoformat() if board.updated_at else None,
        "created_by_id": str(board.created_by_id) if board.created_by_id else None,
        "created_by_name": _user_display_name(board.created_by),
        "updated_by_name": _user_display_name(board.updated_by) or _user_display_name(board.created_by),
    }
    if workspace_slug:
        payload["can_change_visibility"] = is_owner or _is_workspace_admin(workspace_slug, user)
    return payload


def _resolve_optional_project(workspace_slug, project_id):
    if project_id in (None, ""):
        return None
    try:
        uuid.UUID(str(project_id))
    except ValueError:
        return False
    project = Project.objects.filter(workspace__slug=workspace_slug, pk=project_id, archived_at__isnull=True).first()
    return project if project else False


class BoardListCreateEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        queryset = (
            _visible_boards_qs(slug, request.user)
            .select_related("project", "created_by", "updated_by")
            .order_by("-updated_at")
        )
        project_id = request.query_params.get("project_id")
        if project_id:
            try:
                uuid.UUID(str(project_id))
                queryset = queryset.filter(project_id=project_id)
            except ValueError:
                return Response([], status=status.HTTP_200_OK)

        search = (request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(description__icontains=search))

        starred_only = request.query_params.get("starred") == "true"
        results = []
        for board in queryset:
            serialized = _board_summary_json(board, request.user, workspace_slug=slug)
            if starred_only and not serialized["is_starred"]:
                continue
            results.append(serialized)
        return Response(results, status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        name = str(request.data.get("name") or "Untitled board").strip()[:MAX_NAME_LENGTH] or "Untitled board"
        description = str(request.data.get("description") or "").strip()
        icon_color = str(request.data.get("icon_color") or "#3f76ff").strip()[:32]
        template_key = str(request.data.get("template_key") or "").strip()[:64]

        project = _resolve_optional_project(slug, request.data.get("project_id"))
        if project is False:
            return Response({"error": "Invalid project_id for this workspace"}, status=status.HTTP_400_BAD_REQUEST)

        raw_data = request.data.get("data")
        data = raw_data if isinstance(raw_data, dict) else copy.deepcopy(DEFAULT_BOARD_DATA)
        summary = _compute_thumbnail_summary(data)
        is_public = bool(_parse_is_public(request.data, default=True))

        board = Board.objects.create(
            workspace=workspace,
            project=project,
            name=name,
            description=description,
            icon_color=icon_color,
            template_key=template_key,
            data=data,
            thumbnail_summary=summary,
            is_public=is_public,
        )
        board = Board.objects.select_related("project", "created_by", "updated_by").get(pk=board.pk)
        payload = _board_summary_json(board, request.user, workspace_slug=slug)
        payload["data"] = board.data
        linked_issues, project_states = _hydrate_linked_issues(slug, request.user, board.data)
        payload["linked_issues"] = linked_issues
        payload["project_states"] = project_states
        return Response(payload, status=status.HTTP_201_CREATED)


class BoardDetailEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug, pk):
        board = _get_visible_board_or_404(slug, request.user, pk)
        payload = _board_summary_json(board, request.user, workspace_slug=slug)
        payload["data"] = board.data if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)
        linked_issues, project_states = _hydrate_linked_issues(slug, request.user, payload["data"])
        payload["linked_issues"] = linked_issues
        payload["project_states"] = project_states
        payload["embedded_boards"] = _hydrate_embedded_boards(slug, payload["data"], request.user, exclude_board_id=board.id)
        return Response(payload, status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def patch(self, request, slug, pk):
        board = _get_visible_board_or_404(slug, request.user, pk)
        if "is_public" in request.data or "visibility" in request.data:
            new_public = _parse_is_public(request.data, default=None)
            if new_public is not None and new_public != board.is_public:
                is_owner = bool(board.created_by_id and str(board.created_by_id) == str(request.user.id))
                if not is_owner and not _is_workspace_admin(slug, request.user):
                    return Response(
                        {"error": "Only the board owner or a workspace admin can change visibility"},
                        status=status.HTTP_403_FORBIDDEN,
                    )
                board.is_public = new_public
        if "name" in request.data:
            cleaned_name = str(request.data.get("name") or "").strip()[:MAX_NAME_LENGTH]
            if cleaned_name:
                board.name = cleaned_name
        if "description" in request.data:
            board.description = str(request.data.get("description") or "").strip()
        if "icon_color" in request.data:
            board.icon_color = str(request.data.get("icon_color") or "#3f76ff").strip()[:32]
        if "project_id" in request.data:
            project = _resolve_optional_project(slug, request.data.get("project_id"))
            if project is False:
                return Response({"error": "Invalid project_id for this workspace"}, status=status.HTTP_400_BAD_REQUEST)
            board.project = project
        if "is_starred" in request.data:
            uid = str(request.user.id)
            starred = list(board.starred_by) if isinstance(board.starred_by, list) else []
            if bool(request.data.get("is_starred")):
                if uid not in starred:
                    starred.append(uid)
            else:
                starred = [item for item in starred if item != uid]
            board.starred_by = starred
        if "data" in request.data:
            raw_data = request.data.get("data")
            if not isinstance(raw_data, dict):
                return Response({"error": "Board data must be a JSON object"}, status=status.HTTP_400_BAD_REQUEST)
            board.data = raw_data
            board.thumbnail_summary = _compute_thumbnail_summary(raw_data)

        board.save()
        board = Board.objects.select_related("project", "created_by", "updated_by").get(pk=board.pk)
        payload = _board_summary_json(board, request.user, workspace_slug=slug)
        if request.query_params.get("hydrate") == "true":
            linked_issues, project_states = _hydrate_linked_issues(slug, request.user, board.data)
            payload["linked_issues"] = linked_issues
            payload["project_states"] = project_states
            payload["embedded_boards"] = _hydrate_embedded_boards(slug, board.data, request.user, exclude_board_id=board.id)
        return Response(payload, status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def delete(self, request, slug, pk):
        # Visibility-gated only: a private board you don't own 404s here just like everywhere
        # else, but deletion itself is left at today's any-workspace-member behavior - tightening
        # that further wasn't part of this request.
        board = _get_visible_board_or_404(slug, request.user, pk)
        board.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class BoardDuplicateEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        source = _get_visible_board_or_404(slug, request.user, pk)
        copy_name = f"{source.name} (Copy)"[:MAX_NAME_LENGTH]
        duplicated = Board.objects.create(
            workspace=source.workspace,
            project=source.project,
            name=copy_name,
            description=source.description,
            icon_color=source.icon_color,
            template_key=source.template_key,
            is_public=source.is_public,
            data=copy.deepcopy(source.data or DEFAULT_BOARD_DATA),
            thumbnail_summary=copy.deepcopy(source.thumbnail_summary or {}),
        )
        duplicated = Board.objects.select_related("project", "created_by", "updated_by").get(pk=duplicated.pk)
        return Response(_board_summary_json(duplicated, request.user, workspace_slug=slug), status=status.HTTP_201_CREATED)


class BoardIssueSearchEndpoint(BaseAPIView):
    """Search accessible Plane work items across the workspace for linking onto a board."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        project_ids = _accessible_project_ids(slug, request.user)
        projects = Project.objects.filter(pk__in=project_ids, archived_at__isnull=True).order_by("name")

        states_by_project = {}
        for st in State.objects.filter(project_id__in=project_ids, is_triage=False).order_by("sequence"):
            states_by_project.setdefault(str(st.project_id), []).append(
                {
                    "id": str(st.id),
                    "name": st.name,
                    "color": st.color,
                    "group": st.group,
                    "default": st.default,
                }
            )

        project_payload = [
            {
                "id": str(p.id),
                "name": p.name,
                "identifier": p.identifier,
                "states": states_by_project.get(str(p.id), []),
            }
            for p in projects
        ]

        issues_qs = (
            Issue.issue_objects.filter(workspace__slug=slug, project_id__in=project_ids)
            .select_related("project", "state")
            .prefetch_related("assignees")
            .order_by("-updated_at")
        )

        filter_project = request.query_params.get("project_id")
        if filter_project:
            try:
                uuid.UUID(str(filter_project))
                issues_qs = issues_qs.filter(project_id=filter_project)
            except ValueError:
                issues_qs = issues_qs.none()

        query = (request.query_params.get("q") or "").strip()
        if query:
            # Support identifier queries like "ENG-42" as well as plain title or number search
            key_match = re.match(r"^([A-Za-z0-9_]+)-(\d+)$", query)
            if key_match:
                ident, seq = key_match.group(1), int(key_match.group(2))
                issues_qs = issues_qs.filter(
                    Q(project__identifier__iexact=ident, sequence_id=seq) | Q(name__icontains=query)
                )
            elif query.isdigit():
                issues_qs = issues_qs.filter(Q(sequence_id=int(query)) | Q(name__icontains=query))
            else:
                issues_qs = issues_qs.filter(
                    Q(name__icontains=query) | Q(project__identifier__icontains=query) | Q(project__name__icontains=query)
                )

        issues = [_serialize_issue_summary(issue) for issue in issues_qs[:40]]
        return Response({"issues": issues, "projects": project_payload}, status=status.HTTP_200_OK)


class BoardIssueQuickCreateEndpoint(BaseAPIView):
    """Create a real Plane work item directly from the canvas and return its hydrated card payload."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug):
        project_id = request.data.get("project_id")
        name = str(request.data.get("name") or "").strip()[:MAX_NAME_LENGTH]
        if not project_id:
            return Response({"error": "Select a project for the work item"}, status=status.HTTP_400_BAD_REQUEST)
        if not name:
            return Response({"error": "Give the work item a title"}, status=status.HTTP_400_BAD_REQUEST)

        membership = (
            ProjectMember.objects.filter(
                workspace__slug=slug,
                project_id=project_id,
                member=request.user,
                is_active=True,
                role__gte=ROLE.MEMBER.value,
                project__archived_at__isnull=True,
            )
            .select_related("project", "workspace")
            .first()
        )
        if not membership:
            return Response(
                {"error": "You need member access to that project to create a work item"},
                status=status.HTTP_403_FORBIDDEN,
            )

        priority = str(request.data.get("priority") or "none").lower()
        if priority not in VALID_PRIORITIES:
            priority = "none"

        description_html = str(request.data.get("description_html") or "").strip() or "<p></p>"

        state = None
        state_id = request.data.get("state_id")
        if state_id:
            state = State.objects.filter(project=membership.project, pk=state_id, is_triage=False).first()

        assignee_ids = request.data.get("assignee_ids") or []
        if not isinstance(assignee_ids, list):
            assignee_ids = []

        with transaction.atomic():
            issue = Issue.objects.create(
                workspace=membership.workspace,
                project=membership.project,
                name=name,
                description_html=description_html,
                priority=priority,
                state=state,
                created_by=request.user,
            )
            valid_assignees = ProjectMember.objects.filter(
                project=membership.project,
                member_id__in=assignee_ids,
                is_active=True,
            ).values_list("member_id", flat=True)
            for member_id in valid_assignees:
                IssueAssignee.objects.get_or_create(
                    issue=issue,
                    assignee_id=member_id,
                    defaults={"workspace": membership.workspace, "project": membership.project},
                )

        issue = Issue.objects.select_related("project", "state").prefetch_related("assignees").get(pk=issue.pk)
        states = list(
            State.objects.filter(project_id=issue.project_id, is_triage=False)
            .order_by("sequence")
            .values("id", "name", "color", "group")
        )
        return Response(
            {
                "issue": _serialize_issue_summary(issue),
                "states": [{**st, "id": str(st["id"])} for st in states],
            },
            status=status.HTTP_201_CREATED,
        )


class BoardIssueQuickUpdateEndpoint(BaseAPIView):
    """Quick-update a linked work item's state, priority, or title directly from its canvas card."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def patch(self, request, slug, issue_id):
        project_ids = _accessible_project_ids(slug, request.user)
        issue = get_object_or_404(
            Issue.issue_objects.select_related("project", "state").prefetch_related("assignees"),
            workspace__slug=slug,
            project_id__in=project_ids,
            pk=issue_id,
        )
        can_edit = ProjectMember.objects.filter(
            project_id=issue.project_id,
            member=request.user,
            is_active=True,
            role__gte=ROLE.MEMBER.value,
        ).exists()
        if not can_edit:
            return Response({"error": "Insufficient project permissions"}, status=status.HTTP_403_FORBIDDEN)

        if "state_id" in request.data:
            new_state = State.objects.filter(
                project_id=issue.project_id, pk=request.data.get("state_id"), is_triage=False
            ).first()
            if not new_state:
                return Response({"error": "Invalid state for this project"}, status=status.HTTP_400_BAD_REQUEST)
            issue.state = new_state

        if "priority" in request.data:
            priority = str(request.data.get("priority") or "none").lower()
            if priority in VALID_PRIORITIES:
                issue.priority = priority

        if "name" in request.data:
            cleaned = str(request.data.get("name") or "").strip()[:MAX_NAME_LENGTH]
            if cleaned:
                issue.name = cleaned

        issue.save()
        issue = Issue.objects.select_related("project", "state").prefetch_related("assignees").get(pk=issue.pk)
        return Response(_serialize_issue_summary(issue), status=status.HTTP_200_OK)


def _normalize_node(raw, default_x=100, default_y=100, z_index=2):
    """Fill sensible defaults so MCP/API callers can create crisp canvas items with minimal args."""
    if not isinstance(raw, dict):
        return None
    node_type = str(raw.get("type") or "sticky")
    if node_type not in {"sticky", "shape", "text", "frame", "ticket", "draw", "arch", "embed"}:
        node_type = "sticky"
    node = dict(raw)
    node["type"] = node_type
    node["id"] = str(node.get("id") or f"{node_type}-{uuid.uuid4().hex[:8]}")
    node["x"] = float(node.get("x") if node.get("x") is not None else default_x)
    node["y"] = float(node.get("y") if node.get("y") is not None else default_y)

    if node_type == "sticky":
        node.setdefault("width", 180)
        node.setdefault("height", 180)
        node.setdefault("fill", "#FEF08A")
        node.setdefault("text", "")
        node.setdefault("fontSize", 14)
        node.setdefault("zIndex", z_index)
    elif node_type == "shape":
        node.setdefault("shapeKind", "rounded")
        node.setdefault("width", 190)
        node.setdefault("height", 96)
        node.setdefault("fill", "#EFF6FF")
        node.setdefault("stroke", "#3B82F6")
        node.setdefault("strokeWidth", 2)
        node.setdefault("strokeStyle", "solid")
        node.setdefault("text", "")
        node.setdefault("fontSize", 14)
        node.setdefault("fontWeight", "semibold")
        node.setdefault("zIndex", z_index)
    elif node_type == "text":
        node.setdefault("width", 260)
        node.setdefault("height", 48)
        node.setdefault("text", "")
        node.setdefault("fontSize", 22)
        node.setdefault("fontWeight", "semibold")
        node.setdefault("zIndex", z_index)
    elif node_type == "frame":
        node.setdefault("width", 480)
        node.setdefault("height", 360)
        node.setdefault("title", "Frame")
        node.setdefault("fill", "#F8FAFC")
        node.setdefault("stroke", "#CBD5E1")
        node["zIndex"] = 0
    elif node_type == "ticket":
        node.setdefault("width", 310)
        node.setdefault("height", 136)
        node.setdefault("zIndex", z_index)
    elif node_type == "draw":
        node.setdefault("points", [])
        node.setdefault("width", 100)
        node.setdefault("height", 100)
        node.setdefault("stroke", "#1E293B")
        node.setdefault("strokeWidth", 3)
    elif node_type == "arch":
        from plane.utils.board_arch_ai import ICON_META

        icon_key = str(node.get("iconKey") or "api-server").strip()
        default_provider, default_accent = ICON_META.get(icon_key, ("infra", "#3B82F6"))
        node.setdefault("width", 204)
        node.setdefault("height", 84)
        node["iconKey"] = icon_key
        node.setdefault("label", str(node.get("text") or "Service"))
        node.setdefault("sublabel", "")
        node.setdefault("provider", default_provider)
        node.setdefault("accentColor", default_accent)
        node.setdefault("fill", "#FFFFFF")
        node.setdefault("stroke", node.get("accentColor") or default_accent)
        node.setdefault("zIndex", z_index)
    elif node_type == "embed":
        node.setdefault("width", 720)
        node.setdefault("height", 440)
        node.setdefault("title", "Embedded Architecture Diagram")
        node.setdefault("sourceBoardId", str(node.get("sourceBoardId") or ""))
        node.setdefault("locked", False)
        node.setdefault("zIndex", 0)
        node.setdefault("penStyle", "pen")
        node.setdefault("zIndex", z_index)
    return node


def _normalize_edge(raw):
    if not isinstance(raw, dict):
        return None
    edge = dict(raw)
    edge["id"] = str(edge.get("id") or f"edge-{uuid.uuid4().hex[:8]}")
    edge.setdefault("color", "#475569")
    edge.setdefault("strokeWidth", 2)
    edge.setdefault("strokeStyle", "solid")
    edge.setdefault("curve", "curved")
    edge.setdefault("endArrow", True)
    return edge


def _ticket_snapshot_from_summary(summary):
    return {
        "identifier": summary["identifier"],
        "name": summary["name"],
        "project_id": summary["project_id"],
        "project_name": summary["project_name"],
        "project_identifier": summary["project_identifier"],
        "priority": summary["priority"],
        "state_name": summary["state_name"],
        "state_color": summary["state_color"],
        "state_group": summary["state_group"],
    }


class BoardElementsEndpoint(BaseAPIView):
    """Atomically add, update, or remove canvas nodes and connector edges on a board (ideal for MCP)."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        board = _get_visible_board_or_404(slug, request.user, pk)
        data = copy.deepcopy(board.data) if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)
        nodes = list(data.get("nodes") or [])
        edges = list(data.get("edges") or [])

        max_z = max((n.get("zIndex", 2) for n in nodes if isinstance(n, dict) and n.get("type") != "frame"), default=2)

        added_nodes = []
        raw_add_nodes = request.data.get("add_nodes") or []
        if isinstance(raw_add_nodes, list):
            for idx, raw in enumerate(raw_add_nodes):
                max_z += 1
                normalized = _normalize_node(raw, default_x=100 + (idx % 4) * 230, default_y=100 + (idx // 4) * 210, z_index=max_z)
                if normalized:
                    nodes.append(normalized)
                    added_nodes.append(normalized)

        raw_update_nodes = request.data.get("update_nodes") or []
        if isinstance(raw_update_nodes, list):
            patches = {str(item["id"]): item for item in raw_update_nodes if isinstance(item, dict) and item.get("id")}
            if patches:
                nodes = [{**n, **{k: v for k, v in patches[str(n.get("id"))].items() if k != "id"}} if str(n.get("id")) in patches else n for n in nodes]

        raw_remove_nodes = request.data.get("remove_node_ids") or []
        if isinstance(raw_remove_nodes, list) and raw_remove_nodes:
            remove_set = {str(nid) for nid in raw_remove_nodes}
            nodes = [n for n in nodes if str(n.get("id")) not in remove_set]
            edges = [
                e
                for e in edges
                if str(e.get("fromNodeId") or "") not in remove_set and str(e.get("toNodeId") or "") not in remove_set
            ]

        added_edges = []
        raw_add_edges = request.data.get("add_edges") or []
        if isinstance(raw_add_edges, list):
            for raw in raw_add_edges:
                edge = _normalize_edge(raw)
                if edge:
                    edges.append(edge)
                    added_edges.append(edge)

        raw_remove_edges = request.data.get("remove_edge_ids") or []
        if isinstance(raw_remove_edges, list) and raw_remove_edges:
            remove_edge_set = {str(eid) for eid in raw_remove_edges}
            edges = [e for e in edges if str(e.get("id")) not in remove_edge_set]

        data["version"] = data.get("version", 1)
        data["nodes"] = nodes
        data["edges"] = edges

        # Hydrate snapshots for any newly added ticket nodes
        linked_issues, project_states = _hydrate_linked_issues(slug, request.user, data)
        for node in data["nodes"]:
            if isinstance(node, dict) and node.get("type") == "ticket":
                iid = str(node.get("issueId") or "")
                if iid in linked_issues:
                    node["projectId"] = linked_issues[iid]["project_id"]
                    node["snapshot"] = _ticket_snapshot_from_summary(linked_issues[iid])

        board.data = data
        board.thumbnail_summary = _compute_thumbnail_summary(data)
        board.save()

        payload = _board_summary_json(board, request.user, workspace_slug=slug)
        payload["added_nodes"] = added_nodes
        payload["added_edges"] = added_edges
        payload["data"] = board.data
        payload["linked_issues"] = linked_issues
        payload["project_states"] = project_states
        payload["embedded_boards"] = _hydrate_embedded_boards(slug, board.data, request.user, exclude_board_id=board.id)
        return Response(payload, status=status.HTTP_200_OK)


class BoardTicketsEndpoint(BaseAPIView):
    """Link existing Plane tickets onto a board OR create a brand-new real Plane ticket directly on the board."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        board = _get_visible_board_or_404(slug, request.user, pk)
        data = copy.deepcopy(board.data) if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)
        nodes = list(data.get("nodes") or [])
        edges = list(data.get("edges") or [])
        max_z = max((n.get("zIndex", 2) for n in nodes if isinstance(n, dict) and n.get("type") != "frame"), default=2)

        mode = str(request.data.get("mode") or ("create" if request.data.get("name") else "link")).lower()
        base_x = request.data.get("x")
        base_y = request.data.get("y")
        frame_id = request.data.get("frame_id")
        connect_from_node_id = request.data.get("connect_from_node_id")
        edge_label = request.data.get("edge_label")

        # Determine placement coordinates (inside target frame if specified, else near existing content)
        if base_x is None or base_y is None:
            target_frame = next((n for n in nodes if isinstance(n, dict) and str(n.get("id")) == str(frame_id)), None) if frame_id else None
            if target_frame:
                base_x = float(target_frame.get("x", 0)) + 32
                base_y = float(target_frame.get("y", 0)) + 48
            else:
                existing_tickets = [n for n in nodes if isinstance(n, dict) and n.get("type") == "ticket"]
                base_x = 120 + (len(existing_tickets) % 3) * 340
                base_y = 120 + (len(existing_tickets) // 3) * 170
        else:
            base_x = float(base_x)
            base_y = float(base_y)

        placed_nodes = []
        placed_edges = []

        if mode == "create":
            project_id = request.data.get("project_id") or (str(board.project_id) if board.project_id else None)
            name = str(request.data.get("name") or "").strip()[:MAX_NAME_LENGTH]
            if not project_id:
                return Response({"error": "Provide project_id (or link the board to a project)"}, status=status.HTTP_400_BAD_REQUEST)
            if not name:
                return Response({"error": "Provide a name for the new work item"}, status=status.HTTP_400_BAD_REQUEST)

            membership = (
                ProjectMember.objects.filter(
                    workspace__slug=slug,
                    project_id=project_id,
                    member=request.user,
                    is_active=True,
                    role__gte=ROLE.MEMBER.value,
                    project__archived_at__isnull=True,
                )
                .select_related("project", "workspace")
                .first()
            )
            if not membership:
                return Response({"error": "You need member access to that project"}, status=status.HTTP_403_FORBIDDEN)

            priority = str(request.data.get("priority") or "none").lower()
            if priority not in VALID_PRIORITIES:
                priority = "none"
            description_html = str(request.data.get("description_html") or "").strip() or "<p></p>"
            state = None
            if request.data.get("state_id"):
                state = State.objects.filter(project=membership.project, pk=request.data.get("state_id"), is_triage=False).first()

            assignee_ids = request.data.get("assignee_ids") or []
            if not isinstance(assignee_ids, list):
                assignee_ids = []

            with transaction.atomic():
                issue = Issue.objects.create(
                    workspace=membership.workspace,
                    project=membership.project,
                    name=name,
                    description_html=description_html,
                    priority=priority,
                    state=state,
                    created_by=request.user,
                )
                valid_assignees = ProjectMember.objects.filter(
                    project=membership.project,
                    member_id__in=assignee_ids,
                    is_active=True,
                ).values_list("member_id", flat=True)
                for member_id in valid_assignees:
                    IssueAssignee.objects.get_or_create(
                        issue=issue,
                        assignee_id=member_id,
                        defaults={"workspace": membership.workspace, "project": membership.project},
                    )

            issue = Issue.objects.select_related("project", "state").prefetch_related("assignees").get(pk=issue.pk)
            summary = _serialize_issue_summary(issue)
            convert_node_id = request.data.get("convert_node_id")

            if convert_node_id:
                replaced = None
                for idx, existing in enumerate(nodes):
                    if isinstance(existing, dict) and str(existing.get("id")) == str(convert_node_id):
                        replaced = {
                            "id": str(existing["id"]),
                            "type": "ticket",
                            "x": float(existing.get("x", base_x)),
                            "y": float(existing.get("y", base_y)),
                            "width": max(300, float(existing.get("width", 310))),
                            "height": max(136, min(180, float(existing.get("height", 136)))),
                            "issueId": summary["id"],
                            "projectId": summary["project_id"],
                            "snapshot": _ticket_snapshot_from_summary(summary),
                            "zIndex": existing.get("zIndex", max_z + 1),
                        }
                        nodes[idx] = replaced
                        break
                if replaced:
                    placed_nodes.append(replaced)
                else:
                    return Response({"error": f"Node {convert_node_id} not found on board"}, status=status.HTTP_404_NOT_FOUND)
            else:
                max_z += 1
                ticket_node = {
                    "id": f"ticket-{uuid.uuid4().hex[:8]}",
                    "type": "ticket",
                    "x": base_x,
                    "y": base_y,
                    "width": 310,
                    "height": 136,
                    "issueId": summary["id"],
                    "projectId": summary["project_id"],
                    "snapshot": _ticket_snapshot_from_summary(summary),
                    "zIndex": max_z,
                }
                nodes.append(ticket_node)
                placed_nodes.append(ticket_node)
        else:
            raw_issue_ids = request.data.get("issue_ids") or ([] if not request.data.get("issue_id") else [request.data.get("issue_id")])
            if not isinstance(raw_issue_ids, list) or not raw_issue_ids:
                return Response({"error": "Provide issue_ids to link onto the board"}, status=status.HTTP_400_BAD_REQUEST)
            valid_uuids = []
            for raw_id in raw_issue_ids:
                try:
                    valid_uuids.append(str(uuid.UUID(str(raw_id))))
                except ValueError:
                    continue
            project_ids = _accessible_project_ids(slug, request.user)
            issues = list(
                Issue.issue_objects.filter(
                    workspace__slug=slug,
                    project_id__in=project_ids,
                    pk__in=valid_uuids,
                )
                .select_related("project", "state")
                .prefetch_related("assignees")
            )
            if not issues:
                return Response({"error": "No accessible work items found for the given issue_ids"}, status=status.HTTP_404_NOT_FOUND)

            for idx, issue in enumerate(issues):
                summary = _serialize_issue_summary(issue)
                max_z += 1
                ticket_node = {
                    "id": f"ticket-{uuid.uuid4().hex[:8]}",
                    "type": "ticket",
                    "x": base_x + (idx % 3) * 336,
                    "y": base_y + (idx // 3) * 164,
                    "width": 310,
                    "height": 136,
                    "issueId": summary["id"],
                    "projectId": summary["project_id"],
                    "snapshot": _ticket_snapshot_from_summary(summary),
                    "zIndex": max_z,
                }
                nodes.append(ticket_node)
                placed_nodes.append(ticket_node)

        if connect_from_node_id and placed_nodes:
            for pnode in placed_nodes:
                edge = {
                    "id": f"edge-{uuid.uuid4().hex[:8]}",
                    "fromNodeId": str(connect_from_node_id),
                    "toNodeId": pnode["id"],
                    "color": "#3B82F6",
                    "strokeWidth": 2,
                    "strokeStyle": "solid",
                    "curve": "curved",
                    "endArrow": True,
                }
                if edge_label:
                    edge["label"] = str(edge_label)
                edges.append(edge)
                placed_edges.append(edge)

        data["version"] = data.get("version", 1)
        data["nodes"] = nodes
        data["edges"] = edges
        board.data = data
        board.thumbnail_summary = _compute_thumbnail_summary(data)
        board.save()

        linked_issues, project_states = _hydrate_linked_issues(slug, request.user, data)
        return Response(
            {
                "board_id": str(board.id),
                "placed_nodes": placed_nodes,
                "placed_edges": placed_edges,
                "linked_issues": linked_issues,
                "project_states": project_states,
            },
            status=status.HTTP_201_CREATED,
        )


class BoardGenerateArchitectureEndpoint(BaseAPIView):
    """Generate a multi-tier cloud/system architecture diagram from a natural-language prompt via Anthropic Claude API."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        from plane.utils.board_arch_ai import generate_architecture_diagram

        board = _get_visible_board_or_404(slug, request.user, pk)
        prompt = str(request.data.get("prompt") or "").strip()
        if not prompt:
            return Response({"error": "prompt is required"}, status=status.HTTP_400_BAD_REQUEST)

        direction = str(request.data.get("direction") or "LR").upper()
        replace = bool(request.data.get("replace", False))
        apply_to_board = bool(request.data.get("apply", True))
        render_style = str(request.data.get("render_style") or "").strip().lower()

        generated, model_used = generate_architecture_diagram(prompt, direction=direction)

        if apply_to_board:
            data = copy.deepcopy(board.data) if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)
            existing_nodes = [] if replace else list(data.get("nodes") or [])
            existing_edges = [] if replace else list(data.get("edges") or [])

            offset_y = 0
            if existing_nodes:
                max_y = max((float(n.get("y", 0)) + float(n.get("height", 0)) for n in existing_nodes if isinstance(n, dict)), default=0)
                offset_y = max(0, round(max_y + 100))

            shifted_nodes = [
                {**n, "y": round(float(n.get("y", 0)) + offset_y)} for n in generated["nodes"]
            ]
            data["version"] = data.get("version", 1)
            data["nodes"] = existing_nodes + shifted_nodes
            data["edges"] = existing_edges + generated["edges"]
            if render_style in ("clean", "sketch"):
                data["renderStyle"] = render_style

            board.data = data
            board.thumbnail_summary = _compute_thumbnail_summary(data)
            board.save()
            generated["nodes"] = shifted_nodes

        return Response(
            {
                "board_id": str(board.id),
                "model": model_used,
                "applied": apply_to_board,
                **generated,
            },
            status=status.HTTP_200_OK,
        )


class BoardArchCatalogEndpoint(BaseAPIView):
    """List supported cloud/enterprise architecture icons (AWS, Azure, GCP, Oracle, Salesforce, Snowflake, K8s) and VPC/Subnet zone presets."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        from plane.utils.board_arch_ai import get_arch_catalog

        category = request.query_params.get("category") or ""
        search = request.query_params.get("search") or ""
        return Response(get_arch_catalog(category=category, search=search), status=status.HTTP_200_OK)


class BoardApplyCodeEndpoint(BaseAPIView):
    """Parse Eraser-style Diagram-as-Code OR Mermaid flowchart syntax and place auto-laid-out architecture nodes & edges onto a board."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        from plane.utils.board_arch_ai import parse_diagram_code_to_layout

        board = _get_visible_board_or_404(slug, request.user, pk)
        code = str(request.data.get("code") or "").strip()
        if not code:
            return Response({"error": "code is required"}, status=status.HTTP_400_BAD_REQUEST)

        direction = str(request.data.get("direction") or "").strip().upper()
        replace = bool(request.data.get("replace", False))
        render_style = str(request.data.get("render_style") or "").strip().lower()

        generated = parse_diagram_code_to_layout(code, direction_override=direction)
        data = copy.deepcopy(board.data) if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)
        existing_nodes = [] if replace else list(data.get("nodes") or [])
        existing_edges = [] if replace else list(data.get("edges") or [])

        offset_y = 0
        if existing_nodes:
            max_y = max(
                (float(n.get("y", 0)) + float(n.get("height", 0)) for n in existing_nodes if isinstance(n, dict)),
                default=0,
            )
            offset_y = max(0, round(max_y + 100))

        shifted_nodes = [{**n, "y": round(float(n.get("y", 0)) + offset_y)} for n in generated["nodes"]]
        data["version"] = data.get("version", 1)
        data["nodes"] = existing_nodes + shifted_nodes
        data["edges"] = existing_edges + generated["edges"]
        if render_style in ("clean", "sketch"):
            data["renderStyle"] = render_style

        board.data = data
        board.thumbnail_summary = _compute_thumbnail_summary(data)
        board.save()

        return Response(
            {
                "board_id": str(board.id),
                "applied": True,
                "nodes": shifted_nodes,
                "edges": generated["edges"],
                "eraser_dsl": generated["eraser_dsl"],
                "direction": generated["direction"],
            },
            status=status.HTTP_200_OK,
        )


class BoardStyleEndpoint(BaseAPIView):
    """Switch a board between Clean (Lucidchart/Eraser) and Sketch (Excalidraw) style, and/or lock/unlock architecture nodes for Annotate mode."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def patch(self, request, slug, pk):
        board = _get_visible_board_or_404(slug, request.user, pk)
        data = copy.deepcopy(board.data) if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)

        render_style = str(request.data.get("render_style") or "").strip().lower()
        if render_style:
            if render_style not in ("clean", "sketch"):
                return Response({"error": "render_style must be 'clean' or 'sketch'"}, status=status.HTTP_400_BAD_REQUEST)
            data["renderStyle"] = render_style

        locked_count = 0
        if "lock_diagram" in request.data and request.data.get("lock_diagram") is not None:
            lock_val = bool(request.data.get("lock_diagram"))
            next_nodes = []
            for n in data.get("nodes") or []:
                if isinstance(n, dict) and n.get("type") in ("arch", "frame", "embed"):
                    next_nodes.append({**n, "locked": lock_val})
                    locked_count += 1
                else:
                    next_nodes.append(n)
            data["nodes"] = next_nodes

        board.data = data
        board.thumbnail_summary = _compute_thumbnail_summary(data)
        board.save()

        return Response(
            {
                "board_id": str(board.id),
                "renderStyle": data.get("renderStyle") or "clean",
                "affected_backdrop_nodes": locked_count,
            },
            status=status.HTTP_200_OK,
        )
