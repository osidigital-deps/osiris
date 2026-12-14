# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Team leave and holidays (fork feature): the days a person, or everyone, is away, shown on the Workload page.
Full days only, no approval."""

# Django imports
from django.conf import settings
from django.db import models

# Module imports
from .workspace import WorkspaceBaseModel


class MemberLeave(WorkspaceBaseModel):
    """One person away from `start_date` to `end_date`, both included."""

    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leaves")
    start_date = models.DateField()
    end_date = models.DateField()
    note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        verbose_name = "Member Leave"
        verbose_name_plural = "Member Leaves"
        db_table = "member_leaves"
        ordering = ("start_date",)
        indexes = [models.Index(fields=["workspace", "member", "start_date"], name="member_leave_member_start")]

    def __str__(self):
        return f"{self.member_id} {self.start_date} {self.end_date}"


class Holiday(WorkspaceBaseModel):
    """A day or run of days off for the whole team, both ends included."""

    name = models.CharField(max_length=100)
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        verbose_name = "Holiday"
        verbose_name_plural = "Holidays"
        db_table = "workspace_holidays"
        ordering = ("start_date",)

    def __str__(self):
        return f"{self.name} {self.start_date}"
