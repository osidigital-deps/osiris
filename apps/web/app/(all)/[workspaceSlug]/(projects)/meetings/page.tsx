/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import { PageHead } from "@/components/core/page-title";
import { MeetingsHub } from "@/components/meetings/meetings-hub";
// local
import type { Route } from "./+types/page";

function MeetingsPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  return (
    <>
      <PageHead title="Meetings" />
      <div className="relative h-full w-full overflow-auto">
        <MeetingsHub workspaceSlug={workspaceSlug} />
      </div>
    </>
  );
}

export default observer(MeetingsPage);
