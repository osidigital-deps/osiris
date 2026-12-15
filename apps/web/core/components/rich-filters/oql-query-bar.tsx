/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Code2, HelpCircle, Search, X } from "lucide-react";
import { cn } from "@plane/ui";
import type { TOqlContext, TOqlSuggestion } from "@/lib/oql/oql";
import { applyOqlSuggestion, getOqlSuggestions, validateOql } from "@/lib/oql/oql";
import { OqlHelpPopover, OqlSuggestionsPopover, useOqlOutsideClick, useOqlPopoverPosition } from "./oql-popovers";

export type TOqlQueryBarProps = {
  value: string;
  onApply: (oql: string) => void;
  onClear?: () => void;
  onDraftChange?: (draft: string, isValid: boolean) => void;
  autoApplyValidChange?: boolean;
  context?: TOqlContext;
  disabled?: boolean;
  placeholder?: string;
  compact?: boolean;
  focusOnMount?: boolean;
  className?: string;
};

export function OqlQueryBar(props: TOqlQueryBarProps) {
  const {
    value,
    onApply,
    onClear,
    onDraftChange,
    autoApplyValidChange = false,
    context,
    disabled = false,
    placeholder = 'e.g. assignee = currentUser() AND status NOT IN ("Done", "Cancelled") ORDER BY priority DESC',
    compact = false,
    focusOnMount = false,
    className,
  } = props;

  const [draft, setDraft] = useState(value);
  const [cursor, setCursor] = useState(value.length);
  const [isFocused, setIsFocused] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const suggestionsRef = useRef<HTMLDivElement>(null);
  const helpRef = useRef<HTMLDivElement>(null);

  const validation = useMemo(() => validateOql(draft, context), [draft, context]);
  const suggestions = useMemo(
    () => (isFocused && !disabled ? getOqlSuggestions(draft, cursor, context) : []),
    [isFocused, disabled, draft, cursor, context]
  );

  useEffect(() => {
    if (focusOnMount) inputRef.current?.focus();
  }, [focusOnMount]);

  const showSuggestions = isFocused && suggestions.length > 0;
  const popoverCoords = useOqlPopoverPosition(barRef, showSuggestions || showHelp);
  const closePopovers = useCallback(() => {
    setIsFocused(false);
    setShowHelp(false);
  }, []);
  useOqlOutsideClick(barRef, suggestionsRef, helpRef, closePopovers);

  const updateDraft = useCallback(
    (nextDraft: string, nextCursor: number, shouldAutoApply = false) => {
      setDraft(nextDraft);
      setCursor(nextCursor);
      setSelectedIndex(-1);
      const check = validateOql(nextDraft, context);
      inputRef.current?.setCustomValidity(check.valid ? "" : check.error);
      onDraftChange?.(nextDraft, check.valid);
      if (shouldAutoApply && autoApplyValidChange && !disabled) {
        const trimmed = nextDraft.trim();
        if (trimmed !== value.trim() && check.valid) {
          onApply(trimmed);
        }
      }
    },
    [context, onDraftChange, autoApplyValidChange, disabled, value, onApply]
  );

  const commitQuery = useCallback(
    (nextDraft: string) => {
      if (disabled) return;
      const trimmed = nextDraft.trim();
      if (!validateOql(trimmed, context).valid) return;
      closePopovers();
      onApply(trimmed);
    },
    [disabled, context, closePopovers, onApply]
  );

  const acceptSuggestion = useCallback(
    (suggestion: TOqlSuggestion) => {
      const { nextQuery, nextCursor } = applyOqlSuggestion(draft, suggestion);
      updateDraft(nextQuery, nextCursor, true);
      requestAnimationFrame(() => {
        inputRef.current?.focus();
        inputRef.current?.setSelectionRange(nextCursor, nextCursor);
      });
    },
    [draft, updateDraft]
  );

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.ctrlKey && event.key === " ") {
      event.preventDefault();
      setIsFocused(true);
      setSelectedIndex(suggestions.length > 0 ? 0 : -1);
      return;
    }

    if (suggestions.length > 0 && isFocused) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setSelectedIndex((prev) => (prev + 1) % suggestions.length);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        setSelectedIndex((prev) => (prev <= 0 ? suggestions.length - 1 : prev - 1));
        return;
      }
      if (event.key === "Tab") {
        const chosen = suggestions[selectedIndex >= 0 ? selectedIndex : 0];
        if (chosen) {
          event.preventDefault();
          acceptSuggestion(chosen);
          return;
        }
      }
      if (event.key === "Enter" && !event.metaKey && !event.ctrlKey && selectedIndex >= 0) {
        const chosen = suggestions[selectedIndex];
        if (chosen) {
          event.preventDefault();
          acceptSuggestion(chosen);
          return;
        }
      }
    }

    if (event.key === "Enter") {
      event.preventDefault();
      commitQuery(draft);
      return;
    }

    if (event.key === "Escape") {
      closePopovers();
    }
  };

  const handleClear = () => {
    updateDraft("", 0);
    if (onClear) {
      onClear();
    } else {
      onApply("");
    }
    inputRef.current?.focus();
  };

  const syncCursorFromInput = (target: HTMLInputElement) => {
    const nextCursor = target.selectionStart ?? draft.length;
    if (nextCursor !== cursor) {
      setCursor(nextCursor);
      setSelectedIndex(-1);
    }
  };

  const isDirty = draft.trim() !== value.trim();
  const borderClass = !validation.valid
    ? "border-danger-strong focus-within:border-danger-strong"
    : isFocused
      ? "border-accent-strong"
      : "border-subtle";

  return (
    <div ref={barRef} className={cn("relative flex w-full flex-col gap-1", className)}>
      <div
        className={cn(
          "flex w-full items-center gap-1.5 rounded-md border bg-layer-1 transition-colors",
          compact ? "h-8 px-2" : "min-h-9 px-2.5 py-1",
          borderClass
        )}
      >
        <span className="inline-flex shrink-0 items-center gap-1 rounded bg-layer-2 px-1.5 py-0.5 text-caption-sm-medium text-accent-primary">
          <Code2 className="size-3.5" />
          OQL
        </span>

        <input
          ref={inputRef}
          type="text"
          value={draft}
          disabled={disabled}
          spellCheck={false}
          autoComplete="off"
          aria-label="OQL query"
          placeholder={placeholder}
          className="font-mono min-w-0 flex-1 bg-transparent text-13 text-primary placeholder:text-placeholder focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
          onFocus={() => {
            setIsFocused(true);
            setShowHelp(false);
          }}
          onClick={(e) => syncCursorFromInput(e.currentTarget)}
          onKeyUp={(e) => syncCursorFromInput(e.currentTarget)}
          onKeyDown={handleKeyDown}
          onChange={(e) => {
            const next = e.target.value;
            setIsFocused(true);
            updateDraft(next, e.currentTarget.selectionStart ?? next.length, true);
          }}
        />

        {draft.trim().length > 0 && (
          <span
            className="flex shrink-0 items-center"
            title={validation.valid ? "Valid OQL syntax" : `${validation.error} (char ${validation.position + 1})`}
          >
            {validation.valid ? (
              <CheckCircle2 className="text-emerald-500 size-3.5" />
            ) : (
              <AlertCircle className="size-3.5 text-danger-primary" />
            )}
          </span>
        )}

        {draft.length > 0 && !disabled && (
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={handleClear}
            title="Clear OQL query"
            aria-label="Clear OQL query"
            className="inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded text-tertiary hover:bg-layer-2 hover:text-primary"
          >
            <X className="size-3.5" />
          </button>
        )}

        <button
          type="button"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => {
            setShowHelp((prev) => !prev);
            setIsFocused(false);
          }}
          title="OQL examples & syntax help"
          aria-label="OQL examples and syntax help"
          className={cn(
            "inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded text-tertiary hover:bg-layer-2 hover:text-primary",
            showHelp && "bg-layer-2 text-primary"
          )}
        >
          <HelpCircle className="size-3.5" />
        </button>

        {!autoApplyValidChange && (
          <SearchSubmitButton
            disabled={disabled || !validation.valid}
            isDirty={isDirty}
            onClick={() => commitQuery(draft)}
          />
        )}
      </div>

      {!validation.valid && (
        <div className="flex items-center gap-1.5 px-1 text-caption-sm-regular text-danger-primary" role="alert">
          <AlertCircle className="size-3 shrink-0" />
          <span>
            {validation.error} (column {validation.position + 1})
          </span>
        </div>
      )}

      {showSuggestions && popoverCoords && (
        <OqlSuggestionsPopover
          suggestionsRef={suggestionsRef}
          coords={popoverCoords}
          suggestions={suggestions}
          selectedIndex={selectedIndex}
          onSelect={acceptSuggestion}
          onHighlight={setSelectedIndex}
        />
      )}

      {showHelp && popoverCoords && (
        <OqlHelpPopover
          helpRef={helpRef}
          coords={popoverCoords}
          onClose={() => setShowHelp(false)}
          onSelectExample={(query) => {
            updateDraft(query, query.length);
            commitQuery(query);
          }}
        />
      )}
    </div>
  );
}

function SearchSubmitButton(props: { disabled: boolean; isDirty: boolean; onClick: () => void }) {
  const { disabled, isDirty, onClick } = props;
  return (
    <button
      type="button"
      disabled={disabled}
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded px-2.5 py-1 text-caption-sm-medium transition-colors",
        disabled
          ? "cursor-not-allowed bg-layer-2 text-tertiary"
          : isDirty
            ? "cursor-pointer bg-accent-primary text-on-color hover:bg-accent-primary/90"
            : "cursor-pointer bg-layer-2 text-primary hover:bg-layer-3"
      )}
    >
      <Search className="size-3" />
      Search
    </button>
  );
}
