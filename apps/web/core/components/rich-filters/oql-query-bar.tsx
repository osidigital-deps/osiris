/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, CheckCircle2, Code2, HelpCircle, Search, X } from "lucide-react";
import { cn } from "@plane/ui";
import type { TOqlContext, TOqlSuggestion } from "@/lib/oql/oql";
import { applyOqlSuggestion, getOqlSuggestions, validateOql } from "@/lib/oql/oql";

const OQL_EXAMPLES: readonly { label: string; query: string }[] = [
  {
    label: "My open items",
    query: 'assignee = currentUser() AND status NOT IN ("Done", "Cancelled") ORDER BY priority DESC',
  },
  {
    label: "High priority due soon",
    query: "priority IN (urgent, high) AND due <= +7d ORDER BY due ASC",
  },
  {
    label: "Active sprint work",
    query: "sprint IN openSprints() AND status != Done",
  },
  {
    label: "Completed late",
    query: "actualEndDate > due ORDER BY actualEndDate DESC",
  },
  {
    label: "Heavy time spent",
    query: "timeSpent >= 4h AND updated >= -7d",
  },
];

const KIND_BADGE: Record<TOqlSuggestion["kind"], { text: string; cls: string }> = {
  field: { text: "FIELD", cls: "bg-accent-subtle text-accent-primary" },
  operator: { text: "OP", cls: "bg-layer-2 text-secondary" },
  function: { text: "FN", cls: "bg-purple-500/10 text-purple-400" },
  value: { text: "VAL", cls: "bg-emerald-500/10 text-emerald-400" },
  keyword: { text: "KW", cls: "bg-amber-500/10 text-amber-400" },
};

export type TOqlQueryBarProps = {
  value: string;
  onApply: (oql: string) => void;
  onClear?: () => void;
  onDraftChange?: (draft: string, isValid: boolean) => void;
  autoApplyValidChange?: boolean;
  resetSignal?: number;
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
    resetSignal = 0,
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
  const [popoverCoords, setPopoverCoords] = useState<{ top: number; left: number; width: number } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const suggestionsRef = useRef<HTMLDivElement>(null);
  const helpRef = useRef<HTMLDivElement>(null);
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const prevResetSignalRef = useRef(resetSignal);

  // Keep draft synced when external filter changes (skip resetting if only outer whitespace differs, e.g. modal autoApply)
  useEffect(() => {
    if (draftRef.current.trim() === value.trim()) return;
    setDraft(value);
    setCursor(value.length);
  }, [value]);

  // Force-sync input draft when Clear all / Reset is triggered externally (even if value was already "")
  useEffect(() => {
    if (prevResetSignalRef.current === resetSignal) return;
    prevResetSignalRef.current = resetSignal;
    setDraft(value);
    setCursor(value.length);
  }, [resetSignal, value]);

  const validation = useMemo(() => validateOql(draft, context), [draft, context]);
  const suggestions = useMemo(
    () => (isFocused && !disabled ? getOqlSuggestions(draft, cursor, context) : []),
    [isFocused, disabled, draft, cursor, context]
  );

  useEffect(() => {
    if (focusOnMount) inputRef.current?.focus();
  }, [focusOnMount]);

  useEffect(() => {
    inputRef.current?.setCustomValidity(validation.valid ? "" : validation.error);
    onDraftChange?.(draft, validation.valid);
  }, [draft, validation, onDraftChange]);

  useEffect(() => {
    setSelectedIndex(-1);
  }, [draft, cursor]);

  const showSuggestions = isFocused && suggestions.length > 0;
  const shouldMeasure = showSuggestions || showHelp;

  useEffect(() => {
    if (!shouldMeasure) return;
    const updatePosition = () => {
      const rect = barRef.current?.getBoundingClientRect();
      if (!rect) return;
      setPopoverCoords({
        top: rect.bottom + 4,
        left: rect.left,
        width: rect.width,
      });
    };
    updatePosition();
    window.addEventListener("scroll", updatePosition, true);
    window.addEventListener("resize", updatePosition);
    return () => {
      window.removeEventListener("scroll", updatePosition, true);
      window.removeEventListener("resize", updatePosition);
    };
  }, [shouldMeasure]);

  // Close popovers when clicking outside bar and portaled popovers
  useEffect(() => {
    const handlePointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      const inBar = barRef.current?.contains(target) ?? false;
      const inSuggestions = suggestionsRef.current?.contains(target) ?? false;
      const inHelp = helpRef.current?.contains(target) ?? false;
      if (!inBar && !inSuggestions && !inHelp) {
        setIsFocused(false);
        setShowHelp(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, []);

  const commitQuery = useCallback(
    (nextDraft: string) => {
      if (disabled) return;
      const trimmed = nextDraft.trim();
      const check = validateOql(trimmed, context);
      if (!check.valid) return;
      setIsFocused(false);
      setShowHelp(false);
      onApply(trimmed);
    },
    [disabled, context, onApply]
  );

  const acceptSuggestion = useCallback(
    (suggestion: TOqlSuggestion) => {
      const { nextQuery, nextCursor } = applyOqlSuggestion(draft, suggestion);
      setDraft(nextQuery);
      setCursor(nextCursor);
      setSelectedIndex(-1);
      if (autoApplyValidChange && !disabled) {
        const trimmed = nextQuery.trim();
        if (trimmed !== value.trim() && validateOql(trimmed, context).valid) {
          onApply(trimmed);
        }
      }
      requestAnimationFrame(() => {
        inputRef.current?.focus();
        inputRef.current?.setSelectionRange(nextCursor, nextCursor);
      });
    },
    [draft, autoApplyValidChange, disabled, value, context, onApply]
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
      setIsFocused(false);
      setShowHelp(false);
    }
  };

  const handleClear = () => {
    setDraft("");
    setCursor(0);
    if (onClear) {
      onClear();
    } else {
      onApply("");
    }
    inputRef.current?.focus();
  };

  const isDirty = draft.trim() !== value.trim();

  return (
    <div ref={barRef} className={cn("relative flex w-full flex-col gap-1", className)}>
      <div
        className={cn(
          "flex w-full items-center gap-1.5 rounded-md border bg-layer-1 transition-colors",
          compact ? "h-8 px-2" : "min-h-9 px-2.5 py-1",
          !validation.valid
            ? "border-danger-strong focus-within:border-danger-strong"
            : isFocused
              ? "border-accent-strong"
              : "border-subtle"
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
          onClick={(e) => setCursor(e.currentTarget.selectionStart ?? draft.length)}
          onKeyUp={(e) => setCursor(e.currentTarget.selectionStart ?? draft.length)}
          onKeyDown={handleKeyDown}
          onChange={(e) => {
            const next = e.target.value;
            setDraft(next);
            setCursor(e.currentTarget.selectionStart ?? next.length);
            setIsFocused(true);
            if (autoApplyValidChange && !disabled) {
              const trimmed = next.trim();
              if (trimmed !== value.trim() && validateOql(trimmed, context).valid) {
                onApply(trimmed);
              }
            }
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
          <button
            type="button"
            disabled={disabled || !validation.valid}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => commitQuery(draft)}
            className={cn(
              "inline-flex shrink-0 items-center gap-1 rounded px-2.5 py-1 text-caption-sm-medium transition-colors",
              disabled || !validation.valid
                ? "cursor-not-allowed bg-layer-2 text-tertiary"
                : isDirty
                  ? "cursor-pointer bg-accent-primary text-on-color hover:bg-accent-primary/90"
                  : "cursor-pointer bg-layer-2 text-primary hover:bg-layer-3"
            )}
          >
            <Search className="size-3" />
            Search
          </button>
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

      {typeof document !== "undefined" &&
        showSuggestions &&
        popoverCoords &&
        createPortal(
          <div
            ref={suggestionsRef}
            style={{
              position: "fixed",
              top: popoverCoords.top,
              left: popoverCoords.left,
              width: popoverCoords.width,
            }}
            className="shadow-lg z-[9999] max-h-64 overflow-y-auto rounded-md border border-subtle bg-layer-1 p-1"
          >
            {suggestions.map((suggestion, index) => {
              const badge = KIND_BADGE[suggestion.kind];
              const isActive = index === selectedIndex;
              return (
                <button
                  key={`${suggestion.kind}-${suggestion.label}`}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    acceptSuggestion(suggestion);
                  }}
                  onMouseEnter={() => setSelectedIndex(index)}
                  className={cn(
                    "flex w-full cursor-pointer items-center justify-between gap-3 rounded px-2 py-1.5 text-left text-12 transition-colors",
                    isActive ? "bg-layer-2 text-primary" : "text-secondary hover:bg-layer-2"
                  )}
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <span className={cn("font-mono rounded px-1 py-0.5 text-[10px] font-semibold", badge.cls)}>
                      {badge.text}
                    </span>
                    <span className="font-mono truncate text-12 text-primary">{suggestion.label}</span>
                  </span>
                  {suggestion.detail && (
                    <span className="shrink-0 truncate text-11 text-tertiary">{suggestion.detail}</span>
                  )}
                </button>
              );
            })}
            <div className="mt-1 flex items-center justify-between border-t border-subtle px-2 pt-1 text-[11px] text-tertiary">
              <span>Tab / Enter to insert</span>
              <span>Enter / Cmd+Enter to search</span>
            </div>
          </div>,
          document.body
        )}

      {typeof document !== "undefined" &&
        showHelp &&
        popoverCoords &&
        createPortal(
          <div
            ref={helpRef}
            style={{
              position: "fixed",
              top: popoverCoords.top,
              left: popoverCoords.left,
              maxWidth: Math.max(popoverCoords.width, 640),
              width: popoverCoords.width,
            }}
            className="shadow-lg z-[9999] rounded-md border border-subtle bg-layer-1 p-3"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="text-12 font-medium text-primary">OQL Quick Examples &amp; Supported Syntax</span>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => setShowHelp(false)}
                className="cursor-pointer rounded p-0.5 text-tertiary hover:bg-layer-2 hover:text-primary"
              >
                <X className="size-3.5" />
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {OQL_EXAMPLES.map((example) => (
                <button
                  key={example.label}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    setDraft(example.query);
                    setCursor(example.query.length);
                    commitQuery(example.query);
                  }}
                  className="flex cursor-pointer flex-col items-start rounded border border-subtle bg-layer-2 px-2 py-1 text-left hover:border-accent-strong"
                >
                  <span className="text-11 font-medium text-primary">{example.label}</span>
                  <code className="font-mono text-[11px] text-secondary">{example.query}</code>
                </button>
              ))}
            </div>
            <p className="mt-2 text-11 text-tertiary">
              Operators: <code>= != ~ !~ &gt; &gt;= &lt; &lt;= IN NOT IN IS EMPTY IS NOT EMPTY AND OR NOT ()</code> |
              Functions:{" "}
              <code>currentUser() openSprints() futureSprints() closedSprints() today() now() startOfWeek()</code> |
              Custom fields: <code>cf[FieldName]</code>
            </p>
          </div>,
          document.body
        )}
    </div>
  );
}
