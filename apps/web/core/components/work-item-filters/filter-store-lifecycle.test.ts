/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { WorkItemFilterStore } from "@plane/shared-state";
import { EIssuesStoreType, LOGICAL_OPERATOR } from "@plane/types";

describe("WorkItemFilterStore lifecycle", () => {
  it("keeps the active filter registered across React StrictMode cleanup and remount", () => {
    const store = new WorkItemFilterStore();
    const entityType = EIssuesStoreType.PROJECT;
    const entityId = "project-1";

    // Initial render creates the filter inside useMemo
    const instance = store.getOrCreateFilter({
      entityType,
      entityId,
      initialExpression: {},
    });

    // StrictMode mount -> effect setup -> effect cleanup -> effect remount (without re-running useMemo)
    store.registerFilter(entityType, entityId, instance);
    expect(store.getFilter(entityType, entityId)).toBe(instance);

    store.deleteFilter(entityType, entityId, instance);
    expect(store.getFilter(entityType, entityId)).toBeUndefined();

    store.registerFilter(entityType, entityId, instance);
    expect(store.getFilter(entityType, entityId)).toBe(instance);
  });

  it("ignores stale cleanup calls when a newer filter instance is already registered", () => {
    const store = new WorkItemFilterStore();
    const entityType = EIssuesStoreType.PROFILE;
    const entityId = "user-1";

    const firstInstance = store.getOrCreateFilter({
      entityType,
      entityId,
      initialExpression: {},
    });
    store.registerFilter(entityType, entityId, firstInstance);

    // Replace active entry with a newer instance (e.g., overlapping sibling unmount/remount)
    store.deleteFilter(entityType, entityId, firstInstance);
    const secondInstance = store.getOrCreateFilter({
      entityType,
      entityId,
      initialExpression: { priority__exact: "high" },
    });
    store.registerFilter(entityType, entityId, secondInstance);

    // Stale cleanup from firstInstance must not remove secondInstance
    store.deleteFilter(entityType, entityId, firstInstance);
    expect(store.getFilter(entityType, entityId)).toBe(secondInstance);
  });

  it("clears empty predefined conditions when entering OQL mode and exits OQL on sidebar update", () => {
    const store = new WorkItemFilterStore();
    const entityType = EIssuesStoreType.PROJECT;
    const entityId = "project-oql-1";

    const instance = store.getOrCreateFilter({
      entityType,
      entityId,
      initialExpression: {},
    });
    store.registerFilter(entityType, entityId, instance);

    // Add an empty predefined condition pill without selecting a value yet
    instance.addCondition(
      LOGICAL_OPERATOR.AND,
      {
        property: "priority",
        operator: "exact",
        value: undefined,
      },
      false
    );
    expect(instance.allConditionsForDisplay).toHaveLength(1);

    // Entering OQL clears the unsubmitted predefined pill
    instance.switchToOql("", false);
    expect(instance.isOqlMode).toBe(true);
    expect(instance.expression).toBeNull();
    expect(instance.allConditionsForDisplay).toHaveLength(0);

    // Sidebar filter update for that property now cleanly exits OQL mode instead of matching a hidden node
    store.updateFilterValueFromSidebar(entityType, entityId, {
      property: "priority",
      operator: "exact",
      value: "high",
    });
    expect(instance.isOqlMode).toBe(false);
    expect(instance.hasActiveFilters).toBe(true);
  });

  it("commits uncommitted valid OQL drafts on saveView and updateView while blocking invalid drafts", async () => {
    const savedExpressions: unknown[] = [];
    const updatedExpressions: unknown[] = [];
    const store = new WorkItemFilterStore();

    const instance = store.getOrCreateFilter({
      entityType: EIssuesStoreType.PROJECT,
      entityId: "project-draft-1",
      initialExpression: {},
      expressionOptions: {
        saveViewOptions: {
          label: "Save view",
          isDisabled: false,
          onViewSave: async (expr) => {
            savedExpressions.push(expr);
          },
        },
        updateViewOptions: {
          label: "Update view",
          isDisabled: false,
          hasAdditionalChanges: false,
          onViewUpdate: async (expr) => {
            updatedExpressions.push(expr);
          },
        },
      },
    });

    instance.switchToOql("", false);
    // Uncommitted valid draft enables Save View
    instance.setOqlDraft("priority = high", true);
    expect(instance.canSaveView).toBe(true);

    // Invalid draft disables Save View
    instance.setOqlDraft("priority =", false);
    expect(instance.canSaveView).toBe(false);

    // Valid draft is automatically committed on saveView
    instance.setOqlDraft("priority = urgent", true);
    await instance.saveView();
    expect(instance.oqlQuery).toBe("priority = urgent");
    expect(savedExpressions).toEqual([{ oql: "priority = urgent" }]);

    // Editing draft without pressing Search enables Update View and commits on updateView
    instance.setOqlDraft("priority IN (urgent, high)", true);
    expect(instance.hasChanges).toBe(true);
    expect(instance.canUpdateView).toBe(true);
    await instance.updateView();
    expect(instance.oqlQuery).toBe("priority IN (urgent, high)");
    expect(updatedExpressions).toEqual([{ oql: "priority IN (urgent, high)" }]);
  });

  it("clears an unsubmitted OQL draft and bumps oqlResetVersion on clearFilters", async () => {
    const store = new WorkItemFilterStore();
    const instance = store.getOrCreateFilter({
      entityType: EIssuesStoreType.PROJECT,
      entityId: "project-clear-draft-1",
      initialExpression: {},
    });

    instance.switchToOql("", false);
    instance.setOqlDraft("priority = high", true);
    expect(instance.canClearFilters).toBe(true);

    const beforeResetVersion = instance.oqlResetVersion;
    await instance.clearFilters();
    expect(instance.oqlQuery).toBe("");
    expect(instance.oqlDraft).toBe("");
    expect(instance.oqlResetVersion).toBe(beforeResetVersion + 1);
  });
});
