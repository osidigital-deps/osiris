/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import { BoardCanvasRoot } from "@/components/boards/canvas/board-canvas-root";
import { PageHead } from "@/components/core/page-title";
// local
import type { Route } from "./+types/page";

function BoardDetailPage({ params }: Route.ComponentProps) {
  const { workspaceSlug, boardId } = params;
  return (
    <>
      <PageHead title="Board" />
      <div className="relative h-full w-full overflow-hidden">
        <BoardCanvasRoot workspaceSlug={workspaceSlug} boardId={boardId} />
      </div>
    </>
  );
}

export default observer(BoardDetailPage);
