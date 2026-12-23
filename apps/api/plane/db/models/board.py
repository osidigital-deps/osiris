# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Infinite canvas whiteboards (fork feature): Miro-style planning boards with sticky notes,
shapes, connectors, frames, freehand drawing, and live Plane work item cards."""

# Django imports
from django.db import models

# Module imports
from .workspace import WorkspaceBaseModel


class Board(WorkspaceBaseModel):
    """A collaborative infinite-canvas whiteboard belonging to a workspace (and optionally a project)."""

    name = models.CharField(max_length=255, default="Untitled board")
    description = models.TextField(blank=True, default="")
    icon_color = models.CharField(max_length=32, default="#3f76ff")
    template_key = models.CharField(max_length=64, blank=True, default="")
    starred_by = models.JSONField(default=list, blank=True)
    data = models.JSONField(default=dict, blank=True)
    thumbnail_summary = models.JSONField(default=dict, blank=True)
    is_public = models.BooleanField(default=True, db_index=True)

    class Meta:
        verbose_name = "Board"
        verbose_name_plural = "Boards"
        db_table = "workspace_boards"
        ordering = ("-updated_at",)
        indexes = [
            models.Index(fields=["workspace", "-updated_at"], name="workspace_board_ws_updated"),
            models.Index(fields=["workspace", "project"], name="workspace_board_ws_project"),
            models.Index(fields=["workspace", "is_public", "-updated_at"], name="workspace_board_ws_vis"),
        ]

    def __str__(self):
        return f"{self.name} <{self.workspace_id}>"
