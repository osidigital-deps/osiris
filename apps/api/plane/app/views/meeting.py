# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Whisper Flow Meetings API (fork feature). See plane/db/models/meeting.py.

GET    meetings/                             list workspace meetings + capabilities
POST   meetings/                             start/create a meeting (recording or pasted transcript)
GET    meetings/<id>/                        full meeting detail + hydrated created tickets + members/projects
PATCH  meetings/<id>/                        update title, project, board, transcript, or action items
DELETE meetings/<id>/                        delete a meeting
POST   meetings/<id>/transcribe-chunk/       upload an audio chunk (<5MB) for Whisper transcription
POST   meetings/<id>/finalize/               end meeting, transcribe final audio if sent, summarize & extract tickets
POST   meetings/<id>/create-tickets/         turn selected action items into real Plane work items (and optionally drop onto a Board)
"""

# Python imports
import copy
import uuid
from datetime import date

# Django imports
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

# Module imports
from . import BaseAPIView
from .board import (
    _accessible_project_ids,
    _compute_thumbnail_summary,
    _resolve_optional_project,
    _serialize_issue_summary,
    _ticket_snapshot_from_summary,
    _user_display_name,
    DEFAULT_BOARD_DATA,
)
from plane.app.permissions import ROLE, allow_permission
from plane.db.models import (
    Board,
    Issue,
    IssueAssignee,
    Meeting,
    Project,
    ProjectMember,
    State,
    Workspace,
    WorkspaceMember,
)
from plane.utils.meeting_ai import (
    VALID_PRIORITIES,
    ai_summary_available,
    analyze_meeting_transcript,
    transcribe_audio_bytes,
    whisper_available,
)

MAX_TITLE_LENGTH = 255
MAX_AUDIO_CHUNK_BYTES = 24 * 1024 * 1024  # 24 MB


def _workspace_members_payload(workspace_slug):
    memberships = (
        WorkspaceMember.objects.filter(workspace__slug=workspace_slug, is_active=True, role__gte=ROLE.MEMBER.value)
        .select_related("member")
        .order_by("member__first_name", "member__email")
    )
    out = []
    for wm in memberships:
        u = wm.member
        full_name = f"{u.first_name or ''} {u.last_name or ''}".strip()
        out.append(
            {
                "id": str(u.id),
                "display_name": u.display_name or full_name or u.email,
                "full_name": full_name,
                "first_name": u.first_name or "",
                "email": u.email,
            }
        )
    return out


def _accessible_projects_payload(workspace_slug, user):
    project_ids = _accessible_project_ids(workspace_slug, user)
    projects = Project.objects.filter(pk__in=project_ids, archived_at__isnull=True).order_by("name")
    states_by_project = {}
    for st in State.objects.filter(project_id__in=project_ids, is_triage=False).order_by("sequence"):
        states_by_project.setdefault(str(st.project_id), []).append(
            {"id": str(st.id), "name": st.name, "color": st.color, "group": st.group, "default": st.default}
        )
    return [
        {
            "id": str(p.id),
            "name": p.name,
            "identifier": p.identifier,
            "states": states_by_project.get(str(p.id), []),
        }
        for p in projects
    ]


def _visible_meetings_qs(workspace_slug, user):
    """Return meetings in this workspace visible to `user`: all public meetings plus the user's own private meetings."""
    return Meeting.objects.filter(workspace__slug=workspace_slug).filter(Q(is_public=True) | Q(created_by=user))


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


def _meeting_summary_json(meeting, user=None):
    items = meeting.action_items if isinstance(meeting.action_items, list) else []
    created_count = sum(1 for item in items if isinstance(item, dict) and item.get("issue_id"))
    is_owner = bool(user and meeting.created_by_id and str(meeting.created_by_id) == str(user.id))
    return {
        "id": str(meeting.id),
        "title": meeting.title,
        "status": meeting.status,
        "is_public": bool(meeting.is_public),
        "visibility": "public" if meeting.is_public else "private",
        "is_owner": is_owner,
        "created_by_id": str(meeting.created_by_id) if meeting.created_by_id else None,
        "started_at": meeting.started_at.isoformat() if meeting.started_at else None,
        "ended_at": meeting.ended_at.isoformat() if meeting.ended_at else None,
        "duration_seconds": meeting.duration_seconds,
        "project_id": str(meeting.project_id) if meeting.project_id else None,
        "project_name": meeting.project.name if meeting.project else None,
        "project_identifier": meeting.project.identifier if meeting.project else None,
        "board_id": str(meeting.board_id) if meeting.board_id else None,
        "board_name": meeting.board.name if meeting.board else None,
        "transcription_provider": meeting.transcription_provider,
        "summary": meeting.summary,
        "summary_model": meeting.summary_model,
        "auto_create_tickets": meeting.auto_create_tickets,
        "action_item_count": len(items),
        "created_ticket_count": created_count,
        "created_at": meeting.created_at.isoformat() if meeting.created_at else None,
        "updated_at": meeting.updated_at.isoformat() if meeting.updated_at else None,
        "created_by_name": _user_display_name(meeting.created_by),
    }


def _meeting_detail_json(meeting, workspace_slug, user):
    payload = _meeting_summary_json(meeting, user=user)
    payload["can_change_visibility"] = payload["is_owner"] or _is_workspace_admin(workspace_slug, user)
    payload["transcript"] = meeting.transcript or ""
    payload["transcript_segments"] = meeting.transcript_segments if isinstance(meeting.transcript_segments, list) else []
    payload["key_decisions"] = meeting.key_decisions if isinstance(meeting.key_decisions, list) else []
    payload["topics"] = meeting.topics if isinstance(meeting.topics, list) else []
    payload["action_items"] = meeting.action_items if isinstance(meeting.action_items, list) else []
    payload["attendees"] = meeting.attendees if isinstance(meeting.attendees, list) else []
    payload["capabilities"] = {
        "whisper_available": whisper_available(),
        "ai_summary_available": ai_summary_available(),
    }
    payload["projects"] = _accessible_projects_payload(workspace_slug, user)
    payload["members"] = _workspace_members_payload(workspace_slug)
    return payload


def _resolve_optional_board(workspace_slug, board_id):
    if board_id in (None, ""):
        return None
    try:
        uuid.UUID(str(board_id))
    except ValueError:
        return False
    board = Board.objects.filter(workspace__slug=workspace_slug, pk=board_id).first()
    return board if board else False


def _create_tickets_from_action_items(meeting, workspace_slug, user, item_ids=None, default_project_id=None, drop_on_board_id=None):
    """Turn selected action items on a meeting into real Plane Issues and optionally drop them on a Board."""
    items = copy.deepcopy(meeting.action_items if isinstance(meeting.action_items, list) else [])
    target_set = set(str(i) for i in item_ids) if item_ids is not None else None
    fallback_project_id = default_project_id or (str(meeting.project_id) if meeting.project_id else None)

    accessible_memberships = {
        str(pm.project_id): pm
        for pm in ProjectMember.objects.filter(
            workspace__slug=workspace_slug,
            member=user,
            is_active=True,
            role__gte=ROLE.MEMBER.value,
            project__archived_at__isnull=True,
        ).select_related("project", "workspace")
    }

    created_issues = []
    errors = []

    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "")
        if item.get("issue_id"):
            continue  # Already converted to a ticket
        if target_set is not None:
            if item_id not in target_set:
                continue
        elif not item.get("selected", True):
            continue

        pid = str(item.get("project_id") or fallback_project_id or "")
        if not pid or pid not in accessible_memberships:
            errors.append(f"Skipped '{item.get('title', '')}': select a valid project")
            continue

        membership = accessible_memberships[pid]
        title = str(item.get("title") or "").strip()[:MAX_TITLE_LENGTH]
        if not title:
            continue
        description_html = str(item.get("description_html") or "").strip() or f"<p>From meeting: {meeting.title}</p>"
        priority = str(item.get("priority") or "medium").lower()
        if priority not in VALID_PRIORITIES:
            priority = "medium"

        target_date = None
        raw_due = item.get("target_date")
        if raw_due:
            try:
                target_date = date.fromisoformat(str(raw_due))
            except ValueError:
                target_date = None

        state = None
        if item.get("state_id"):
            state = State.objects.filter(project=membership.project, pk=item.get("state_id"), is_triage=False).first()

        with transaction.atomic():
            issue = Issue.objects.create(
                workspace=membership.workspace,
                project=membership.project,
                name=title,
                description_html=description_html,
                priority=priority,
                state=state,
                target_date=target_date,
                created_by=user,
            )
            assignee_id = item.get("assignee_id")
            if assignee_id:
                try:
                    uuid.UUID(str(assignee_id))
                    if ProjectMember.objects.filter(
                        project=membership.project, member_id=assignee_id, is_active=True
                    ).exists():
                        IssueAssignee.objects.get_or_create(
                            issue=issue,
                            assignee_id=assignee_id,
                            defaults={"workspace": membership.workspace, "project": membership.project},
                        )
                except ValueError:
                    pass

        issue = Issue.objects.select_related("project", "state").prefetch_related("assignees").get(pk=issue.pk)
        summary = _serialize_issue_summary(issue)
        item["issue_id"] = summary["id"]
        item["issue_identifier"] = summary["identifier"]
        item["project_id"] = summary["project_id"]
        created_issues.append(summary)

    meeting.action_items = items
    meeting.save()

    board_placed_count = 0
    board_target_id = drop_on_board_id or (str(meeting.board_id) if meeting.board_id and drop_on_board_id is not False else None)
    if board_target_id and created_issues:
        board = Board.objects.filter(workspace__slug=workspace_slug, pk=board_target_id).first()
        if board:
            data = copy.deepcopy(board.data) if isinstance(board.data, dict) and board.data else copy.deepcopy(DEFAULT_BOARD_DATA)
            nodes = list(data.get("nodes") or [])
            max_z = max((n.get("zIndex", 2) for n in nodes if isinstance(n, dict) and n.get("type") != "frame"), default=2)

            # Place a neat frame for this meeting's generated tickets
            base_x = 120
            existing_y = [float(n.get("y", 0)) + float(n.get("height", 0)) for n in nodes if isinstance(n, dict)]
            base_y = (max(existing_y) + 80) if existing_y else 80
            cols = min(3, len(created_issues))
            rows = (len(created_issues) + cols - 1) // cols
            frame_w = max(380, cols * 336 + 44)
            frame_h = max(210, rows * 164 + 68)
            frame_id = f"frame-{uuid.uuid4().hex[:8]}"
            nodes.append(
                {
                    "id": frame_id,
                    "type": "frame",
                    "x": base_x,
                    "y": base_y,
                    "width": frame_w,
                    "height": frame_h,
                    "title": f"Meeting: {meeting.title}",
                    "fill": "#EFF6FF",
                    "stroke": "#93C5FD",
                    "zIndex": 0,
                }
            )
            for idx, summary in enumerate(created_issues):
                max_z += 1
                nodes.append(
                    {
                        "id": f"ticket-{uuid.uuid4().hex[:8]}",
                        "type": "ticket",
                        "x": base_x + 28 + (idx % cols) * 336,
                        "y": base_y + 44 + (idx // cols) * 164,
                        "width": 310,
                        "height": 136,
                        "issueId": summary["id"],
                        "projectId": summary["project_id"],
                        "snapshot": _ticket_snapshot_from_summary(summary),
                        "zIndex": max_z,
                    }
                )
                board_placed_count += 1
            data["version"] = data.get("version", 1)
            data["nodes"] = nodes
            board.data = data
            board.thumbnail_summary = _compute_thumbnail_summary(data)
            board.save()

    return created_issues, errors, board_placed_count


class MeetingListCreateEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        queryset = (
            _visible_meetings_qs(slug, request.user)
            .select_related("project", "board", "created_by")
            .order_by("-created_at")
        )
        visibility = (request.query_params.get("visibility") or "").strip().lower()
        if visibility == "public":
            queryset = queryset.filter(is_public=True)
        elif visibility == "private":
            queryset = queryset.filter(is_public=False, created_by=request.user)

        project_id = request.query_params.get("project_id")
        if project_id:
            try:
                uuid.UUID(str(project_id))
                queryset = queryset.filter(project_id=project_id)
            except ValueError:
                queryset = queryset.none()

        board_id = request.query_params.get("board_id")
        if board_id:
            try:
                uuid.UUID(str(board_id))
                queryset = queryset.filter(board_id=board_id)
            except ValueError:
                queryset = queryset.none()

        search = (request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search) | Q(summary__icontains=search) | Q(transcript__icontains=search)
            )

        return Response(
            {
                "meetings": [_meeting_summary_json(m, user=request.user) for m in queryset[:100]],
                "capabilities": {
                    "whisper_available": whisper_available(),
                    "ai_summary_available": ai_summary_available(),
                },
                "projects": _accessible_projects_payload(slug, request.user),
            },
            status=status.HTTP_200_OK,
        )

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        title = str(request.data.get("title") or "").strip()[:MAX_TITLE_LENGTH]
        if not title:
            title = f"Meeting - {timezone.now().strftime('%b %d, %H:%M')}"

        project = _resolve_optional_project(slug, request.data.get("project_id"))
        if project is False:
            return Response({"error": "Invalid project_id for this workspace"}, status=status.HTTP_400_BAD_REQUEST)

        board = _resolve_optional_board(slug, request.data.get("board_id"))
        if board is False:
            return Response({"error": "Invalid board_id for this workspace"}, status=status.HTTP_400_BAD_REQUEST)

        auto_create = bool(request.data.get("auto_create_tickets", False))
        is_public = bool(_parse_is_public(request.data, default=False))
        attendees = request.data.get("attendees") if isinstance(request.data.get("attendees"), list) else []
        initial_transcript = str(request.data.get("transcript") or "").strip()

        meeting = Meeting.objects.create(
            workspace=workspace,
            project=project,
            board=board,
            title=title,
            status=Meeting.STATUS_RECORDING if not initial_transcript else Meeting.STATUS_PROCESSING,
            started_at=timezone.now(),
            transcript=initial_transcript,
            transcription_provider="manual" if initial_transcript else "",
            attendees=attendees,
            auto_create_tickets=auto_create,
            is_public=is_public,
            created_by=request.user,
        )

        # If caller supplied a full transcript directly (paste/import/MCP), analyze immediately
        if initial_transcript and request.data.get("analyze_now", True):
            members = _workspace_members_payload(slug)
            analysis, model_used = analyze_meeting_transcript(
                meeting.title,
                initial_transcript,
                members,
                str(project.id) if project else None,
            )
            meeting.summary = analysis["summary"]
            meeting.key_decisions = analysis["key_decisions"]
            meeting.topics = analysis["topics"]
            meeting.action_items = analysis["action_items"]
            meeting.summary_model = model_used
            meeting.ended_at = timezone.now()
            meeting.status = Meeting.STATUS_COMPLETED
            meeting.save()

            if auto_create and project:
                _create_tickets_from_action_items(
                    meeting,
                    slug,
                    request.user,
                    default_project_id=str(project.id),
                    drop_on_board_id=str(board.id) if board else None,
                )

        meeting = Meeting.objects.select_related("project", "board", "created_by").get(pk=meeting.pk)
        return Response(_meeting_detail_json(meeting, slug, request.user), status=status.HTTP_201_CREATED)


class MeetingDetailEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug, pk):
        meeting = get_object_or_404(
            _visible_meetings_qs(slug, request.user).select_related("project", "board", "created_by"),
            pk=pk,
        )
        return Response(_meeting_detail_json(meeting, slug, request.user), status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def patch(self, request, slug, pk):
        meeting = get_object_or_404(
            _visible_meetings_qs(slug, request.user).select_related("project", "board", "created_by"),
            pk=pk,
        )
        if "is_public" in request.data or "visibility" in request.data:
            new_public = _parse_is_public(request.data, default=None)
            if new_public is not None and new_public != meeting.is_public:
                is_owner = bool(meeting.created_by_id and str(meeting.created_by_id) == str(request.user.id))
                if not is_owner and not _is_workspace_admin(slug, request.user):
                    return Response(
                        {"error": "Only the meeting owner or a workspace admin can change visibility"},
                        status=status.HTTP_403_FORBIDDEN,
                    )
                meeting.is_public = new_public
        if "title" in request.data:
            cleaned = str(request.data.get("title") or "").strip()[:MAX_TITLE_LENGTH]
            if cleaned:
                meeting.title = cleaned
        if "project_id" in request.data:
            project = _resolve_optional_project(slug, request.data.get("project_id"))
            if project is False:
                return Response({"error": "Invalid project_id for this workspace"}, status=status.HTTP_400_BAD_REQUEST)
            meeting.project = project
        if "board_id" in request.data:
            board = _resolve_optional_board(slug, request.data.get("board_id"))
            if board is False:
                return Response({"error": "Invalid board_id for this workspace"}, status=status.HTTP_400_BAD_REQUEST)
            meeting.board = board
        if "transcript" in request.data:
            meeting.transcript = str(request.data.get("transcript") or "")
        if "summary" in request.data:
            meeting.summary = str(request.data.get("summary") or "")
        if "action_items" in request.data and isinstance(request.data.get("action_items"), list):
            meeting.action_items = request.data.get("action_items")
        if "auto_create_tickets" in request.data:
            meeting.auto_create_tickets = bool(request.data.get("auto_create_tickets"))
        if "duration_seconds" in request.data:
            try:
                meeting.duration_seconds = max(0, int(request.data.get("duration_seconds") or 0))
            except (TypeError, ValueError):
                pass

        meeting.save()
        meeting = Meeting.objects.select_related("project", "board", "created_by").get(pk=meeting.pk)
        return Response(_meeting_detail_json(meeting, slug, request.user), status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def delete(self, request, slug, pk):
        meeting = get_object_or_404(_visible_meetings_qs(slug, request.user), pk=pk)
        is_owner = bool(meeting.created_by_id and str(meeting.created_by_id) == str(request.user.id))
        if not is_owner and not _is_workspace_admin(slug, request.user):
            return Response(
                {"error": "Only the meeting owner or a workspace admin can delete this meeting"},
                status=status.HTTP_403_FORBIDDEN,
            )
        meeting.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeetingTranscribeChunkEndpoint(BaseAPIView):
    """Upload a speech audio chunk (or full audio recording) for server-side Whisper transcription."""

    parser_classes = (MultiPartParser, FormParser, JSONParser)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        meeting = get_object_or_404(_visible_meetings_qs(slug, request.user), pk=pk)
        audio_file = request.FILES.get("audio")
        if not audio_file:
            return Response({"error": "No audio file uploaded"}, status=status.HTTP_400_BAD_REQUEST)
        if audio_file.size > MAX_AUDIO_CHUNK_BYTES:
            return Response({"error": "Audio file exceeds 24 MB chunk limit"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            offset_seconds = float(request.data.get("offset_seconds") or 0.0)
        except (TypeError, ValueError):
            offset_seconds = 0.0

        audio_bytes = audio_file.read()
        try:
            result = transcribe_audio_bytes(audio_bytes, filename=audio_file.name, offset_seconds=offset_seconds)
        except RuntimeError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        if result is None:
            return Response(
                {
                    "transcribed": False,
                    "whisper_available": False,
                    "message": "Server Whisper endpoint is not configured; live browser speech transcript will be used.",
                },
                status=status.HTTP_200_OK,
            )

        chunk_text = result["text"]
        if chunk_text:
            meeting.transcript = f"{meeting.transcript}\n{chunk_text}".strip() if meeting.transcript else chunk_text
            segments = list(meeting.transcript_segments) if isinstance(meeting.transcript_segments, list) else []
            segments.extend(result["segments"])
            meeting.transcript_segments = segments
            meeting.transcription_provider = "whisper"
            meeting.save()

        return Response(
            {
                "transcribed": True,
                "whisper_available": True,
                "chunk_text": chunk_text,
                "segments": result["segments"],
                "transcript": meeting.transcript,
            },
            status=status.HTTP_200_OK,
        )


class MeetingFinalizeEndpoint(BaseAPIView):
    """End a meeting (or re-analyze an existing transcript), run Whisper if audio uploaded,
    generate AI summary & action items, and optionally auto-create Plane tickets."""

    parser_classes = (MultiPartParser, FormParser, JSONParser)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        meeting = get_object_or_404(
            _visible_meetings_qs(slug, request.user).select_related("project", "board", "created_by"),
            pk=pk,
        )

        # Optional audio upload during finalize (e.g. short recording or uploaded file)
        audio_file = request.FILES.get("audio")
        if audio_file and audio_file.size <= MAX_AUDIO_CHUNK_BYTES:
            try:
                whisper_result = transcribe_audio_bytes(audio_file.read(), filename=audio_file.name)
                if whisper_result and whisper_result["text"]:
                    meeting.transcript = (
                        f"{meeting.transcript}\n{whisper_result['text']}".strip()
                        if meeting.transcript
                        else whisper_result["text"]
                    )
                    segs = list(meeting.transcript_segments) if isinstance(meeting.transcript_segments, list) else []
                    segs.extend(whisper_result["segments"])
                    meeting.transcript_segments = segs
                    meeting.transcription_provider = "whisper"
            except RuntimeError:
                pass  # Fall back cleanly to browser-captured transcript if present

        # Merge browser live speech transcript if Whisper didn't already populate transcript (or if explicit transcript sent)
        incoming_transcript = str(request.data.get("transcript") or "").strip()
        if incoming_transcript and (not meeting.transcript or request.data.get("replace_transcript") in (True, "true", "1")):
            meeting.transcript = incoming_transcript
            if not meeting.transcription_provider:
                meeting.transcription_provider = str(request.data.get("transcription_provider") or "browser_speech")[:64]

        incoming_segments = request.data.get("segments")
        if isinstance(incoming_segments, list) and incoming_segments and not meeting.transcript_segments:
            meeting.transcript_segments = incoming_segments

        if "duration_seconds" in request.data:
            try:
                meeting.duration_seconds = max(0, int(float(request.data.get("duration_seconds") or 0)))
            except (TypeError, ValueError):
                pass

        if "project_id" in request.data and request.data.get("project_id"):
            project = _resolve_optional_project(slug, request.data.get("project_id"))
            if project and project is not False:
                meeting.project = project

        auto_create_param = request.data.get("auto_create_tickets")
        if auto_create_param is not None:
            meeting.auto_create_tickets = str(auto_create_param).lower() in ("true", "1", "yes")

        meeting.status = Meeting.STATUS_PROCESSING
        meeting.ended_at = timezone.now()
        meeting.save()

        members = _workspace_members_payload(slug)
        analysis, model_used = analyze_meeting_transcript(
            meeting.title,
            meeting.transcript,
            members,
            str(meeting.project_id) if meeting.project_id else None,
        )

        # Preserve any already-created tickets when re-analyzing
        existing_created = [
            item
            for item in (meeting.action_items if isinstance(meeting.action_items, list) else [])
            if isinstance(item, dict) and item.get("issue_id")
        ]
        existing_titles = {str(item.get("title") or "").strip().lower() for item in existing_created}
        new_items = [
            item for item in analysis["action_items"] if str(item.get("title") or "").strip().lower() not in existing_titles
        ]

        meeting.summary = analysis["summary"]
        meeting.key_decisions = analysis["key_decisions"]
        meeting.topics = analysis["topics"]
        meeting.action_items = existing_created + new_items
        meeting.summary_model = model_used
        meeting.status = Meeting.STATUS_COMPLETED
        meeting.save()

        created_issues = []
        board_placed_count = 0
        if meeting.auto_create_tickets and meeting.project_id:
            created_issues, _, board_placed_count = _create_tickets_from_action_items(
                meeting,
                slug,
                request.user,
                default_project_id=str(meeting.project_id),
                drop_on_board_id=str(meeting.board_id) if meeting.board_id else None,
            )

        meeting = Meeting.objects.select_related("project", "board", "created_by").get(pk=meeting.pk)
        payload = _meeting_detail_json(meeting, slug, request.user)
        payload["auto_created_issues"] = created_issues
        payload["board_placed_count"] = board_placed_count
        return Response(payload, status=status.HTTP_200_OK)


class MeetingCreateTicketsEndpoint(BaseAPIView):
    """Convert selected (or all uncreated) action items from a meeting into real Plane work items,
    and optionally drop them onto a Board."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug, pk):
        meeting = get_object_or_404(
            _visible_meetings_qs(slug, request.user).select_related("project", "board", "created_by"),
            pk=pk,
        )
        # Allow saving edited action_items right before creating tickets
        if isinstance(request.data.get("action_items"), list):
            meeting.action_items = request.data.get("action_items")
            meeting.save()

        item_ids = request.data.get("item_ids")
        if item_ids is not None and not isinstance(item_ids, list):
            item_ids = None

        default_project_id = request.data.get("project_id") or (str(meeting.project_id) if meeting.project_id else None)
        drop_on_board_id = request.data.get("board_id", False)

        created_issues, errors, board_placed_count = _create_tickets_from_action_items(
            meeting,
            slug,
            request.user,
            item_ids=item_ids,
            default_project_id=default_project_id,
            drop_on_board_id=drop_on_board_id,
        )

        meeting = Meeting.objects.select_related("project", "board", "created_by").get(pk=meeting.pk)
        payload = _meeting_detail_json(meeting, slug, request.user)
        payload["created_issues"] = created_issues
        payload["errors"] = errors
        payload["board_placed_count"] = board_placed_count
        return Response(payload, status=status.HTTP_201_CREATED)
