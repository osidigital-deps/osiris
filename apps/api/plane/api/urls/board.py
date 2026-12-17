# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.api.views.board import (
    BoardApplyCodeAPIEndpoint,
    BoardArchCatalogAPIEndpoint,
    BoardDetailAPIEndpoint,
    BoardDuplicateAPIEndpoint,
    BoardElementsAPIEndpoint,
    BoardGenerateArchitectureAPIEndpoint,
    BoardIssueQuickCreateAPIEndpoint,
    BoardIssueQuickUpdateAPIEndpoint,
    BoardIssueSearchAPIEndpoint,
    BoardListCreateAPIEndpoint,
    BoardStyleAPIEndpoint,
    BoardTicketsAPIEndpoint,
)

urlpatterns = [
    path(
        "workspaces/<str:slug>/boards/",
        BoardListCreateAPIEndpoint.as_view(),
        name="api-workspace-boards",
    ),
    path(
        "workspaces/<str:slug>/boards/arch-catalog/",
        BoardArchCatalogAPIEndpoint.as_view(),
        name="api-workspace-board-arch-catalog",
    ),
    path(
        "workspaces/<str:slug>/boards/issues/search/",
        BoardIssueSearchAPIEndpoint.as_view(),
        name="api-workspace-board-issue-search",
    ),
    path(
        "workspaces/<str:slug>/boards/issues/quick-create/",
        BoardIssueQuickCreateAPIEndpoint.as_view(),
        name="api-workspace-board-issue-quick-create",
    ),
    path(
        "workspaces/<str:slug>/boards/issues/<uuid:issue_id>/",
        BoardIssueQuickUpdateAPIEndpoint.as_view(),
        name="api-workspace-board-issue-quick-update",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/",
        BoardDetailAPIEndpoint.as_view(),
        name="api-workspace-board-detail",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/duplicate/",
        BoardDuplicateAPIEndpoint.as_view(),
        name="api-workspace-board-duplicate",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/elements/",
        BoardElementsAPIEndpoint.as_view(),
        name="api-workspace-board-elements",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/tickets/",
        BoardTicketsAPIEndpoint.as_view(),
        name="api-workspace-board-tickets",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/generate-architecture/",
        BoardGenerateArchitectureAPIEndpoint.as_view(),
        name="api-workspace-board-generate-architecture",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/apply-code/",
        BoardApplyCodeAPIEndpoint.as_view(),
        name="api-workspace-board-apply-code",
    ),
    path(
        "workspaces/<str:slug>/boards/<uuid:pk>/style/",
        BoardStyleAPIEndpoint.as_view(),
        name="api-workspace-board-style",
    ),
]
