/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { Code2 } from "lucide-react";
// plane imports
import type { EIssuesStoreType } from "@plane/types";
import { cn } from "@plane/ui";
// components
import { FiltersToggle } from "@/components/rich-filters/filters-toggle";
// hooks
import { useWorkItemFilters } from "@/hooks/store/work-item-filters/use-work-item-filters";

type TWorkItemFiltersToggleProps = {
  entityType: EIssuesStoreType;
  entityId: string;
};

export const WorkItemFiltersToggle = observer(function WorkItemFiltersToggle(props: TWorkItemFiltersToggleProps) {
  const { entityType, entityId } = props;
  // store hooks
  const { getFilter } = useWorkItemFilters();
  // derived values
  const filter = getFilter(entityType, entityId);
  const hasOqlUpdates = Boolean(filter?.isOqlMode && filter?.canUpdateView && filter?.hasChanges);
  const isOqlActive = Boolean(filter?.isOqlMode && (filter?.isVisible || filter?.hasActiveFilters || hasOqlUpdates));

  const handleOqlClick = () => {
    if (!filter) return;
    if (filter.isVisible && filter.isOqlMode) {
      filter.toggleVisibility(false);
      return;
    }
    if (!filter.isOqlMode) {
      const hadBasicFilters = filter.hasActiveFilters;
      filter.switchToOql("", hadBasicFilters);
    }
    filter.toggleVisibility(true);
  };

  return (
    <div className="flex items-center gap-1.5">
      <FiltersToggle filter={filter} />
      <button
        type="button"
        disabled={!filter}
        aria-pressed={isOqlActive}
        title="Toggle OQL (OSIris Query Language) bar"
        onClick={handleOqlClick}
        className={cn(
          "inline-flex h-7 cursor-pointer items-center gap-1 rounded-md border px-2 text-caption-sm-medium transition-colors",
          isOqlActive
            ? "border-accent-subtle-1 bg-accent-subtle text-accent-primary hover:bg-accent-subtle-hover"
            : "border-subtle-1 bg-layer-1 text-secondary hover:bg-layer-2 hover:text-primary",
          !filter && "cursor-not-allowed opacity-50"
        )}
      >
        <Code2 className="size-3.5" />
        <span>OQL</span>
      </button>
    </div>
  );
});
