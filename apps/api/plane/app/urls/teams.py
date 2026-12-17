# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import re_path

from plane.app.views.teams_bot import TeamsBotWebhookEndpoint

urlpatterns = [
    re_path(
        r"^integrations/teams/bot/?$",
        TeamsBotWebhookEndpoint.as_view(),
        name="teams-bot-webhook",
    ),
]
