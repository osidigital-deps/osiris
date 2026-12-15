/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useRef } from "react";
import { observer } from "mobx-react";
import { v4 as uuidv4 } from "uuid";
// plane imports
import type { TSaveViewOptions, TUpdateViewOptions } from "@plane/constants";
import type { IWorkItemFilterInstance } from "@plane/shared-state";
import type { IIssueFilters, TWorkItemFilterExpression } from "@plane/types";
// store hooks
import { useWorkItemFilters } from "@/hooks/store/work-item-filters/use-work-item-filters";
// plane web imports
import type { TWorkItemFiltersEntityProps } from "@/hooks/work-item-filters/use-work-item-filters-config";
import { useWorkItemFiltersConfig } from "@/hooks/work-item-filters/use-work-item-filters-config";
// local imports
import type { TSharedWorkItemFiltersHOCProps, TSharedWorkItemFiltersProps } from "./shared";

type TAdditionalWorkItemFiltersProps = {
  saveViewOptions?: TSaveViewOptions<TWorkItemFilterExpression>;
  updateViewOptions?: TUpdateViewOptions<TWorkItemFilterExpression>;
} & TWorkItemFiltersEntityProps;

type TWorkItemFiltersHOCProps = TSharedWorkItemFiltersHOCProps & TAdditionalWorkItemFiltersProps;

export const WorkItemFiltersHOC = observer(function WorkItemFiltersHOC(props: TWorkItemFiltersHOCProps) {
  const { children, initialWorkItemFilters } = props;

  // Only initialize filter instance when initial work item filters are defined
  if (!initialWorkItemFilters)
    return <>{typeof children === "function" ? children({ filter: undefined }) : children}</>;

  return (
    <WorkItemFilterRoot {...props} initialWorkItemFilters={initialWorkItemFilters}>
      {children}
    </WorkItemFilterRoot>
  );
});

type TWorkItemFilterProps = TSharedWorkItemFiltersProps &
  TAdditionalWorkItemFiltersProps & {
    initialWorkItemFilters: IIssueFilters;
    children: React.ReactNode | ((props: { filter: IWorkItemFilterInstance }) => React.ReactNode);
  };

const WorkItemFilterRoot = observer(function WorkItemFilterRoot(props: TWorkItemFilterProps) {
  const {
    children,
    entityType,
    entityId,
    filtersToShowByLayout,
    initialWorkItemFilters,
    isTemporary,
    saveViewOptions,
    updateFilters,
    updateViewOptions,
    showOnMount,
    ...entityConfigProps
  } = props;
  // store hooks
  const { getOrCreateFilter, registerFilter, deleteFilter } = useWorkItemFilters();
  // derived values
  const workItemEntityID = useMemo(
    () => (isTemporary ? `TEMP-${entityId ?? uuidv4()}` : entityId),
    [isTemporary, entityId]
  );
  // memoize initial values to prevent re-computations when reference changes
  const initialUrlOql = useMemo(() => {
    if (isTemporary || !workItemEntityID || typeof window === "undefined") return null;
    const params = new URLSearchParams(window.location.search);
    const raw = params.get("oql");
    return raw && raw.trim().length > 0 ? raw.trim() : null;
  }, [isTemporary, workItemEntityID]);

  const initialUserFilters = useMemo(
    () => (initialUrlOql ? ({ oql: initialUrlOql } as TWorkItemFilterExpression) : initialWorkItemFilters.richFilters),
    [initialUrlOql, initialWorkItemFilters]
  );
  const workItemFiltersConfig = useWorkItemFiltersConfig({
    allowedFilters: filtersToShowByLayout ? filtersToShowByLayout : [],
    ...entityConfigProps,
  });
  // get or create filter instance
  const workItemLayoutFilter = useMemo(
    () =>
      getOrCreateFilter({
        entityType,
        entityId: workItemEntityID,
        initialExpression: initialUserFilters,
        onExpressionChange: updateFilters,
        expressionOptions: {
          saveViewOptions,
          updateViewOptions,
        },
        showOnMount: initialUrlOql ? true : showOnMount,
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [entityType, workItemEntityID]
  );

  const syncedUrlOqlKeyRef = useRef<string | null>(null);

  // When deep-linking with ?oql=..., ensure the backing issue store fetches with that OQL query on mount
  useEffect(() => {
    const syncKey = `${entityType}-${workItemEntityID}`;
    if (isTemporary || !initialUrlOql || syncedUrlOqlKeyRef.current === syncKey) return;
    syncedUrlOqlKeyRef.current = syncKey;

    if (!workItemLayoutFilter.isOqlMode || (workItemLayoutFilter.oqlQuery?.trim() ?? "") !== initialUrlOql) {
      workItemLayoutFilter.switchToOql(initialUrlOql, false);
      workItemLayoutFilter.toggleVisibility(true);
    }

    const richFilters = initialWorkItemFilters.richFilters;
    const existingOql =
      richFilters && typeof richFilters === "object" && "oql" in richFilters && typeof richFilters.oql === "string"
        ? richFilters.oql.trim()
        : null;
    if (existingOql !== initialUrlOql) {
      updateFilters({ oql: initialUrlOql } as TWorkItemFilterExpression);
    }
  }, [
    isTemporary,
    entityType,
    workItemEntityID,
    initialUrlOql,
    initialWorkItemFilters,
    workItemLayoutFilter,
    updateFilters,
  ]);

  useEffect(() => {
    workItemLayoutFilter.onExpressionChange = updateFilters;
    workItemLayoutFilter.updateExpressionOptions({
      saveViewOptions,
      updateViewOptions,
    });
  }, [workItemLayoutFilter, updateFilters, saveViewOptions, updateViewOptions]);

  useEffect(() => {
    if (isTemporary || typeof window === "undefined") return;
    const url = new URL(window.location.href);
    const currentParam = url.searchParams.get("oql") ?? "";
    const targetParam = workItemLayoutFilter.isOqlMode ? (workItemLayoutFilter.oqlQuery?.trim() ?? "") : "";
    let changed = false;
    if (targetParam) {
      if (currentParam !== targetParam) {
        url.searchParams.set("oql", targetParam);
        changed = true;
      }
    } else if (url.searchParams.has("oql")) {
      url.searchParams.delete("oql");
      changed = true;
    }
    if (changed) {
      window.history.replaceState(null, "", url.toString());
    }
  }, [isTemporary, workItemLayoutFilter.isOqlMode, workItemLayoutFilter.oqlQuery]);

  // register filter on mount/StrictMode remount and clean up only this instance on unmount
  useEffect(() => {
    registerFilter(entityType, workItemEntityID, workItemLayoutFilter);
    return () => {
      deleteFilter(entityType, workItemEntityID, workItemLayoutFilter);
    };
  }, [registerFilter, deleteFilter, entityType, workItemEntityID, workItemLayoutFilter]);

  useEffect(() => {
    workItemLayoutFilter.configManager.setAreConfigsReady(workItemFiltersConfig.areAllConfigsInitialized);
    workItemLayoutFilter.configManager.registerAll(workItemFiltersConfig.configs);
  }, [
    workItemFiltersConfig.areAllConfigsInitialized,
    workItemFiltersConfig.configs,
    workItemLayoutFilter.configManager,
  ]);

  return <>{typeof children === "function" ? children({ filter: workItemLayoutFilter }) : children}</>;
});
