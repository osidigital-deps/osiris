/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cloneDeep, isEqual } from "lodash-es";
import { action, computed, makeObservable, observable, toJS } from "mobx";
import { computedFn } from "mobx-utils";
import { v4 as uuidv4 } from "uuid";
// plane imports
import type {
  TClearFilterOptions,
  TExpressionOptions,
  TFilterOptions,
  TSaveViewOptions,
  TUpdateViewOptions,
} from "@plane/constants";
import { DEFAULT_FILTER_VISIBILITY_OPTIONS } from "@plane/constants";
import type {
  IFilterAdapter,
  SingleOrArray,
  TAllAvailableOperatorsForDisplay,
  TExternalFilter,
  TFilterConditionNode,
  TFilterConditionNodeForDisplay,
  TFilterConditionPayload,
  TFilterExpression,
  TFilterProperty,
  TFilterValue,
  TLogicalOperator,
  TSupportedOperators,
} from "@plane/types";
import { FILTER_NODE_TYPE } from "@plane/types";
// local imports
import {
  deepCompareFilterExpressions,
  extractConditions,
  extractConditionsWithDisplayOperators,
  findConditionsByPropertyAndOperator,
  findNodeById,
  hasValidValue,
  removeNodeFromExpression,
  sanitizeAndStabilizeExpression,
  shouldNotifyChangeForExpression,
  updateNodeInExpression,
} from "@plane/utils";
import type { IFilterConfigManager } from "./config-manager";
import { FilterConfigManager } from "./config-manager";
import type { IFilterInstanceHelper } from "./filter-helpers";
import { FilterInstanceHelper } from "./filter-helpers";

/**
 * Interface for a filter instance.
 * Provides methods to manage the filter expression and notify changes.
 * - id: The id of the filter instance
 * - expression: The filter expression
 * - adapter: The filter adapter
 * - configManager: The filter config manager
 * - onExpressionChange: The callback to notify when the expression changes
 * - hasActiveFilters: Whether the filter instance has any active filters
 * - allConditions: All conditions in the filter expression
 * - allConditionsForDisplay: All conditions in the filter expression
 * - addCondition: Adds a condition to the filter expression
 * - updateConditionOperator: Updates the operator of a condition in the filter expression
 * - updateConditionValue: Updates the value of a condition in the filter expression
 * - removeCondition: Removes a condition from the filter expression
 * - clearFilters: Clears the filter expression
 * @template P - The filter property type extending TFilterProperty
 * @template E - The external filter type extending TExternalFilter
 */
export interface IFilterInstance<P extends TFilterProperty, E extends TExternalFilter> {
  // observables
  id: string;
  initialFilterExpression: TFilterExpression<P> | null;
  expression: TFilterExpression<P> | null;
  isOqlMode: boolean;
  oqlQuery: string | null;
  oqlDraft: string | null;
  isOqlDraftValid: boolean;
  oqlResetVersion: number;
  initialIsOqlMode: boolean;
  initialOqlQuery: string | null;
  adapter: IFilterAdapter<P, E>;
  configManager: IFilterConfigManager<P>;
  onExpressionChange?: (expression: E) => void;
  // computed
  hasActiveFilters: boolean;
  hasChanges: boolean;
  isVisible: boolean;
  allConditions: TFilterConditionNode<P, TFilterValue>[];
  allConditionsForDisplay: TFilterConditionNodeForDisplay<P, TFilterValue>[];
  // computed option helpers
  clearFilterOptions: TClearFilterOptions | undefined;
  saveViewOptions: TSaveViewOptions<E> | undefined;
  updateViewOptions: TUpdateViewOptions<E> | undefined;
  // computed permissions
  canClearFilters: boolean;
  canSaveView: boolean;
  canUpdateView: boolean;
  // visibility
  toggleVisibility: (isVisible?: boolean) => void;
  // OQL actions
  applyOql: (oql: string) => void;
  setOqlDraft: (draft: string, isValid: boolean) => void;
  switchToOql: (draftOql?: string | null, shouldNotify?: boolean) => void;
  switchToBasic: (basicExpression?: E, shouldNotify?: boolean) => void;
  // filter expression actions
  resetExpression: (externalExpression: E, shouldResetInitialExpression?: boolean) => void;
  // filter condition
  findConditionsByPropertyAndOperator: (
    property: P,
    operator: TAllAvailableOperatorsForDisplay
  ) => TFilterConditionNodeForDisplay<P, TFilterValue>[];
  findFirstConditionByPropertyAndOperator: (
    property: P,
    operator: TAllAvailableOperatorsForDisplay
  ) => TFilterConditionNodeForDisplay<P, TFilterValue> | undefined;
  addCondition: <V extends TFilterValue>(
    groupOperator: TLogicalOperator,
    condition: TFilterConditionPayload<P, V>,
    isNegation: boolean
  ) => void;
  updateConditionProperty: (
    conditionId: string,
    property: P,
    operator: TSupportedOperators,
    isNegation: boolean
  ) => void;
  updateConditionOperator: (conditionId: string, operator: TSupportedOperators, isNegation: boolean) => void;
  updateConditionValue: <V extends TFilterValue>(
    conditionId: string,
    value: SingleOrArray<V>,
    forceUpdate?: boolean
  ) => void;
  removeCondition: (conditionId: string) => void;
  // config actions
  clearFilters: () => Promise<void>;
  saveView: () => Promise<void>;
  updateView: () => Promise<void>;
  // expression options actions
  updateExpressionOptions: (newOptions: Partial<TExpressionOptions<E>>) => void;
}

type TFilterParams<P extends TFilterProperty, E extends TExternalFilter> = {
  adapter: IFilterAdapter<P, E>;
  options?: Partial<TFilterOptions<E>>;
  initialExpression?: E;
  initialOqlQuery?: string | null;
  onExpressionChange?: (expression: E) => void;
};

function extractOqlFromExternal(externalExpression: unknown): string | null {
  if (externalExpression && typeof externalExpression === "object" && "oql" in externalExpression) {
    const rawOql = (externalExpression as { oql?: unknown }).oql;
    if (typeof rawOql === "string") return rawOql;
  }
  return null;
}

export class FilterInstance<P extends TFilterProperty, E extends TExternalFilter> implements IFilterInstance<P, E> {
  // observables
  id: string;
  initialFilterExpression: TFilterExpression<P> | null;
  expression: TFilterExpression<P> | null;
  isOqlMode: boolean;
  oqlQuery: string | null;
  oqlDraft: string | null;
  isOqlDraftValid: boolean;
  oqlResetVersion: number;
  initialIsOqlMode: boolean;
  initialOqlQuery: string | null;
  expressionOptions: TExpressionOptions<E>;
  adapter: IFilterAdapter<P, E>;
  configManager: IFilterConfigManager<P>;
  onExpressionChange?: (expression: E) => void;

  // helper instance
  private helper: IFilterInstanceHelper<P, E>;

  constructor(params: TFilterParams<P, E>) {
    this.id = uuidv4();
    this.adapter = params.adapter;
    this.helper = new FilterInstanceHelper<P, E>(this, {
      adapter: this.adapter,
    });
    this.configManager = new FilterConfigManager<P, E>(this, {
      options: params.options?.config,
    });
    // initialize expression
    const externalOql = params.initialOqlQuery ?? extractOqlFromExternal(params.initialExpression);
    const initialExpression = this.helper.initializeExpression(
      externalOql !== null ? undefined : params.initialExpression
    );
    this.initialFilterExpression = cloneDeep(initialExpression);
    this.expression = cloneDeep(initialExpression);
    this.initialOqlQuery = externalOql;
    this.oqlQuery = externalOql;
    this.oqlDraft = externalOql;
    this.isOqlDraftValid = true;
    this.oqlResetVersion = 0;
    this.initialIsOqlMode = externalOql !== null;
    this.isOqlMode = externalOql !== null;
    this.expressionOptions = this.helper.initializeExpressionOptions(params.options?.expression);
    this.onExpressionChange = params.onExpressionChange;
    this.helper.setInitialVisibility(params.options?.visibility ?? DEFAULT_FILTER_VISIBILITY_OPTIONS);

    makeObservable(this, {
      // observables
      id: observable,
      initialFilterExpression: observable,
      expression: observable,
      isOqlMode: observable,
      oqlQuery: observable,
      oqlDraft: observable,
      isOqlDraftValid: observable,
      oqlResetVersion: observable,
      initialIsOqlMode: observable,
      initialOqlQuery: observable,
      expressionOptions: observable.struct,
      adapter: observable,
      configManager: observable,
      // computed
      hasActiveFilters: computed,
      hasChanges: computed,
      isVisible: computed,
      allConditions: computed,
      allConditionsForDisplay: computed,
      // computed option helpers
      clearFilterOptions: computed,
      saveViewOptions: computed,
      updateViewOptions: computed,
      // computed permissions
      canClearFilters: computed,
      canSaveView: computed,
      canUpdateView: computed,
      // actions
      applyOql: action,
      setOqlDraft: action,
      switchToOql: action,
      switchToBasic: action,
      resetExpression: action,
      findConditionsByPropertyAndOperator: action,
      findFirstConditionByPropertyAndOperator: action,
      addCondition: action,
      updateConditionOperator: action,
      updateConditionValue: action,
      removeCondition: action,
      clearFilters: action,
      saveView: action,
      updateView: action,
      updateExpressionOptions: action,
    });
  }

  // ------------ computed ------------

  /**
   * Checks if the filter instance has any active filters.
   * @returns True if the filter instance has any active filters, false otherwise.
   */
  get hasActiveFilters(): IFilterInstance<P, E>["hasActiveFilters"] {
    if (this.isOqlMode) {
      return Boolean(this.oqlQuery && this.oqlQuery.trim().length > 0);
    }
    // if the expression is null, return false
    if (!this.expression) return false;
    // if there are no conditions, return false
    if (this.allConditionsForDisplay.length === 0) return false;
    // if there are conditions, return true if any of them have a valid value
    return this.allConditionsForDisplay.some((condition) => hasValidValue(condition.value));
  }

  /**
   * Checks if the filter instance has any changes with respect to the initial expression.
   * @returns True if the filter instance has any changes, false otherwise.
   */
  get hasChanges(): IFilterInstance<P, E>["hasChanges"] {
    if (this.isOqlMode || this.initialIsOqlMode) {
      if (this.isOqlMode && !this.isOqlDraftValid) {
        return false;
      }
      const currentOql = this.isOqlMode ? this._effectiveOqlString() : "";
      return this.isOqlMode !== this.initialIsOqlMode || currentOql !== (this.initialOqlQuery?.trim() ?? "");
    }
    return !deepCompareFilterExpressions(this.initialFilterExpression, this.expression);
  }

  /**
   * Returns the visibility of the filter instance.
   * @returns The visibility of the filter instance.
   */
  get isVisible(): IFilterInstance<P, E>["isVisible"] {
    return this.helper.isVisible;
  }

  /**
   * Returns all conditions from the filter expression.
   * @returns An array of filter conditions.
   */
  get allConditions(): IFilterInstance<P, E>["allConditions"] {
    if (!this.expression) return [];
    return extractConditions(this.expression);
  }

  /**
   * Returns all conditions in the filter expression for display purposes.
   * @returns An array of filter conditions for display purposes.
   */
  get allConditionsForDisplay(): IFilterInstance<P, E>["allConditionsForDisplay"] {
    if (!this.expression) return [];
    return extractConditionsWithDisplayOperators(this.expression);
  }

  // ------------ computed option helpers ------------

  /**
   * Returns the clear filter options.
   * @returns The clear filter options.
   */
  get clearFilterOptions(): IFilterInstance<P, E>["clearFilterOptions"] {
    return this.expressionOptions.clearFilterOptions;
  }

  /**
   * Returns the save view options.
   * @returns The save view options.
   */
  get saveViewOptions(): IFilterInstance<P, E>["saveViewOptions"] {
    return this.expressionOptions.saveViewOptions;
  }

  /**
   * Returns the update view options.
   * @returns The update view options.
   */
  get updateViewOptions(): IFilterInstance<P, E>["updateViewOptions"] {
    return this.expressionOptions.updateViewOptions;
  }

  // ------------ computed permissions ------------

  /**
   * Checks if the filter expression can be cleared.
   * @returns True if the filter expression can be cleared, false otherwise.
   */
  get canClearFilters(): IFilterInstance<P, E>["canClearFilters"] {
    if (this.isOqlMode) {
      const hasOql = Boolean(
        (this.oqlQuery && this.oqlQuery.trim().length > 0) || (this.oqlDraft && this.oqlDraft.trim().length > 0)
      );
      if (!hasOql) return false;
      return this.clearFilterOptions ? !this.clearFilterOptions.isDisabled : true;
    }
    if (!this.expression) return false;
    if (this.allConditionsForDisplay.length === 0) return false;
    return this.clearFilterOptions ? !this.clearFilterOptions.isDisabled : true;
  }

  /**
   * Checks if the filter expression can be saved as a view.
   * @returns True if the filter instance can be saved, false otherwise.
   */
  get canSaveView(): IFilterInstance<P, E>["canSaveView"] {
    if (this.isOqlMode) {
      return (
        this.isOqlDraftValid &&
        this._effectiveOqlString().length > 0 &&
        !!this.saveViewOptions &&
        !this.saveViewOptions.isDisabled
      );
    }
    return this.hasActiveFilters && !!this.saveViewOptions && !this.saveViewOptions.isDisabled;
  }

  /**
   * Checks if the filter expression can be updated as a view.
   * @returns True if the filter expression can be updated, false otherwise.
   */
  get canUpdateView(): IFilterInstance<P, E>["canUpdateView"] {
    return (
      !!this.updateViewOptions &&
      (this.hasChanges || !!this.updateViewOptions.hasAdditionalChanges) &&
      !this.updateViewOptions.isDisabled
    );
  }

  // ------------ actions ------------

  /**
   * Toggles the visibility of the filter instance.
   * @param isVisible - The visibility to set.
   */
  toggleVisibility: IFilterInstance<P, E>["toggleVisibility"] = action((isVisible) => {
    this.helper.toggleVisibility(isVisible);
  });

  /**
   * Applies an OQL query string and triggers filter change notification.
   */
  applyOql: IFilterInstance<P, E>["applyOql"] = action((oql) => {
    this.isOqlMode = true;
    this.oqlQuery = oql;
    this.oqlDraft = oql;
    this.isOqlDraftValid = true;
    this.expression = null;
    this._notifyExpressionChange();
  });

  /**
   * Tracks the live OQL input draft and its syntax validity so Save/Update View
   * reflects uncommitted valid edits and blocks invalid ones.
   */
  setOqlDraft: IFilterInstance<P, E>["setOqlDraft"] = action((draft, isValid) => {
    this.oqlDraft = draft;
    this.isOqlDraftValid = isValid;
  });

  /**
   * Switches the filter bar into OQL mode, optionally seeding a draft OQL query.
   */
  switchToOql: IFilterInstance<P, E>["switchToOql"] = action((draftOql, shouldNotify = false) => {
    this.isOqlMode = true;
    this.expression = null;
    if (draftOql !== undefined) {
      this.oqlQuery = draftOql;
    } else if (this.oqlQuery === null) {
      this.oqlQuery = "";
    }
    this.oqlDraft = this.oqlQuery;
    this.isOqlDraftValid = true;
    this.oqlResetVersion += 1;
    if (shouldNotify) {
      this._notifyExpressionChange();
    }
  });

  /**
   * Switches the filter bar back to basic visual filters, optionally loading converted filters.
   */
  switchToBasic: IFilterInstance<P, E>["switchToBasic"] = action((basicExpression, shouldNotify = true) => {
    this.isOqlMode = false;
    this.oqlQuery = null;
    this.oqlDraft = null;
    this.isOqlDraftValid = true;
    if (basicExpression !== undefined) {
      this.expression = this.helper.initializeExpression(basicExpression);
    }
    if (shouldNotify) {
      this._notifyExpressionChange();
    }
  });

  /**
   * Resets the filter expression to the initial expression.
   * @param externalExpression - The external expression to reset to.
   */
  resetExpression: IFilterInstance<P, E>["resetExpression"] = action(
    (externalExpression, shouldResetInitialExpression = true) => {
      const externalOql = extractOqlFromExternal(externalExpression);
      if (externalOql !== null) {
        this.isOqlMode = true;
        this.oqlQuery = externalOql;
        this.expression = null;
      } else {
        this.isOqlMode = false;
        this.oqlQuery = null;
        this.expression = this.helper.initializeExpression(externalExpression);
      }
      this.oqlDraft = this.oqlQuery;
      this.isOqlDraftValid = true;
      this.oqlResetVersion += 1;
      if (shouldResetInitialExpression) {
        this._resetInitialFilterExpression();
      }
      this._notifyExpressionChange();
    }
  );

  /**
   * Finds all conditions by property and operator.
   * @param property - The property to find the conditions by.
   * @param operator - The operator to find the conditions by.
   * @returns All the conditions that match the property and operator.
   */
  findConditionsByPropertyAndOperator: IFilterInstance<P, E>["findConditionsByPropertyAndOperator"] = action(
    (property, operator) => {
      if (!this.expression) return [];
      return findConditionsByPropertyAndOperator(this.expression, property, operator);
    }
  );

  /**
   * Finds the first condition by property and operator.
   * @param property - The property to find the condition by.
   * @param operator - The operator to find the condition by.
   * @returns The first condition that matches the property and operator.
   */
  findFirstConditionByPropertyAndOperator: IFilterInstance<P, E>["findFirstConditionByPropertyAndOperator"] = action(
    (property, operator) => {
      if (!this.expression) return undefined;
      const conditions = findConditionsByPropertyAndOperator(this.expression, property, operator);
      return conditions[0];
    }
  );

  /**
   * Adds a condition to the filter expression.
   * @param groupOperator - The logical operator to use for the condition.
   * @param condition - The condition to add.
   * @param isNegation - Whether the condition should be negated.
   */
  addCondition: IFilterInstance<P, E>["addCondition"] = action((groupOperator, condition, isNegation = false) => {
    const conditionValue = condition.value;
    const hadActiveOql = this.isOqlMode && Boolean(this.oqlQuery?.trim());

    if (this.isOqlMode) {
      this.isOqlMode = false;
      this.oqlQuery = null;
      this.oqlDraft = null;
      this.isOqlDraftValid = true;
    }

    this.expression = this.helper.addConditionToExpression(this.expression, groupOperator, condition, isNegation);

    if (hadActiveOql || hasValidValue(conditionValue)) {
      this._notifyExpressionChange();
    }
  });

  /**
   * Updates the property of a condition in the filter expression.
   * @param conditionId - The id of the condition to update.
   * @param property - The new property for the condition.
   */
  updateConditionProperty: IFilterInstance<P, E>["updateConditionProperty"] = action(
    (conditionId: string, property: P, operator: TSupportedOperators, isNegation: boolean) => {
      if (!this.expression) return;
      const conditionBeforeUpdate = cloneDeep(findNodeById(this.expression, conditionId));
      if (!conditionBeforeUpdate || conditionBeforeUpdate.type !== FILTER_NODE_TYPE.CONDITION) return;

      // Update the condition property
      const updatedExpression = this.helper.handleConditionPropertyUpdate(
        this.expression,
        conditionId,
        property,
        operator,
        isNegation
      );

      if (updatedExpression) {
        this.expression = updatedExpression;
        this._notifyExpressionChange();
      }
    }
  );

  /**
   * Updates the operator of a condition in the filter expression.
   * @param conditionId - The id of the condition to update.
   * @param operator - The new operator for the condition.
   */
  updateConditionOperator: IFilterInstance<P, E>["updateConditionOperator"] = action(
    (conditionId: string, operator: TSupportedOperators, isNegation: boolean) => {
      if (!this.expression) return;
      const conditionBeforeUpdate = cloneDeep(findNodeById(this.expression, conditionId));
      if (!conditionBeforeUpdate || conditionBeforeUpdate.type !== FILTER_NODE_TYPE.CONDITION) return;

      // Get the operator configs for the current and new operators
      const currentOperatorConfig = this.configManager
        .getConfigByProperty(conditionBeforeUpdate.property)
        ?.getOperatorConfig(conditionBeforeUpdate.operator);
      const newOperatorConfig = this.configManager
        .getConfigByProperty(conditionBeforeUpdate.property)
        ?.getOperatorConfig(operator);
      // Reset the value if the operator config types are different
      const shouldResetConditionValue = currentOperatorConfig?.type !== newOperatorConfig?.type;

      // Use restructuring logic for operator changes
      const updatedExpression = this.helper.restructureExpressionForOperatorChange(
        this.expression,
        conditionId,
        operator,
        isNegation,
        shouldResetConditionValue
      );

      if (updatedExpression) {
        this.expression = updatedExpression;
      }

      if (hasValidValue(conditionBeforeUpdate.value)) {
        this._notifyExpressionChange();
      }
    }
  );

  /**
   * Updates the value of a condition in the filter expression with automatic optimization.
   * @param conditionId - The id of the condition to update.
   * @param value - The new value for the condition.
   * @param forceUpdate - Whether to force the update even if the value is the same as the condition before update.
   */
  updateConditionValue: IFilterInstance<P, E>["updateConditionValue"] = action(
    <V extends TFilterValue>(conditionId: string, value: SingleOrArray<V>, forceUpdate: boolean = false) => {
      // If the expression is not valid, return
      if (!this.expression) return;

      // Get the condition before update
      const conditionBeforeUpdate = cloneDeep(findNodeById(this.expression, conditionId));

      // If the condition is not valid, return
      if (!conditionBeforeUpdate || conditionBeforeUpdate.type !== FILTER_NODE_TYPE.CONDITION) return;

      // If the value is not valid, remove the condition
      if (!hasValidValue(value)) {
        this.removeCondition(conditionId);
        return;
      }

      // If the value is the same as the condition before update, return
      if (!forceUpdate && isEqual(conditionBeforeUpdate.value, value)) {
        return;
      }

      // Update the condition value
      updateNodeInExpression(this.expression, conditionId, {
        value,
      });

      // Notify the change
      this._notifyExpressionChange();
    }
  );

  /**
   * Removes a condition from the filter expression.
   * @param conditionId - The id of the condition to remove.
   */
  removeCondition: IFilterInstance<P, E>["removeCondition"] = action((conditionId) => {
    if (!this.expression) return;
    const { expression, shouldNotify } = removeNodeFromExpression(this.expression, conditionId);
    this.expression = expression;
    if (shouldNotify) {
      this._notifyExpressionChange();
    }
  });

  /**
   * Clears the filter expression.
   */
  clearFilters: IFilterInstance<P, E>["clearFilters"] = action(async () => {
    if (this.canClearFilters) {
      const shouldNotify = this.isOqlMode
        ? Boolean(this.oqlQuery && this.oqlQuery.trim().length > 0)
        : shouldNotifyChangeForExpression(this.expression);
      this.expression = null;
      if (this.isOqlMode) {
        this.oqlQuery = "";
        this.oqlDraft = "";
        this.isOqlDraftValid = true;
        this.oqlResetVersion += 1;
      }
      await this.clearFilterOptions?.onFilterClear();
      if (shouldNotify) {
        this._notifyExpressionChange();
      }
    } else {
      console.warn("Cannot clear filters: invalid expression or missing options.");
    }
  });

  /**
   * Saves the filter expression.
   */
  saveView: IFilterInstance<P, E>["saveView"] = action(async () => {
    if (this.canSaveView && this.saveViewOptions) {
      if (this.isOqlMode && this.isOqlDraftValid) {
        const effective = this._effectiveOqlString();
        if (effective !== (this.oqlQuery?.trim() ?? "")) {
          this.applyOql(effective);
        }
      }
      await this.saveViewOptions.onViewSave(this._getExternalExpression());
    } else {
      console.warn("Cannot save view: invalid expression or missing options.");
    }
  });

  /**
   * Updates the filter expression.
   */
  updateView: IFilterInstance<P, E>["updateView"] = action(async () => {
    if (this.canUpdateView && this.updateViewOptions) {
      if (this.isOqlMode && this.isOqlDraftValid) {
        const effective = this._effectiveOqlString();
        if (effective !== (this.oqlQuery?.trim() ?? "")) {
          this.applyOql(effective);
        }
      }
      await this.updateViewOptions.onViewUpdate(this._getExternalExpression());
      this._resetInitialFilterExpression();
    } else {
      console.warn("Cannot update view: invalid expression or missing options.");
    }
  });

  /**
   * Updates the expression options for the filter instance.
   * This allows dynamic updates to options like isDisabled properties.
   */
  updateExpressionOptions: IFilterInstance<P, E>["updateExpressionOptions"] = action((newOptions) => {
    this.expressionOptions = {
      ...this.expressionOptions,
      ...newOptions,
    };
  });

  // ------------ private helpers ------------
  /**
   * Resets the initial filter expression to the current expression.
   */
  private _effectiveOqlString(): string {
    return (this.oqlDraft !== null ? this.oqlDraft : (this.oqlQuery ?? "")).trim();
  }

  private _resetInitialFilterExpression(): void {
    this.initialFilterExpression = cloneDeep(this.expression);
    this.initialIsOqlMode = this.isOqlMode;
    this.initialOqlQuery = this.oqlQuery;
  }

  /**
   * Returns the external filter representation of the filter instance.
   * @returns The external filter representation of the filter instance.
   */
  private _getExternalExpression = computedFn(() => {
    if (this.isOqlMode) {
      const trimmed = this.oqlQuery?.trim() ?? "";
      return (trimmed ? { oql: trimmed } : {}) as unknown as E;
    }
    return this.adapter.toExternal(sanitizeAndStabilizeExpression(toJS(this.expression)));
  });

  /**
   * Notifies the parent component of the expression change.
   */
  private _notifyExpressionChange(): void {
    this.onExpressionChange?.(this._getExternalExpression());
  }
}
