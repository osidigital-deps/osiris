# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Team leave (fork feature). See plane/db/models/leave.py.

GET  leaves/                                              everyone's leave
POST leaves/ {member_id, start_date, end_date, note?}     PATCH|DELETE leaves/<id>/

People change their own leave; workspace admins anyone's. A note is shown only to those two."""

# Python imports
import uuid
from datetime import date

# Django imports
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

# Module imports
from . import BaseAPIView
from plane.app.permissions import ROLE, allow_permission
from plane.db.models import MemberLeave, Workspace, WorkspaceMember

MAX_DAYS = 366
NOTE_LENGTH = 500


class _Invalid(Exception):
    pass


def _is_admin(user, slug):
    return WorkspaceMember.objects.filter(
        workspace__slug=slug, member=user, is_active=True, role=ROLE.ADMIN.value
    ).exists()


def _date(value, field):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise _Invalid(f"{field} must be a date (YYYY-MM-DD)")


def _clean(data):
    """The first day, last day and note out of a request, or _Invalid."""
    start = _date(data.get("start_date"), "start_date")
    end = _date(data.get("end_date"), "end_date")
    if end < start:
        raise _Invalid("The last day is before the first day")
    if (end - start).days >= MAX_DAYS:
        raise _Invalid("Leave can be at most a year long")
    note = str(data.get("note") or "").strip()
    if len(note) > NOTE_LENGTH:
        raise _Invalid(f"The note can be at most {NOTE_LENGTH} characters")
    return start, end, note


def _lock_member(slug, member_id):
    """The person's membership, locked so two saves at once can't both pass the overlap check."""
    try:
        uuid.UUID(str(member_id))
    except ValueError:
        raise _Invalid("member_id is not a member of this workspace")
    membership = (
        WorkspaceMember.objects.select_for_update()
        .filter(workspace__slug=slug, member_id=member_id, is_active=True, role__gte=ROLE.MEMBER.value)
        .first()
    )
    if not membership:
        raise _Invalid("member_id is not a member of this workspace")
    return membership


def _overlaps(slug, member_id, start, end, leave_id=None):
    others = MemberLeave.objects.filter(
        workspace__slug=slug, member_id=member_id, start_date__lte=end, end_date__gte=start
    )
    if leave_id:
        others = others.exclude(pk=leave_id)
    if others.exists():
        raise _Invalid("This person already has leave on some of those days")


def _json(leave, user, admin):
    return {
        "id": str(leave.id),
        "member_id": str(leave.member_id),
        "start_date": leave.start_date.isoformat(),
        "end_date": leave.end_date.isoformat(),
        "note": leave.note if admin or leave.member_id == user.id else None,
    }


def _refused(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"error": message}, status=code)


NOT_YOURS = "Only the person or a workspace admin can change this leave"


class LeaveEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        admin = _is_admin(request.user, slug)
        leaves = MemberLeave.objects.filter(workspace__slug=slug).order_by("start_date", "member_id")
        return Response([_json(leave, request.user, admin) for leave in leaves], status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug):
        admin = _is_admin(request.user, slug)
        member_id = str(request.data.get("member_id") or "")
        if not admin and member_id != str(request.user.id):
            return _refused(NOT_YOURS, status.HTTP_403_FORBIDDEN)
        try:
            start, end, note = _clean(request.data)
            with transaction.atomic():
                _lock_member(slug, member_id)
                _overlaps(slug, member_id, start, end)
                leave = MemberLeave.objects.create(
                    workspace=Workspace.objects.get(slug=slug),
                    member_id=member_id,
                    start_date=start,
                    end_date=end,
                    note=note,
                )
        except _Invalid as error:
            return _refused(str(error))
        return Response(_json(leave, request.user, admin), status=status.HTTP_201_CREATED)


class LeaveDetailEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def patch(self, request, slug, pk):
        admin = _is_admin(request.user, slug)
        leave = MemberLeave.objects.get(workspace__slug=slug, pk=pk)
        if not admin and leave.member_id != request.user.id:
            return _refused(NOT_YOURS, status.HTTP_403_FORBIDDEN)
        try:
            start, end, note = _clean(
                {
                    "start_date": leave.start_date,
                    "end_date": leave.end_date,
                    "note": leave.note,
                    **{key: request.data[key] for key in ("start_date", "end_date", "note") if key in request.data},
                }
            )
            with transaction.atomic():
                _lock_member(slug, leave.member_id)
                _overlaps(slug, leave.member_id, start, end, leave.id)
                leave.start_date, leave.end_date, leave.note = start, end, note
                leave.save()
        except _Invalid as error:
            return _refused(str(error))
        return Response(_json(leave, request.user, admin), status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def delete(self, request, slug, pk):
        leave = MemberLeave.objects.get(workspace__slug=slug, pk=pk)
        if not _is_admin(request.user, slug) and leave.member_id != request.user.id:
            return _refused(NOT_YOURS, status.HTTP_403_FORBIDDEN)
        leave.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
