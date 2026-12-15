/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React, { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { cn } from "@plane/ui";
import type { TOqlSuggestion } from "@/lib/oql/oql";

export type TPopoverCoords = {
  top: number;
  left: number;
  width: number;
};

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

export function useOqlPopoverPosition(
  barRef: React.RefObject<HTMLDivElement>,
  shouldMeasure: boolean
): TPopoverCoords | null {
  const [popoverCoords, setPopoverCoords] = useState<TPopoverCoords | null>(null);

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
  }, [barRef, shouldMeasure]);

  return popoverCoords;
}

export function useOqlOutsideClick(
  barRef: React.RefObject<HTMLDivElement>,
  suggestionsRef: React.RefObject<HTMLDivElement>,
  helpRef: React.RefObject<HTMLDivElement>,
  onOutside: () => void
) {
  useEffect(() => {
    const handlePointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      const inBar = barRef.current?.contains(target) ?? false;
      const inSuggestions = suggestionsRef.current?.contains(target) ?? false;
      const inHelp = helpRef.current?.contains(target) ?? false;
      if (!inBar && !inSuggestions && !inHelp) {
        onOutside();
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [barRef, suggestionsRef, helpRef, onOutside]);
}

type TOqlSuggestionsPopoverProps = {
  suggestionsRef: React.RefObject<HTMLDivElement>;
  coords: TPopoverCoords;
  suggestions: TOqlSuggestion[];
  selectedIndex: number;
  onSelect: (suggestion: TOqlSuggestion) => void;
  onHighlight: (index: number) => void;
};

export function OqlSuggestionsPopover(props: TOqlSuggestionsPopoverProps) {
  const { suggestionsRef, coords, suggestions, selectedIndex, onSelect, onHighlight } = props;
  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      ref={suggestionsRef}
      style={{
        position: "fixed",
        top: coords.top,
        left: coords.left,
        width: coords.width,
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
              onSelect(suggestion);
            }}
            onMouseEnter={() => onHighlight(index)}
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
            {suggestion.detail && <span className="shrink-0 truncate text-11 text-tertiary">{suggestion.detail}</span>}
          </button>
        );
      })}
      <div className="mt-1 flex items-center justify-between border-t border-subtle px-2 pt-1 text-[11px] text-tertiary">
        <span>Tab / Enter to insert</span>
        <span>Enter / Cmd+Enter to search</span>
      </div>
    </div>,
    document.body
  );
}

type TOqlHelpPopoverProps = {
  helpRef: React.RefObject<HTMLDivElement>;
  coords: TPopoverCoords;
  onClose: () => void;
  onSelectExample: (query: string) => void;
};

export function OqlHelpPopover(props: TOqlHelpPopoverProps) {
  const { helpRef, coords, onClose, onSelectExample } = props;
  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      ref={helpRef}
      style={{
        position: "fixed",
        top: coords.top,
        left: coords.left,
        maxWidth: Math.max(coords.width, 640),
        width: coords.width,
      }}
      className="shadow-lg z-[9999] rounded-md border border-subtle bg-layer-1 p-3"
    >
      <div className="mb-2 flex items-center justify-between">
        <span className="text-12 font-medium text-primary">OQL Quick Examples &amp; Supported Syntax</span>
        <button
          type="button"
          onMouseDown={(e) => e.preventDefault()}
          onClick={onClose}
          aria-label="Close OQL syntax help"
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
            onClick={() => onSelectExample(example.query)}
            className="flex cursor-pointer flex-col items-start rounded border border-subtle bg-layer-2 px-2 py-1 text-left hover:border-accent-strong"
          >
            <span className="text-11 font-medium text-primary">{example.label}</span>
            <code className="font-mono text-[11px] text-secondary">{example.query}</code>
          </button>
        ))}
      </div>
      <p className="mt-2 text-11 text-tertiary">
        Operators: <code>= != ~ !~ &gt; &gt;= &lt; &lt;= IN NOT IN IS EMPTY IS NOT EMPTY AND OR NOT ()</code> |
        Functions: <code>currentUser() openSprints() futureSprints() closedSprints() today() now() startOfWeek()</code>{" "}
        | Custom fields: <code>cf[FieldName]</code>
      </p>
    </div>,
    document.body
  );
}
