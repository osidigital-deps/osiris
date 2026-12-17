/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import { BoardsDashboard } from "@/components/boards/boards-dashboard";
import { PageHead } from "@/components/core/page-title";
// local
import type { Route } from "./+types/page";

function BoardsPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  return (
    <>
      <PageHead title="Boards" />
      <div className="relative h-full w-full overflow-auto">
        <BoardsDashboard workspaceSlug={workspaceSlug} />
      </div>
    </>
  );
}

export default observer(BoardsPage);
