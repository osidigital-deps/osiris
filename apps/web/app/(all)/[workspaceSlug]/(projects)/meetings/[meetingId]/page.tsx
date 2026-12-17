/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import { PageHead } from "@/components/core/page-title";
import { MeetingDetailView } from "@/components/meetings/meeting-detail";
// local
import type { Route } from "./+types/page";

function MeetingDetailPage({ params }: Route.ComponentProps) {
  const { workspaceSlug, meetingId } = params;
  return (
    <>
      <PageHead title="Meeting" />
      <div className="relative h-full w-full overflow-auto">
        <MeetingDetailView workspaceSlug={workspaceSlug} meetingId={meetingId} />
      </div>
    </>
  );
}

export default observer(MeetingDetailPage);
