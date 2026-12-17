# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Celery background task for processing Microsoft Teams bot message activities."""

from celery import shared_task

from plane.utils.exception_logger import log_exception


@shared_task
def process_teams_bot_message(
    activity: dict,
    tenant_id: str | None,
    base_url: str,
    app_id: str,
    allowed_hosts: list[str] | None = None,
) -> None:
    from plane.app.views.teams_bot import TeamsBotWebhookEndpoint
    from plane.utils.teams_bot import TeamsBotClient

    try:
        client = TeamsBotClient(app_id=app_id)
        host_set = set(allowed_hosts) if allowed_hosts else None
        TeamsBotWebhookEndpoint().handle_message(
            activity=activity,
            client=client,
            tenant_id=tenant_id,
            base_url=base_url,
            allowed_hosts=host_set,
        )
    except Exception as exc:
        log_exception(exc)
