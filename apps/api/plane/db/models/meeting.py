# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Whisper Flow meetings (fork feature): record meetings directly inside Plane, transcribe via
Whisper or live speech capture, generate AI summaries and structured action items, and convert
action items into full Plane work items (optionally placed onto a Board)."""

# Django imports
from django.db import models

# Module imports
from .workspace import WorkspaceBaseModel


class Meeting(WorkspaceBaseModel):
    """A recorded meeting with transcript, AI summary, and Plane work item action items."""

    STATUS_RECORDING = "recording"
    STATUS_PROCESSING = "processing"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = (
        (STATUS_RECORDING, "Recording"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_FAILED, "Failed"),
    )

    title = models.CharField(max_length=255, default="Untitled meeting")
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_RECORDING)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.IntegerField(default=0)

    board = models.ForeignKey(
        "db.Board",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meetings",
    )

    transcript = models.TextField(blank=True, default="")
    transcript_segments = models.JSONField(default=list, blank=True)
    transcription_provider = models.CharField(max_length=64, blank=True, default="")

    summary = models.TextField(blank=True, default="")
    key_decisions = models.JSONField(default=list, blank=True)
    topics = models.JSONField(default=list, blank=True)
    action_items = models.JSONField(default=list, blank=True)
    attendees = models.JSONField(default=list, blank=True)
    auto_create_tickets = models.BooleanField(default=False)
    is_public = models.BooleanField(default=False, db_index=True)
    summary_model = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        verbose_name = "Meeting"
        verbose_name_plural = "Meetings"
        db_table = "workspace_meetings"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["workspace", "-created_at"], name="workspace_meeting_ws_created"),
            models.Index(fields=["workspace", "project"], name="workspace_meeting_ws_project"),
            models.Index(fields=["workspace", "is_public", "-created_at"], name="workspace_meeting_ws_vis"),
        ]

    def __str__(self):
        return f"{self.title} <{self.workspace_id}>"
