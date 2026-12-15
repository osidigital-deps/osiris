# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import WorkspaceViewerPermission
from plane.db.models import ProjectMember, Workspace
from plane.utils.oql import OqlError, _is_uuid, compile_oql

from .base import BaseAPIView


class OqlValidateEndpoint(BaseAPIView):
    """Validate an OQL query string within a workspace (and optional project)."""

    permission_classes = [WorkspaceViewerPermission]

    def get(self, request, slug):
        query = request.GET.get("oql", "")
        raw_project_id = request.GET.get("project_id") or None
        if raw_project_id and not _is_uuid(raw_project_id):
            return Response(
                {
                    "valid": False,
                    "error": "Invalid project_id",
                    "position": 0,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        project_id = raw_project_id
        workspace_id = Workspace.objects.filter(slug=slug).values_list("id", flat=True).first()
        if not workspace_id:
            return Response({"error": "Workspace not found"}, status=status.HTTP_404_NOT_FOUND)

        if (
            project_id
            and not ProjectMember.objects.filter(
                workspace_id=workspace_id,
                project_id=project_id,
                member=request.user,
                is_active=True,
            ).exists()
        ):
            return Response(
                {"error": "You don't have the required permissions."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not query.strip():
            return Response(
                {
                    "valid": True,
                    "order_by": None,
                    "order_by_fields": [],
                    "has_filter": False,
                },
                status=status.HTTP_200_OK,
            )

        try:
            compiled = compile_oql(
                query,
                workspace_id=workspace_id,
                project_id=project_id,
                user=request.user,
            )
            return Response(
                {
                    "valid": True,
                    "order_by": compiled.order_by,
                    "order_by_fields": compiled.order_by_fields,
                    "has_filter": compiled.has_filter,
                },
                status=status.HTTP_200_OK,
            )
        except OqlError as exc:
            return Response(
                {
                    "valid": False,
                    "error": exc.message,
                    "position": exc.position,
                },
                status=status.HTTP_200_OK,
            )
