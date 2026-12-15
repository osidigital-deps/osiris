/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React, { useCallback, useState } from "react";
import { observer } from "mobx-react";
import { Code2, ListFilterPlus } from "lucide-react";
import { Transition } from "@headlessui/react";
// plane imports
import { Button } from "@plane/propel/button";
import type { IFilterInstance } from "@plane/shared-state";
import type { TExternalFilter, TFilterProperty } from "@plane/types";
import { cn, EHeaderVariant, Header, Loader } from "@plane/ui";
import type { TOqlContext } from "@/lib/oql/oql";
// local imports
import type { TAddFilterButtonProps } from "./add-filters/button";
import { AddFilterButton } from "./add-filters/button";
import { FilterItem } from "./filter-item/root";
import { OqlQueryBar } from "./oql-query-bar";

export type TFiltersRowProps<K extends TFilterProperty, E extends TExternalFilter> = {
  buttonConfig?: TAddFilterButtonProps<K, E>["buttonConfig"];
  disabledAllOperations?: boolean;
  enableOql?: boolean;
  filter: IFilterInstance<K, E>;
  oqlContext?: TOqlContext;
  variant?: "modal" | "header";
  trackerElements?: {
    clearFilter?: string;
    saveView?: string;
    updateView?: string;
  };
};

export const FiltersRow = observer(function FiltersRow<K extends TFilterProperty, E extends TExternalFilter>(
  props: TFiltersRowProps<K, E>
) {
  const {
    buttonConfig,
    disabledAllOperations: disabledAllOperationsProp = false,
    enableOql = false,
    filter,
    oqlContext,
    variant = "header",
    trackerElements,
  } = props;

  const disabledAllOperations =
    disabledAllOperationsProp || (!filter.isOqlMode && !filter.configManager.areConfigsReady);
  const hasAnyConditions = filter.allConditionsForDisplay.length > 0;
  const hasAvailableOperations =
    !disabledAllOperations && (filter.canClearFilters || filter.canSaveView || filter.canUpdateView);

  if (!enableOql && !filter.isOqlMode && !filter.configManager.areConfigsReady && !hasAnyConditions) {
    return (
      <RowTransition show={filter.isVisible}>
        <Loader>
          <Loader.Item height="44px" width="100%" className={cn({ "rounded-none": variant === "header" })} />
        </Loader>
      </RowTransition>
    );
  }

  const mainContent = (
    <div className="flex w-full items-start gap-2 rounded-lg bg-layer-1 px-4 py-2">
      <div className="flex w-full flex-wrap items-center gap-2">
        <FiltersRowLeftContent
          buttonConfig={buttonConfig}
          disabledAllOperations={disabledAllOperations}
          disabledOqlInput={disabledAllOperationsProp}
          enableOql={enableOql}
          filter={filter}
          hasAnyConditions={hasAnyConditions}
          oqlContext={oqlContext}
          variant={variant}
        />
      </div>
      <div
        className={cn("flex items-center gap-2 border-l border-subtle pl-4", {
          "border-l-transparent pl-0": !hasAvailableOperations,
        })}
      >
        {!disabledAllOperations && <FiltersRowActions filter={filter} trackerElements={trackerElements} />}
      </div>
    </div>
  );

  return (
    <RowTransition show={filter.isVisible}>
      {variant === "modal" ? (
        <div className="flex min-h-11 w-full flex-wrap items-center gap-2 rounded-lg bg-layer-1 p-2">{mainContent}</div>
      ) : (
        <Header variant={EHeaderVariant.TERNARY} className="min-h-11 bg-surface-1 !px-3">
          {mainContent}
        </Header>
      )}
    </RowTransition>
  );
});

type TFiltersRowLeftContentProps<K extends TFilterProperty, E extends TExternalFilter> = {
  buttonConfig?: TAddFilterButtonProps<K, E>["buttonConfig"];
  disabledAllOperations: boolean;
  disabledOqlInput: boolean;
  enableOql: boolean;
  filter: IFilterInstance<K, E>;
  hasAnyConditions: boolean;
  oqlContext?: TOqlContext;
  variant: "modal" | "header";
};

const FiltersRowLeftContent = observer(function FiltersRowLeftContent<
  K extends TFilterProperty,
  E extends TExternalFilter,
>(props: TFiltersRowLeftContentProps<K, E>) {
  const {
    buttonConfig,
    disabledAllOperations,
    disabledOqlInput,
    enableOql,
    filter,
    hasAnyConditions,
    oqlContext,
    variant,
  } = props;

  if (enableOql && filter.isOqlMode) {
    return (
      <div className="flex w-full items-start gap-2">
        <div className="min-w-0 flex-1">
          <OqlQueryBar
            key={`${filter.id}-${filter.oqlResetVersion}`}
            value={filter.oqlQuery ?? ""}
            onApply={(q) => filter.applyOql(q)}
            onClear={() => filter.applyOql("")}
            onDraftChange={(draft, isValid) => filter.setOqlDraft(draft, isValid)}
            autoApplyValidChange={variant === "modal"}
            context={oqlContext}
            disabled={disabledOqlInput}
            compact
          />
        </div>
        {variant === "modal" && (
          <button
            type="button"
            onClick={() => filter.switchToBasic(undefined, Boolean(filter.oqlQuery?.trim()))}
            className="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1 rounded-md border border-subtle bg-layer-2 px-2.5 text-caption-sm-medium text-secondary hover:bg-layer-3 hover:text-primary"
          >
            <ListFilterPlus className="size-3.5" />
            <span>Filters</span>
          </button>
        )}
      </div>
    );
  }

  const defaultButtonConfig: Partial<TAddFilterButtonProps<K, E>["buttonConfig"]> = {
    label: variant === "modal" && !hasAnyConditions ? "Filters" : null,
  };

  return (
    <>
      {filter.allConditionsForDisplay.map((condition) => (
        <FilterItem key={condition.id} filter={filter} condition={condition} isDisabled={disabledAllOperations} />
      ))}
      <AddFilterButton
        filter={filter}
        buttonConfig={{
          label: null,
          ...defaultButtonConfig,
          size: "lg",
          iconConfig: {
            shouldShowIcon: true,
            iconComponent: ListFilterPlus,
          },
          ...buttonConfig,
          isDisabled: disabledAllOperations,
        }}
      />
      {enableOql && variant === "modal" && (
        <button
          type="button"
          onClick={() => filter.switchToOql("", filter.hasActiveFilters)}
          className="inline-flex h-7 cursor-pointer items-center gap-1 rounded-md border border-subtle bg-layer-2 px-2.5 text-caption-sm-medium text-secondary hover:bg-layer-3 hover:text-primary"
        >
          <Code2 className="size-3.5" />
          <span>OQL</span>
        </button>
      )}
    </>
  );
});

type TFiltersRowActionsProps<K extends TFilterProperty, E extends TExternalFilter> = {
  filter: IFilterInstance<K, E>;
  trackerElements?: TFiltersRowProps<K, E>["trackerElements"];
};

const FiltersRowActions = observer(function FiltersRowActions<K extends TFilterProperty, E extends TExternalFilter>(
  props: TFiltersRowActionsProps<K, E>
) {
  const { filter, trackerElements } = props;
  const [isUpdating, setIsUpdating] = useState(false);

  const handleUpdate = useCallback(async () => {
    setIsUpdating(true);
    try {
      await filter.updateView();
    } finally {
      setTimeout(() => setIsUpdating(false), 240); // To avoid flickering
    }
  }, [filter]);

  return (
    <>
      <ElementTransition show={filter.canClearFilters}>
        <Button
          variant="secondary"
          className={COMMON_OPERATION_BUTTON_CLASSNAME}
          onClick={filter.clearFilters}
          data-ph-element={trackerElements?.clearFilter}
        >
          {filter.clearFilterOptions?.label ?? "Clear all"}
        </Button>
      </ElementTransition>
      <ElementTransition show={filter.canSaveView}>
        <Button
          variant="secondary"
          className={COMMON_OPERATION_BUTTON_CLASSNAME}
          onClick={filter.saveView}
          data-ph-element={trackerElements?.saveView}
        >
          {filter.saveViewOptions?.label ?? "Save view"}
        </Button>
      </ElementTransition>
      <ElementTransition show={filter.canUpdateView}>
        <Button
          variant="secondary"
          className={COMMON_OPERATION_BUTTON_CLASSNAME}
          onClick={handleUpdate}
          loading={isUpdating}
          disabled={isUpdating}
          data-ph-element={trackerElements?.updateView}
        >
          {isUpdating ? "Confirming" : (filter.updateViewOptions?.label ?? "Update view")}
        </Button>
      </ElementTransition>
    </>
  );
});

const COMMON_OPERATION_BUTTON_CLASSNAME = "py-1";

type TElementTransitionProps = {
  children: React.ReactNode;
  show: boolean;
};

const ElementTransition = observer(function ElementTransition(props: TElementTransitionProps) {
  return (
    <Transition
      show={props.show}
      enter="transition ease-out duration-200"
      enterFrom="opacity-0 scale-95"
      enterTo="opacity-100 scale-100"
      leave="transition ease-in duration-150"
      leaveFrom="opacity-100 scale-100"
      leaveTo="opacity-0 scale-95"
    >
      {props.children}
    </Transition>
  );
});

type TRowTransitionProps = {
  children: React.ReactNode;
  show: boolean;
};

const RowTransition = observer(function RowTransition(props: TRowTransitionProps) {
  return (
    <Transition
      show={props.show}
      enter="transition-all duration-150 ease-out"
      enterFrom="opacity-0 -translate-y-1"
      enterTo="opacity-100 translate-y-0"
      leave="transition-all duration-100 ease-in"
      leaveFrom="opacity-100 translate-y-0"
      leaveTo="opacity-0 -translate-y-1"
    >
      {props.children}
    </Transition>
  );
});
