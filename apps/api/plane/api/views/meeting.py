# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Public API v1 (API key) for Whisper Flow Meetings, reusing plane.app.views.meeting via ApiKeyAccess."""

from plane.app.views.meeting import (
    MeetingCreateTicketsEndpoint,
    MeetingDetailEndpoint,
    MeetingFinalizeEndpoint,
    MeetingListCreateEndpoint,
    MeetingTranscribeChunkEndpoint,
)

from .app_reuse import ApiKeyAccess


class MeetingListCreateAPIEndpoint(ApiKeyAccess, MeetingListCreateEndpoint):
    pass


class MeetingDetailAPIEndpoint(ApiKeyAccess, MeetingDetailEndpoint):
    pass


class MeetingTranscribeChunkAPIEndpoint(ApiKeyAccess, MeetingTranscribeChunkEndpoint):
    pass


class MeetingFinalizeAPIEndpoint(ApiKeyAccess, MeetingFinalizeEndpoint):
    pass


class MeetingCreateTicketsAPIEndpoint(ApiKeyAccess, MeetingCreateTicketsEndpoint):
    pass
