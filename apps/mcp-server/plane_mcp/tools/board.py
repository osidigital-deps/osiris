"""OSI fork: Miro-style infinite canvas boards with sticky notes, shapes, frames, connectors, pen strokes,
and live Plane work item cards (link existing tickets, create new tickets, or convert notes into tickets).
"""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP

from plane_mcp.client import get_plane_client_context
from plane_mcp.fork_api import ForkApi
from plane_mcp.toolkit import Action, build_annotations, build_description, coerce_list, missing, needs, one_of

NAME = "board"
TITLE = "Infinite canvas boards"

PRIORITIES = ("urgent", "high", "medium", "low", "none")

ACTIONS = (
    Action(
        "list",
        optional=("project_id", "search", "starred"),
        note="list boards in the workspace with item counts and project links",
        read=True,
    ),
    Action(
        "retrieve",
        ("board_id",),
        note="get full board canvas (nodes, edges, viewport) plus live hydrated Plane work items",
        read=True,
    ),
    Action(
        "create",
        ("name",),
        ("description", "project_id", "icon_color", "template_key", "data"),
        note="create a new infinite canvas board, optionally seeded with canvas data or a template_key",
    ),
    Action(
        "update",
        ("board_id",),
        ("name", "description", "project_id", "icon_color", "is_starred", "data"),
        note="update board title/metadata, star toggle, or full canvas JSON data",
    ),
    Action(
        "duplicate",
        ("board_id",),
        note="clone an existing board and all of its canvas elements",
    ),
    Action(
        "delete",
        ("board_id",),
        note="delete a board",
        destructive=True,
    ),
    Action(
        "manage_elements",
        ("board_id",),
        ("add_nodes", "update_nodes", "remove_node_ids", "add_edges", "remove_edge_ids"),
        note="add, update, or remove sticky notes, shapes, frames, text, pen strokes, and connector arrows",
    ),
    Action(
        "link_tickets",
        ("board_id", "workitem_ids"),
        ("x", "y", "frame_id", "connect_from_node_id", "edge_label"),
        note="place one or more existing Plane work items onto the board as live ticket cards",
    ),
    Action(
        "create_ticket",
        ("board_id", "name"),
        (
            "project_id",
            "description_html",
            "priority",
            "state_id",
            "assignee_ids",
            "x",
            "y",
            "frame_id",
            "convert_node_id",
            "connect_from_node_id",
            "edge_label",
        ),
        note="create a real Plane work item and place it on the board (or convert an existing sticky/shape in place)",
    ),
    Action(
        "search_tickets",
        optional=("query", "project_id"),
        note="search accessible workspace work items and list project states for linking onto a board",
        read=True,
    ),
    Action(
        "update_ticket",
        ("workitem_id",),
        ("state_id", "priority", "name"),
        note="quick-update a linked work item's state, priority, or title from a board",
    ),
    Action(
        "generate_architecture",
        ("board_id", "prompt"),
        ("direction", "replace", "render_style"),
        note="generate a multi-tier cloud/system architecture diagram with icons, VPC/subnet frames, orthogonal connectors, and Eraser DSL from a prompt",
    ),
    Action(
        "list_arch_catalog",
        optional=("category", "search"),
        note="list all 106 cloud/enterprise icon keys (AWS, Azure, GCP, Oracle, Salesforce, Snowflake, Databricks, SAP, K8s, Docker, GenAI, Network) and 18 VPC/Subnet/Cloud/K8s zone presets",
        read=True,
    ),
    Action(
        "apply_diagram_code",
        ("board_id", "code"),
        ("direction", "replace", "render_style"),
        note="parse Eraser-style Diagram-as-Code OR Mermaid flowchart syntax and auto-layout architecture icons, VPC/subnet frames, and orthogonal connectors onto the board",
    ),
    Action(
        "embed_board",
        ("board_id", "source_board_id"),
        ("title", "x", "y", "width", "height", "locked"),
        note="embed another workspace architecture diagram / board live onto this board (locked by default so users can draw, highlight, and drop stickies/tickets on top)",
    ),
    Action(
        "set_style",
        ("board_id",),
        ("render_style", "lock_diagram"),
        note="switch between Clean (Lucidchart/Eraser) and Sketch (Excalidraw) style and/or lock/unlock architecture/zone/embed layers for Annotate mode",
    ),
)

FOOTER = (
    "Node types for manage_elements add_nodes: 'arch' (iconKey from list_arch_catalog, label, sublabel, provider, accentColor), "
    "'embed' (sourceBoardId, title, locked - embeds another board/architecture diagram live so users can annotate on top), "
    "'sticky' (text, fill), 'shape' (shapeKind: rectangle|rounded|ellipse|"
    "diamond|pill|triangle|hexagon|cylinder|parallelogram, text, fill, stroke), 'frame' (title, badge, strokeStyle, x, y, width, height), "
    "'text' (text, fontSize), 'draw' (points, stroke, strokeWidth, penStyle: pen|highlighter), and 'ticket' (issueId). "
    "Edges for add_edges take fromNodeId, toNodeId, optional curve (curved|straight|elbow), color, strokeStyle "
    "(solid|dashed|dotted), endArrow, label. "
    "For create_ticket, pass convert_node_id to replace a sticky/shape in place while keeping its connector arrows. "
    "priority must be one of urgent, high, medium, low, none. render_style is 'clean' or 'sketch'."
)

LEGACY: dict[str, str] = {}


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name=NAME,
        description=build_description("Infinite canvas whiteboards (Miro-style boards) in Plane.", ACTIONS, FOOTER),
        annotations=build_annotations(TITLE, ACTIONS),
    )
    def board(
        action: Literal[
            "list",
            "retrieve",
            "create",
            "update",
            "duplicate",
            "delete",
            "manage_elements",
            "link_tickets",
            "create_ticket",
            "search_tickets",
            "update_ticket",
            "generate_architecture",
            "list_arch_catalog",
            "apply_diagram_code",
            "embed_board",
            "set_style",
        ],
        board_id: str = "",
        name: str = "",
        description: str = "",
        project_id: str = "",
        icon_color: str = "",
        template_key: str = "",
        is_starred: bool | None = None,  # False means unstar; None means leave unchanged
        starred: bool = False,
        search: str = "",
        query: str = "",
        data: dict[str, Any] | None = None,
        add_nodes: list[dict[str, Any]] | None = None,
        update_nodes: list[dict[str, Any]] | None = None,
        remove_node_ids: list[str] | None = None,
        add_edges: list[dict[str, Any]] | None = None,
        remove_edge_ids: list[str] | None = None,
        workitem_ids: list[str] | None = None,
        workitem_id: str = "",
        description_html: str = "",
        priority: str = "",
        state_id: str = "",
        assignee_ids: list[str] | None = None,
        x: float | None = None,  # 0 is a valid canvas coordinate
        y: float | None = None,  # 0 is a valid canvas coordinate
        frame_id: str = "",
        convert_node_id: str = "",
        connect_from_node_id: str = "",
        edge_label: str = "",
        prompt: str = "",
        code: str = "",
        category: str = "",
        source_board_id: str = "",
        title: str = "",
        width: float | None = None,  # explicit embed width
        height: float | None = None,  # explicit embed height
        locked: bool | None = None,  # False keeps embed unlocked; None defaults to True for markup-ready embeds
        lock_diagram: bool | None = None,  # False unlocks diagram layer; True locks for Annotate mode; None leaves unchanged
        direction: str = "",
        replace: bool = False,
        render_style: str = "",
    ) -> Any:
        client, workspace_slug = get_plane_client_context()
        api = ForkApi(client)

        if action == "list":
            return api.list_boards(workspace_slug, project_id=project_id, search=search, starred=starred)

        if action == "list_arch_catalog":
            return api.get_board_arch_catalog(workspace_slug, category=category, search=search)

        if action == "search_tickets":
            return api.search_board_issues(workspace_slug, query=query, project_id=project_id)

        if action == "update_ticket":
            if not workitem_id:
                return missing(action, "workitem_id")
            if priority and (error := one_of("priority", priority, PRIORITIES)):
                return error
            payload: dict[str, Any] = {}
            if state_id:
                payload["state_id"] = state_id
            if priority:
                payload["priority"] = priority
            if name:
                payload["name"] = name
            return api.quick_update_board_issue(workspace_slug, workitem_id, payload)

        if action == "create":
            if not name:
                return missing(action, "name")
            payload = {"name": name}
            if description:
                payload["description"] = description
            if project_id:
                payload["project_id"] = project_id
            if icon_color:
                payload["icon_color"] = icon_color
            if template_key:
                payload["template_key"] = template_key
            if data is not None:
                payload["data"] = data
            return api.create_board(workspace_slug, payload)

        if not board_id:
            return missing(action, "board_id")

        if action == "retrieve":
            return api.get_board(workspace_slug, board_id)

        if action == "update":
            payload = {}
            if name:
                payload["name"] = name
            if description:
                payload["description"] = description
            if project_id:
                payload["project_id"] = project_id
            if icon_color:
                payload["icon_color"] = icon_color
            if is_starred is not None:
                payload["is_starred"] = is_starred
            if data is not None:
                payload["data"] = data
            return api.update_board(workspace_slug, board_id, payload)

        if action == "duplicate":
            return api.duplicate_board(workspace_slug, board_id)

        if action == "delete":
            api.delete_board(workspace_slug, board_id)
            return {"deleted": True, "board_id": board_id}

        if action == "manage_elements":
            payload = {}
            if add_nodes is not None:
                payload["add_nodes"] = add_nodes
            if update_nodes is not None:
                payload["update_nodes"] = update_nodes
            if remove_node_ids is not None:
                payload["remove_node_ids"] = coerce_list(remove_node_ids)
            if add_edges is not None:
                payload["add_edges"] = add_edges
            if remove_edge_ids is not None:
                payload["remove_edge_ids"] = coerce_list(remove_edge_ids)
            return api.manage_board_elements(workspace_slug, board_id, payload)

        if action == "link_tickets":
            ids = coerce_list(workitem_ids)
            if not ids:
                return missing(action, "workitem_ids")
            payload = {"mode": "link", "issue_ids": ids}
            if x is not None:
                payload["x"] = x
            if y is not None:
                payload["y"] = y
            if frame_id:
                payload["frame_id"] = frame_id
            if connect_from_node_id:
                payload["connect_from_node_id"] = connect_from_node_id
            if edge_label:
                payload["edge_label"] = edge_label
            return api.add_board_tickets(workspace_slug, board_id, payload)

        if action == "create_ticket":
            if err := needs(action, board_id=board_id, name=name):
                return err
            if priority and (error := one_of("priority", priority, PRIORITIES)):
                return error
            payload = {"mode": "create", "name": name}
            if project_id:
                payload["project_id"] = project_id
            if description_html:
                payload["description_html"] = description_html
            if priority:
                payload["priority"] = priority
            if state_id:
                payload["state_id"] = state_id
            if assignee_ids is not None:
                payload["assignee_ids"] = coerce_list(assignee_ids)
            if x is not None:
                payload["x"] = x
            if y is not None:
                payload["y"] = y
            if frame_id:
                payload["frame_id"] = frame_id
            if convert_node_id:
                payload["convert_node_id"] = convert_node_id
            if connect_from_node_id:
                payload["connect_from_node_id"] = connect_from_node_id
            if edge_label:
                payload["edge_label"] = edge_label
            return api.add_board_tickets(workspace_slug, board_id, payload)

        if action == "generate_architecture":
            if err := needs(action, board_id=board_id, prompt=prompt):
                return err
            if direction and (error := one_of("direction", direction.upper(), ("LR", "TB"))):
                return error
            if render_style and (error := one_of("render_style", render_style.lower(), ("clean", "sketch"))):
                return error
            payload = {"prompt": prompt, "apply": True, "replace": replace}
            if direction:
                payload["direction"] = direction.upper()
            if render_style:
                payload["render_style"] = render_style.lower()
            return api.generate_board_architecture(workspace_slug, board_id, payload)

        if action == "apply_diagram_code":
            if err := needs(action, board_id=board_id, code=code):
                return err
            if direction and (error := one_of("direction", direction.upper(), ("LR", "TB"))):
                return error
            if render_style and (error := one_of("render_style", render_style.lower(), ("clean", "sketch"))):
                return error
            payload = {"code": code, "replace": replace}
            if direction:
                payload["direction"] = direction.upper()
            if render_style:
                payload["render_style"] = render_style.lower()
            return api.apply_board_diagram_code(workspace_slug, board_id, payload)

        if action == "embed_board":
            if err := needs(action, board_id=board_id, source_board_id=source_board_id):
                return err
            node_spec: dict[str, Any] = {
                "type": "embed",
                "sourceBoardId": source_board_id,
                "locked": True if locked is None else locked,
                "zIndex": 0,
            }
            if title:
                node_spec["title"] = title
            if x is not None:
                node_spec["x"] = x
            if y is not None:
                node_spec["y"] = y
            if width is not None:
                node_spec["width"] = width
            if height is not None:
                node_spec["height"] = height
            return api.manage_board_elements(workspace_slug, board_id, {"add_nodes": [node_spec]})

        if action == "set_style":
            if render_style and (error := one_of("render_style", render_style.lower(), ("clean", "sketch"))):
                return error
            payload = {}
            if render_style:
                payload["render_style"] = render_style.lower()
            if lock_diagram is not None:
                payload["lock_diagram"] = lock_diagram
            return api.set_board_style(workspace_slug, board_id, payload)

        return f"Unknown board action: {action}"
