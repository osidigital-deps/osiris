"""OSI fork: Whisper Flow meeting recordings, transcripts, AI summaries, and action-items-to-tickets."""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP

from plane_mcp.client import get_plane_client_context
from plane_mcp.fork_api import ForkApi
from plane_mcp.toolkit import Action, build_annotations, build_description, coerce_list, missing, one_of

NAME = "meeting"
TITLE = "Whisper Flow meetings"

VISIBILITIES = ("private", "public")

ACTIONS = (
    Action(
        "list",
        optional=("project_id", "board_id", "search", "visibility"),
        note="list visible meetings (public workspace meetings + your own private meetings) with summary and ticket counts",
        read=True,
    ),
    Action(
        "retrieve",
        ("meeting_id",),
        note="get full meeting transcript, executive summary, key decisions, topics, and action items",
        read=True,
    ),
    Action(
        "create",
        ("title",),
        ("project_id", "board_id", "transcript", "attendees", "auto_create_tickets", "is_public", "analyze_now"),
        note="create a meeting (private by default unless is_public=True; optionally supply transcript to summarize immediately)",
    ),
    Action(
        "update",
        ("meeting_id",),
        ("title", "project_id", "board_id", "transcript", "summary", "action_items", "auto_create_tickets", "is_public"),
        note="update meeting metadata, visibility (is_public), transcript, summary, or editable action items",
    ),
    Action(
        "summarize",
        ("meeting_id",),
        ("transcript", "replace_transcript", "project_id", "duration_seconds", "auto_create_tickets"),
        note="finalize or re-analyze a meeting transcript with AI to produce summary, decisions, and ticket drafts",
    ),
    Action(
        "create_tickets",
        ("meeting_id",),
        ("project_id", "board_id", "item_ids", "action_items"),
        note="convert selected (or all uncreated) meeting action items into Plane work items and optionally drop them onto a board",
    ),
    Action(
        "delete",
        ("meeting_id",),
        note="delete a meeting record",
        destructive=True,
    ),
)

FOOTER = (
    "Supplying transcript to create automatically summarizes the meeting and extracts detailed Plane ticket drafts "
    "(set auto_create_tickets=True together with project_id to immediately create those tickets). "
    "For create_tickets, pass board_id to also place the newly created Plane tickets inside a 'Meeting: <title>' frame "
    "on that infinite canvas board."
)

LEGACY: dict[str, str] = {}


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name=NAME,
        description=build_description("Whisper Flow meeting transcripts, AI summaries, and ticket generation.", ACTIONS, FOOTER),
        annotations=build_annotations(TITLE, ACTIONS),
    )
    def meeting(
        action: Literal[
            "list",
            "retrieve",
            "create",
            "update",
            "summarize",
            "create_tickets",
            "delete",
        ],
        meeting_id: str = "",
        title: str = "",
        project_id: str = "",
        board_id: str = "",
        search: str = "",
        visibility: str = "",
        transcript: str = "",
        summary: str = "",
        attendees: list[str] | None = None,
        action_items: list[dict[str, Any]] | None = None,
        item_ids: list[str] | None = None,
        auto_create_tickets: bool | None = None,  # False disables auto-create; None leaves unchanged
        is_public: bool | None = None,  # False makes private (owner only); True makes visible to workspace; None leaves unchanged
        analyze_now: bool | None = None,  # False skips immediate AI analysis on create; None defaults to True
        replace_transcript: bool = False,
        duration_seconds: int = 0,
    ) -> Any:
        client, workspace_slug = get_plane_client_context()
        api = ForkApi(client)

        if action == "list":
            if visibility and (error := one_of("visibility", visibility, VISIBILITIES)):
                return error
            return api.list_meetings(
                workspace_slug, project_id=project_id, board_id=board_id, search=search, visibility=visibility
            )

        if action == "create":
            if not title:
                return missing(action, "title")
            payload: dict[str, Any] = {"title": title}
            if project_id:
                payload["project_id"] = project_id
            if board_id:
                payload["board_id"] = board_id
            if transcript:
                payload["transcript"] = transcript
            if attendees is not None:
                payload["attendees"] = coerce_list(attendees)
            if auto_create_tickets is not None:
                payload["auto_create_tickets"] = auto_create_tickets
            if is_public is not None:
                payload["is_public"] = is_public
            if analyze_now is not None:
                payload["analyze_now"] = analyze_now
            return api.create_meeting(workspace_slug, payload)

        if not meeting_id:
            return missing(action, "meeting_id")

        if action == "retrieve":
            return api.get_meeting(workspace_slug, meeting_id)

        if action == "update":
            payload = {}
            if title:
                payload["title"] = title
            if project_id:
                payload["project_id"] = project_id
            if board_id:
                payload["board_id"] = board_id
            if transcript:
                payload["transcript"] = transcript
            if summary:
                payload["summary"] = summary
            if action_items is not None:
                payload["action_items"] = action_items
            if auto_create_tickets is not None:
                payload["auto_create_tickets"] = auto_create_tickets
            if is_public is not None:
                payload["is_public"] = is_public
            return api.update_meeting(workspace_slug, meeting_id, payload)

        if action == "summarize":
            payload = {}
            if transcript:
                payload["transcript"] = transcript
            if replace_transcript:
                payload["replace_transcript"] = True
            if project_id:
                payload["project_id"] = project_id
            if duration_seconds:
                payload["duration_seconds"] = duration_seconds
            if auto_create_tickets is not None:
                payload["auto_create_tickets"] = auto_create_tickets
            return api.finalize_meeting(workspace_slug, meeting_id, payload)

        if action == "create_tickets":
            payload = {}
            if project_id:
                payload["project_id"] = project_id
            if board_id:
                payload["board_id"] = board_id
            if item_ids is not None:
                payload["item_ids"] = coerce_list(item_ids)
            if action_items is not None:
                payload["action_items"] = action_items
            return api.create_meeting_tickets(workspace_slug, meeting_id, payload)

        if action == "delete":
            api.delete_meeting(workspace_slug, meeting_id)
            return {"deleted": True, "meeting_id": meeting_id}

        return f"Unknown meeting action: {action}"
