/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Calendar,
  ChevronDown,
  CopyPlus,
  ExternalLink,
  Flag,
  Layers,
  Lock,
  Minus,
  PenTool,
  RefreshCw,
  Ticket,
  Unlock,
} from "lucide-react";
import { cn } from "@plane/utils";
import type {
  IBoardEmbeddedSnapshot,
  IBoardLinkedIssue,
  IBoardProjectStateOption,
  IEmbedNode,
  TAnchorSide,
  TBoardNode,
  TBoardRenderStyle,
} from "../types";
import { buildSketchRectPath } from "./arch-dsl";
import { ArchServiceIcon, getArchIconSpec } from "./arch-icons";
import { buildFreehandPath, buildVariableWidthStrokePath } from "./canvas-utils";
import { EmbeddedDiagramPreview } from "./embed-diagram-modal";
import { ShapeSvg } from "./shape-renderer";

const SKETCH_FONT = '"Virgil", "Segoe Print", "Bradley Hand", "Chalkboard SE", cursive';

export type TResizeHandle = "nw" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w";

const PRIORITY_STYLES: Record<string, { label: string; color: string }> = {
  urgent: { label: "Urgent", color: "#EF4444" },
  high: { label: "High", color: "#F97316" },
  medium: { label: "Medium", color: "#EAB308" },
  low: { label: "Low", color: "#3B82F6" },
  none: { label: "No priority", color: "#94A3B8" },
};

function PriorityIcon({ priority }: { priority: string }) {
  const style = PRIORITY_STYLES[priority] ?? PRIORITY_STYLES.none;
  if (priority === "urgent") return <AlertCircle className="size-3.5" style={{ color: style.color }} />;
  if (priority === "high") return <ArrowUp className="size-3.5" style={{ color: style.color }} />;
  if (priority === "low") return <ArrowDown className="size-3.5" style={{ color: style.color }} />;
  if (priority === "medium") return <Flag className="size-3" style={{ color: style.color }} />;
  return <Minus className="size-3 text-tertiary" />;
}

interface CanvasNodeProps {
  node: TBoardNode;
  workspaceSlug: string;
  isSelected: boolean;
  isSingleSelected: boolean;
  isEditing: boolean;
  isConnectorMode: boolean;
  renderStyle?: TBoardRenderStyle;
  linkedIssue?: IBoardLinkedIssue;
  embeddedBoard?: IBoardEmbeddedSnapshot;
  projectStates?: IBoardProjectStateOption[];
  onPointerDown: (e: React.PointerEvent, node: TBoardNode) => void;
  onStartEdit: (nodeId: string) => void;
  onEndEdit: () => void;
  onChangeText: (nodeId: string, text: string) => void;
  onChangeSublabel?: (nodeId: string, sublabel: string) => void;
  onResizePointerDown: (e: React.PointerEvent, node: TBoardNode, handle: TResizeHandle) => void;
  onAnchorPointerDown: (e: React.PointerEvent, node: TBoardNode, side: TAnchorSide) => void;
  onQuickUpdateIssue: (issueId: string, patch: { state_id?: string; priority?: string }) => Promise<void>;
  onToggleLockEmbed?: (nodeId: string, nextLocked: boolean, startDrawing?: boolean) => void;
  onRefreshEmbed?: (sourceBoardId: string) => void;
  onUnpackEmbed?: (node: IEmbedNode) => void;
  onOpenEmbeddedBoard?: (sourceBoardId: string) => void;
}

const RESIZE_HANDLES: { handle: TResizeHandle; className: string; cursor: string }[] = [
  { handle: "nw", className: "-left-1.5 -top-1.5", cursor: "nwse-resize" },
  { handle: "n", className: "left-1/2 -top-1.5 -translate-x-1/2", cursor: "ns-resize" },
  { handle: "ne", className: "-right-1.5 -top-1.5", cursor: "nesw-resize" },
  { handle: "e", className: "-right-1.5 top-1/2 -translate-y-1/2", cursor: "ew-resize" },
  { handle: "se", className: "-bottom-1.5 -right-1.5", cursor: "nwse-resize" },
  { handle: "s", className: "bottom-[-6px] left-1/2 -translate-x-1/2", cursor: "ns-resize" },
  { handle: "sw", className: "-bottom-1.5 -left-1.5", cursor: "nesw-resize" },
  { handle: "w", className: "-left-1.5 top-1/2 -translate-y-1/2", cursor: "ew-resize" },
];

const ANCHOR_SIDES: { side: TAnchorSide; className: string }[] = [
  { side: "top", className: "left-1/2 -top-2.5 -translate-x-1/2" },
  { side: "right", className: "-right-2.5 top-1/2 -translate-y-1/2" },
  { side: "bottom", className: "-bottom-2.5 left-1/2 -translate-x-1/2" },
  { side: "left", className: "-left-2.5 top-1/2 -translate-y-1/2" },
];

export function CanvasNode({
  node,
  workspaceSlug,
  isSelected,
  isSingleSelected,
  isEditing,
  isConnectorMode,
  renderStyle = "clean",
  linkedIssue,
  embeddedBoard,
  projectStates,
  onPointerDown,
  onStartEdit,
  onEndEdit,
  onChangeText,
  onChangeSublabel,
  onResizePointerDown,
  onAnchorPointerDown,
  onQuickUpdateIssue,
  onToggleLockEmbed,
  onRefreshEmbed,
  onUnpackEmbed,
  onOpenEmbeddedBoard,
}: CanvasNodeProps) {
  const textRef = useRef<HTMLTextAreaElement | null>(null);
  const [stateDropdownOpen, setStateDropdownOpen] = useState(false);

  useEffect(() => {
    if (isEditing && textRef.current) {
      textRef.current.focus();
      textRef.current.select();
    }
  }, [isEditing]);

  useEffect(() => {
    if (!isSelected) setStateDropdownOpen(false);
  }, [isSelected]);

  const zIndex = node.type === "frame" || node.type === "embed" ? Math.min(0, node.zIndex ?? 0) : (node.zIndex ?? 2);
  const showAnchors =
    (isSelected || isConnectorMode) && node.type !== "draw" && !(node.type === "embed" && node.locked);
  const isSketch = renderStyle === "sketch";

  const renderContent = () => {
    if (node.type === "embed") {
      const displayTitle = embeddedBoard?.name || node.title || "Embedded Architecture Diagram";
      return (
        <>
          {/* Interactive floating header bar above the embedded diagram (stays clickable even when locked for markup!) */}
          <div
            role="presentation"
            onPointerDown={(e) => {
              if (!node.locked) onPointerDown(e, node);
              else e.stopPropagation();
            }}
            className="pointer-events-auto absolute -top-9 right-0 left-0 flex items-center justify-between gap-2 select-none"
          >
            <div className="shadow-xs inline-flex min-w-0 items-center gap-1.5 rounded-lg border border-subtle bg-surface-1/95 px-2 py-1 text-[11px] font-semibold text-primary backdrop-blur-xs">
              <Layers className="size-3.5 shrink-0 text-accent-primary" />
              <span className="max-w-[220px] truncate">{displayTitle}</span>
              <span className="rounded bg-accent-subtle px-1.5 py-0.5 text-[9px] font-bold text-accent-primary">
                Live Embed
              </span>
              {node.locked && (
                <span className="rounded bg-warning-subtle px-1.5 py-0.5 text-[9px] font-semibold text-warning-primary">
                  Markup Ready
                </span>
              )}
            </div>

            <div className="shadow-xs inline-flex items-center gap-0.5 rounded-lg border border-subtle bg-surface-1/95 p-0.5 backdrop-blur-xs">
              <button
                type="button"
                title={
                  node.locked
                    ? "Unlock embed to move or resize it"
                    : "Pin & lock embed as background so you can write with pen / drop stickies on top"
                }
                onClick={(e) => {
                  e.stopPropagation();
                  onToggleLockEmbed?.(node.id, !node.locked, !node.locked);
                }}
                className={cn(
                  "inline-flex h-6 items-center gap-1 rounded px-1.5 text-[10px] font-medium transition-colors",
                  node.locked
                    ? "bg-warning-subtle text-warning-primary hover:opacity-90"
                    : "text-secondary hover:bg-surface-2 hover:text-primary"
                )}
              >
                {node.locked ? <Unlock className="size-3" /> : <PenTool className="size-3" />}
                <span>{node.locked ? "Unlock" : "Write on Top"}</span>
              </button>
              <button
                type="button"
                title="Refresh live diagram from source"
                onClick={(e) => {
                  e.stopPropagation();
                  onRefreshEmbed?.(node.sourceBoardId);
                }}
                className="flex size-6 items-center justify-center rounded text-secondary hover:bg-surface-2 hover:text-primary"
              >
                <RefreshCw className="size-3" />
              </button>
              <button
                type="button"
                title="Unpack editable copy onto this canvas"
                onClick={(e) => {
                  e.stopPropagation();
                  onUnpackEmbed?.(node);
                }}
                className="flex size-6 items-center justify-center rounded text-secondary hover:bg-surface-2 hover:text-primary"
              >
                <CopyPlus className="size-3" />
              </button>
              <button
                type="button"
                title="Open source architecture board"
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenEmbeddedBoard?.(node.sourceBoardId);
                }}
                className="flex size-6 items-center justify-center rounded text-secondary hover:bg-surface-2 hover:text-accent-primary"
              >
                <ExternalLink className="size-3" />
              </button>
            </div>
          </div>

          {/* Embedded live architecture canvas body (pointer-events pass through when locked so pen/stickies go right over it!) */}
          <div
            className={cn(
              "shadow-sm h-full w-full overflow-hidden rounded-2xl border-[1.5px] bg-[#FAFBFD] transition-shadow",
              node.locked ? "pointer-events-none border-dashed border-accent-strong/50" : "border-subtle"
            )}
          >
            {embeddedBoard ? (
              <EmbeddedDiagramPreview snapshot={embeddedBoard} />
            ) : (
              <div className="text-xs flex h-full w-full items-center justify-center text-tertiary">
                Referenced diagram unavailable or deleted.
              </div>
            )}
          </div>
        </>
      );
    }

    if (node.type === "frame") {
      const borderColor = isSelected ? "#3B82F6" : node.stroke || "#CBD5E1";
      const borderStyle = node.strokeStyle === "dashed" ? "dashed" : node.strokeStyle === "dotted" ? "dotted" : "solid";
      return (
        <>
          {/* Floating title tab above the frame / cloud group */}
          <div
            className="text-xs absolute -top-7 left-0 flex items-center gap-1.5 rounded-t-md px-1 py-0.5 font-semibold text-secondary select-none"
            style={isSketch ? { fontFamily: SKETCH_FONT, fontSize: 14 } : undefined}
            onDoubleClick={(e) => {
              e.stopPropagation();
              if (!node.locked) onStartEdit(node.id);
            }}
          >
            {isEditing ? (
              <input
                type="text"
                value={node.title}
                onMouseDown={(e) => e.stopPropagation()}
                onChange={(e) => onChangeText(node.id, e.target.value)}
                onBlur={onEndEdit}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === "Escape") onEndEdit();
                }}
                className="text-xs shadow-xs h-6 rounded border border-accent-strong bg-white px-2 font-semibold text-[#1E293B] focus:outline-none"
              />
            ) : (
              <div className="flex items-center gap-1.5">
                {node.badge && (
                  <span
                    className="rounded px-1.5 py-0.5 text-[9px] font-bold tracking-wide text-white uppercase"
                    style={{ backgroundColor: node.stroke || "#3B82F6" }}
                  >
                    {node.badge}
                  </span>
                )}
                <span>{node.title || "Frame"}</span>
              </div>
            )}
          </div>
          {isSketch ? (
            <div className="relative h-full w-full" style={{ opacity: node.opacity ?? 1 }}>
              <svg
                width={node.width}
                height={node.height}
                viewBox={`0 0 ${node.width} ${node.height}`}
                className="pointer-events-none absolute inset-0 overflow-visible"
              >
                <path
                  d={buildSketchRectPath(node.id, node.width, node.height, 14, 0)}
                  fill={node.fill || "rgba(255,255,255,0.75)"}
                  stroke={borderColor}
                  strokeWidth={1.8}
                  strokeDasharray={borderStyle === "dashed" ? "8 6" : undefined}
                />
                <path
                  d={buildSketchRectPath(node.id, node.width, node.height, 14, 1)}
                  fill="none"
                  stroke={borderColor}
                  strokeOpacity={0.55}
                  strokeWidth={1.2}
                  strokeDasharray={borderStyle === "dashed" ? "8 6" : undefined}
                />
              </svg>
            </div>
          ) : (
            <div
              className="h-full w-full rounded-xl border-[1.5px] transition-shadow"
              style={{
                backgroundColor: node.fill || "rgba(255,255,255,0.75)",
                borderColor,
                borderStyle,
                opacity: node.opacity ?? 1,
              }}
            />
          )}
        </>
      );
    }

    if (node.type === "arch") {
      const spec = getArchIconSpec(node.iconKey);
      const accent = node.accentColor || node.stroke || spec.accent;
      const compact = node.height < 68 || node.width < 155;
      return (
        <div
          className={cn(
            "relative flex h-full w-full items-center gap-2.5 overflow-hidden px-3 py-2 select-none",
            !isSketch && "shadow-sm rounded-xl border bg-white"
          )}
          style={{
            backgroundColor: isSketch ? "transparent" : node.fill || "#FFFFFF",
            borderColor: isSketch ? "transparent" : isSelected ? "#3B82F6" : `${accent}55`,
            opacity: node.opacity ?? 1,
            fontFamily: isSketch ? SKETCH_FONT : undefined,
          }}
        >
          {isSketch && (
            <svg
              width={node.width}
              height={node.height}
              viewBox={`0 0 ${node.width} ${node.height}`}
              className="pointer-events-none absolute inset-0 overflow-visible"
            >
              <path
                d={buildSketchRectPath(node.id, node.width, node.height, 12, 0)}
                fill={node.fill || "#FFFFFF"}
                stroke={isSelected ? "#3B82F6" : accent}
                strokeWidth={2}
              />
              <path
                d={buildSketchRectPath(node.id, node.width, node.height, 12, 1)}
                fill="none"
                stroke={isSelected ? "#3B82F6" : accent}
                strokeOpacity={0.5}
                strokeWidth={1.25}
              />
            </svg>
          )}
          {!isSketch && (
            <span className="pointer-events-none absolute inset-y-0 left-0 w-1" style={{ backgroundColor: accent }} />
          )}
          <div
            className={cn(
              "relative z-10 flex shrink-0 items-center justify-center rounded-lg border",
              compact ? "size-8" : "size-10"
            )}
            style={{
              backgroundColor: spec.bg,
              borderColor: `${accent}33`,
            }}
          >
            <ArchServiceIcon iconKey={node.iconKey} className={compact ? "size-4" : "size-5"} color={accent} />
          </div>

          <div className="relative z-10 flex min-w-0 flex-1 flex-col justify-center">
            {isEditing ? (
              <div role="presentation" className="flex flex-col gap-1" onMouseDown={(e) => e.stopPropagation()}>
                <input
                  type="text"
                  value={node.label}
                  onChange={(e) => onChangeText(node.id, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === "Escape") onEndEdit();
                  }}
                  placeholder="Service name"
                  className="text-xs h-5 w-full rounded border border-accent-strong bg-white px-1 font-semibold text-[#0F172A] focus:outline-none"
                />
                <input
                  type="text"
                  value={node.sublabel || ""}
                  onChange={(e) => onChangeSublabel?.(node.id, e.target.value)}
                  onBlur={onEndEdit}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === "Escape") onEndEdit();
                  }}
                  placeholder="Subtitle (e.g. REST / SQL)"
                  className="h-4 w-full rounded border border-subtle bg-white px-1 text-[10px] text-[#475569] focus:outline-none"
                />
              </div>
            ) : (
              <>
                <div className="flex items-center gap-1.5">
                  <span
                    className={cn("truncate font-semibold text-[#0F172A]", compact ? "text-[11px]" : "text-xs")}
                    style={isSketch ? { fontSize: compact ? 13 : 14 } : undefined}
                  >
                    {node.label || spec.label}
                  </span>
                  {!compact && (
                    <span
                      className="ml-auto shrink-0 rounded px-1 py-0.5 text-[9px] font-bold uppercase"
                      style={{ backgroundColor: spec.bg, color: accent }}
                    >
                      {node.badge || node.provider}
                    </span>
                  )}
                </div>
                {(node.sublabel || spec.sublabel) && (
                  <span className="truncate text-[10px] text-[#64748B]">{node.sublabel ?? spec.sublabel}</span>
                )}
              </>
            )}
          </div>
        </div>
      );
    }

    if (node.type === "sticky") {
      return (
        <div
          className="relative flex h-full w-full flex-col rounded-md p-3.5 shadow-[0_6px_18px_rgba(15,23,42,0.12),0_1px_3px_rgba(15,23,42,0.08)]"
          style={{
            backgroundColor: node.fill || "#FEF08A",
            opacity: node.opacity ?? 1,
          }}
        >
          {/* Subtle bottom-right sticky note curl highlight */}
          <div
            className="pointer-events-none absolute right-0 bottom-0 size-5 rounded-tl-md"
            style={{
              background: "linear-gradient(135deg, rgba(0,0,0,0.06) 50%, rgba(255,255,255,0.28) 50%)",
            }}
          />
          {isEditing ? (
            <textarea
              ref={textRef}
              value={node.text}
              onMouseDown={(e) => e.stopPropagation()}
              onChange={(e) => onChangeText(node.id, e.target.value)}
              onBlur={onEndEdit}
              onKeyDown={(e) => {
                if (e.key === "Escape") onEndEdit();
              }}
              placeholder="Write a note..."
              className="h-full w-full resize-none bg-transparent text-[#0F172A] placeholder:text-[#475569]/60 focus:outline-none"
              style={{
                fontSize: node.fontSize ?? 14,
                fontWeight: node.fontWeight === "bold" ? 700 : node.fontWeight === "semibold" ? 600 : 500,
                textAlign: node.textAlign ?? "left",
                lineHeight: 1.45,
              }}
            />
          ) : (
            <div
              className="h-full w-full overflow-hidden break-words whitespace-pre-wrap text-[#0F172A] select-none"
              style={{
                fontSize: node.fontSize ?? 14,
                fontWeight: node.fontWeight === "bold" ? 700 : node.fontWeight === "semibold" ? 600 : 500,
                textAlign: node.textAlign ?? "left",
                lineHeight: 1.45,
              }}
            >
              {node.text || <span className="text-[#475569]/60">Double-click to type...</span>}
            </div>
          )}
        </div>
      );
    }

    if (node.type === "shape") {
      return (
        <div className="relative flex h-full w-full items-center justify-center" style={{ opacity: node.opacity ?? 1 }}>
          <ShapeSvg
            shapeKind={node.shapeKind}
            width={node.width}
            height={node.height}
            fill={node.fill || "#FFFFFF"}
            stroke={node.stroke || "#3B82F6"}
            strokeWidth={node.strokeWidth ?? 2}
            strokeStyle={node.strokeStyle ?? "solid"}
          />
          <div className="relative z-10 flex h-full w-full items-center justify-center overflow-hidden px-4 py-2">
            {isEditing ? (
              <textarea
                ref={textRef}
                value={node.text}
                onMouseDown={(e) => e.stopPropagation()}
                onChange={(e) => onChangeText(node.id, e.target.value)}
                onBlur={onEndEdit}
                onKeyDown={(e) => {
                  if (e.key === "Escape") onEndEdit();
                }}
                className="max-h-full w-full resize-none bg-transparent text-center text-[#0F172A] focus:outline-none"
                style={{
                  fontSize: node.fontSize ?? 14,
                  fontWeight: node.fontWeight === "bold" ? 700 : node.fontWeight === "semibold" ? 600 : 500,
                  textAlign: node.textAlign ?? "center",
                }}
              />
            ) : (
              <div
                className="w-full overflow-hidden break-words whitespace-pre-wrap text-[#0F172A] select-none"
                style={{
                  fontSize: node.fontSize ?? 14,
                  fontWeight: node.fontWeight === "bold" ? 700 : node.fontWeight === "semibold" ? 600 : 500,
                  textAlign: node.textAlign ?? "center",
                }}
              >
                {node.text}
              </div>
            )}
          </div>
        </div>
      );
    }

    if (node.type === "text") {
      return (
        <div className="flex h-full w-full items-start overflow-hidden p-1" style={{ opacity: node.opacity ?? 1 }}>
          {isEditing ? (
            <textarea
              ref={textRef}
              value={node.text}
              onMouseDown={(e) => e.stopPropagation()}
              onChange={(e) => onChangeText(node.id, e.target.value)}
              onBlur={onEndEdit}
              onKeyDown={(e) => {
                if (e.key === "Escape") onEndEdit();
              }}
              placeholder="Type text..."
              className="h-full w-full resize-none bg-transparent text-primary focus:outline-none"
              style={{
                fontSize: node.fontSize ?? 20,
                fontWeight: node.fontWeight === "bold" ? 700 : node.fontWeight === "semibold" ? 600 : 500,
                textAlign: node.textAlign ?? "left",
                color: node.textColor || undefined,
                lineHeight: 1.3,
              }}
            />
          ) : (
            <div
              className="h-full w-full break-words whitespace-pre-wrap text-primary select-none"
              style={{
                fontSize: node.fontSize ?? 20,
                fontWeight: node.fontWeight === "bold" ? 700 : node.fontWeight === "semibold" ? 600 : 500,
                textAlign: node.textAlign ?? "left",
                color: node.textColor || undefined,
                lineHeight: 1.3,
              }}
            >
              {node.text || <span className="text-tertiary">Text</span>}
            </div>
          )}
        </div>
      );
    }

    if (node.type === "draw") {
      const isHighlighter = node.penStyle === "highlighter";
      const variablePath = !isHighlighter ? buildVariableWidthStrokePath(node.points, node.strokeWidth || 3) : null;
      return (
        <svg
          width={Math.max(1, node.width)}
          height={Math.max(1, node.height)}
          className="overflow-visible"
          style={{
            opacity: isHighlighter ? 0.36 : (node.opacity ?? 1),
            mixBlendMode: isHighlighter ? "multiply" : undefined,
          }}
        >
          {variablePath ? (
            <path d={variablePath} fill={node.stroke || "#1E293B"} />
          ) : (
            <path
              d={buildFreehandPath(node.points)}
              fill="none"
              stroke={node.stroke || "#1E293B"}
              strokeWidth={node.strokeWidth || 3}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          )}
        </svg>
      );
    }

    // Live Plane Work Item / Ticket Card (inspired by ClickUp + Miro whiteboard cards)
    const issue = linkedIssue;
    const identifier = issue?.identifier || node.snapshot?.identifier || "WORK ITEM";
    const projectName = issue?.project_name || node.snapshot?.project_name || "Plane Project";
    const title = issue?.name || node.snapshot?.name || "Linked work item";
    const stateName = issue?.state_name || node.snapshot?.state_name || "Backlog";
    const stateColor = issue?.state_color || node.snapshot?.state_color || "#64748B";
    const priority = issue?.priority || node.snapshot?.priority || "none";
    const priorityMeta = PRIORITY_STYLES[priority] ?? PRIORITY_STYLES.none;
    const projectId = issue?.project_id || node.projectId;
    const states = projectStates ?? [];

    const isCompact = node.height < 118 || node.width < 240;
    const isNarrow = node.width < 220;

    return (
      <div
        className={cn(
          "flex h-full w-full flex-col justify-between rounded-xl border border-subtle bg-surface-1 shadow-[0_8px_24px_rgba(15,23,42,0.08),0_1px_3px_rgba(15,23,42,0.06)]",
          isCompact ? "p-2.5" : "p-3.5",
          stateDropdownOpen ? "overflow-visible" : "overflow-hidden"
        )}
      >
        {/* Top breadcrumb & open link */}
        <div className="min-h-0 flex-1 overflow-hidden">
          <div className={cn("flex items-center justify-between gap-1.5", isCompact ? "mb-1" : "mb-1.5")}>
            <div className="flex min-w-0 items-center gap-1 text-[11px] font-medium text-secondary">
              <Ticket className="size-3.5 flex-shrink-0 text-accent-primary" />
              {!isNarrow && (
                <>
                  <span className="truncate">{projectName}</span>
                  <span className="text-tertiary">/</span>
                </>
              )}
              <span className="flex-shrink-0 font-semibold text-primary">{identifier}</span>
            </div>
            <a
              href={`/${workspaceSlug}/projects/${projectId}/issues/${node.issueId}`}
              target="_blank"
              rel="noreferrer"
              title="Open work item in Plane"
              onMouseDown={(e) => e.stopPropagation()}
              className="flex-shrink-0 rounded p-0.5 text-tertiary transition-colors hover:bg-surface-2 hover:text-accent-primary"
            >
              <ExternalLink className="size-3.5" />
            </a>
          </div>

          {/* Ticket title */}
          <h4
            className={cn(
              "leading-snug font-semibold text-primary select-none",
              isCompact ? "line-clamp-1 text-[13px]" : "line-clamp-2 text-[14px]"
            )}
          >
            {title}
          </h4>
        </div>

        {/* Bottom metadata bar: live state pill, priority, date, assignees */}
        <div
          className={cn(
            "flex flex-shrink-0 items-center justify-between gap-1.5",
            isCompact ? "mt-1.5" : "mt-2.5 pt-1"
          )}
        >
          <div className="flex min-w-0 items-center gap-1.5">
            {/* Clickable live state switcher */}
            <div className="relative min-w-0">
              <button
                type="button"
                onMouseDown={(e) => e.stopPropagation()}
                onClick={(e) => {
                  e.stopPropagation();
                  if (states.length > 0) setStateDropdownOpen((v) => !v);
                }}
                className={cn(
                  "inline-flex max-w-full items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-semibold tracking-wide uppercase transition-opacity",
                  states.length > 0 ? "cursor-pointer hover:opacity-85" : "cursor-default"
                )}
                style={{
                  backgroundColor: `${stateColor}22`,
                  color: stateColor,
                }}
              >
                <span className="size-1.5 flex-shrink-0 rounded-full" style={{ backgroundColor: stateColor }} />
                <span className="truncate">{stateName}</span>
                {states.length > 0 && <ChevronDown className="size-3 flex-shrink-0 opacity-75" />}
              </button>

              {stateDropdownOpen && states.length > 0 && (
                <div
                  role="menu"
                  onMouseDown={(e) => e.stopPropagation()}
                  className="shadow-xl absolute bottom-7 left-0 z-50 w-44 rounded-lg border border-subtle bg-surface-1 py-1"
                >
                  {states.map((st) => (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => {
                        setStateDropdownOpen(false);
                        void onQuickUpdateIssue(node.issueId, { state_id: st.id });
                      }}
                      className="text-xs flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-primary hover:bg-surface-2"
                    >
                      <span className="size-2.5 rounded-full" style={{ backgroundColor: st.color }} />
                      <span className="truncate">{st.name}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Priority */}
            <span
              className="inline-flex flex-shrink-0 items-center gap-1 text-[11px] font-medium text-secondary"
              title={`Priority: ${priorityMeta.label}`}
            >
              <PriorityIcon priority={priority} />
              {!isNarrow && <span className="capitalize">{priority === "none" ? "No priority" : priority}</span>}
            </span>
          </div>

          {!isCompact && (
            <div className="flex flex-shrink-0 items-center gap-1.5">
              {issue?.target_date && (
                <span className="inline-flex items-center gap-1 rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-medium text-secondary">
                  <Calendar className="size-2.5" />
                  {issue.target_date}
                </span>
              )}
              {issue?.assignees && issue.assignees.length > 0 && (
                <div className="flex -space-x-1.5">
                  {issue.assignees.slice(0, 3).map((assignee) => (
                    <span
                      key={assignee.id}
                      title={assignee.display_name}
                      className="border-surface-1 flex size-5 items-center justify-center rounded-full border bg-accent-primary text-[9px] font-bold text-on-color"
                    >
                      {(assignee.display_name || "?").slice(0, 1).toUpperCase()}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <div
      data-node-id={node.id}
      style={{
        position: "absolute",
        left: node.x,
        top: node.y,
        width: node.width,
        height: node.height,
        zIndex,
      }}
      onPointerDown={(e) => {
        if (node.type === "embed" && node.locked) return;
        onPointerDown(e, node);
      }}
      onDoubleClick={(e) => {
        e.stopPropagation();
        if (node.locked) return;
        if (
          node.type === "sticky" ||
          node.type === "shape" ||
          node.type === "text" ||
          node.type === "frame" ||
          node.type === "arch"
        ) {
          onStartEdit(node.id);
        }
      }}
      className={cn(
        "group/node",
        node.type === "embed" && node.locked
          ? "pointer-events-none"
          : node.locked
            ? "cursor-default"
            : isEditing
              ? "cursor-text"
              : "cursor-move"
      )}
    >
      {renderContent()}

      {/* Selection ring */}
      {isSelected && (
        <div
          className={cn(
            "pointer-events-none absolute -inset-[2px] rounded-[inherit] border-2",
            node.locked ? "border-dashed border-warning-strong" : "border-accent-strong"
          )}
        />
      )}

      {/* Lock badge */}
      {node.locked && isSelected && (
        <div className="shadow pointer-events-none absolute -top-2 -right-2 flex size-5 items-center justify-center rounded-full bg-warning-primary text-white">
          <Lock className="size-3" />
        </div>
      )}

      {/* Resize handles (only when single-selected and unlocked) */}
      {isSingleSelected && !node.locked && !isEditing && node.type !== "draw" && (
        <>
          {RESIZE_HANDLES.map(({ handle, className, cursor }) => (
            <div
              key={handle}
              role="presentation"
              onPointerDown={(e) => {
                e.stopPropagation();
                onResizePointerDown(e, node, handle);
              }}
              style={{ cursor }}
              className={cn(
                "shadow-xs absolute z-30 size-3 rounded-full border-2 border-accent-strong bg-white transition-transform hover:scale-125",
                className
              )}
            />
          ))}
        </>
      )}

      {/* Connector anchor dots (Miro-style drag-to-connect dots on hover or connector mode) */}
      {showAnchors && !isEditing && (
        <>
          {ANCHOR_SIDES.map(({ side, className }) => (
            <button
              key={side}
              type="button"
              title="Drag to connect arrow"
              onPointerDown={(e) => {
                e.stopPropagation();
                onAnchorPointerDown(e, node, side);
              }}
              className={cn(
                "shadow-sm absolute z-40 size-3.5 rounded-full border-2 border-white bg-accent-primary transition-all hover:scale-125",
                isConnectorMode ? "opacity-100" : "opacity-0 group-hover/node:opacity-100",
                className
              )}
            />
          ))}
        </>
      )}
    </div>
  );
}
