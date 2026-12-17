# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Public API v1 (API key) for infinite-canvas Boards (Miro-style whiteboards with linked Plane tickets).

Reuses the web-app views (plane.app.views.board) via ApiKeyAccess so both the UI and the Plane MCP server
enforce identical permissions, validation, and live Plane work item hydration.
"""

from plane.app.views.board import (
    BoardApplyCodeEndpoint,
    BoardArchCatalogEndpoint,
    BoardDetailEndpoint,
    BoardDuplicateEndpoint,
    BoardElementsEndpoint,
    BoardGenerateArchitectureEndpoint,
    BoardIssueQuickCreateEndpoint,
    BoardIssueQuickUpdateEndpoint,
    BoardIssueSearchEndpoint,
    BoardListCreateEndpoint,
    BoardStyleEndpoint,
    BoardTicketsEndpoint,
)

from .app_reuse import ApiKeyAccess


class BoardListCreateAPIEndpoint(ApiKeyAccess, BoardListCreateEndpoint):
    pass


class BoardDetailAPIEndpoint(ApiKeyAccess, BoardDetailEndpoint):
    pass


class BoardDuplicateAPIEndpoint(ApiKeyAccess, BoardDuplicateEndpoint):
    pass


class BoardElementsAPIEndpoint(ApiKeyAccess, BoardElementsEndpoint):
    pass


class BoardTicketsAPIEndpoint(ApiKeyAccess, BoardTicketsEndpoint):
    pass


class BoardIssueSearchAPIEndpoint(ApiKeyAccess, BoardIssueSearchEndpoint):
    pass


class BoardIssueQuickCreateAPIEndpoint(ApiKeyAccess, BoardIssueQuickCreateEndpoint):
    pass


class BoardIssueQuickUpdateAPIEndpoint(ApiKeyAccess, BoardIssueQuickUpdateEndpoint):
    pass


class BoardGenerateArchitectureAPIEndpoint(ApiKeyAccess, BoardGenerateArchitectureEndpoint):
    pass


class BoardArchCatalogAPIEndpoint(ApiKeyAccess, BoardArchCatalogEndpoint):
    pass


class BoardApplyCodeAPIEndpoint(ApiKeyAccess, BoardApplyCodeEndpoint):
    pass


class BoardStyleAPIEndpoint(ApiKeyAccess, BoardStyleEndpoint):
    pass
