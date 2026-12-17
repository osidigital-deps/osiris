# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.api.views.meeting import (
    MeetingCreateTicketsAPIEndpoint,
    MeetingDetailAPIEndpoint,
    MeetingFinalizeAPIEndpoint,
    MeetingListCreateAPIEndpoint,
    MeetingTranscribeChunkAPIEndpoint,
)

urlpatterns = [
    path(
        "workspaces/<str:slug>/meetings/",
        MeetingListCreateAPIEndpoint.as_view(),
        name="api-workspace-meetings",
    ),
    path(
        "workspaces/<str:slug>/meetings/<uuid:pk>/",
        MeetingDetailAPIEndpoint.as_view(),
        name="api-workspace-meeting-detail",
    ),
    path(
        "workspaces/<str:slug>/meetings/<uuid:pk>/transcribe-chunk/",
        MeetingTranscribeChunkAPIEndpoint.as_view(),
        name="api-workspace-meeting-transcribe-chunk",
    ),
    path(
        "workspaces/<str:slug>/meetings/<uuid:pk>/finalize/",
        MeetingFinalizeAPIEndpoint.as_view(),
        name="api-workspace-meeting-finalize",
    ),
    path(
        "workspaces/<str:slug>/meetings/<uuid:pk>/create-tickets/",
        MeetingCreateTicketsAPIEndpoint.as_view(),
        name="api-workspace-meeting-create-tickets",
    ),
]
