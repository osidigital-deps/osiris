# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework.throttling import SimpleRateThrottle


class TeamsBotRateThrottle(SimpleRateThrottle):
    """IP-based rate limit for incoming Microsoft Teams bot webhook requests."""

    scope = "teams_bot"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if not ident:
            return None
        return f"throttle_teams_bot_{ident}"
