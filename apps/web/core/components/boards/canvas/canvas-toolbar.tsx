/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  ArrowUpToLine,
  Bold,
  Copy,
  Eraser,
  Frame,
  Hand,
  Highlighter,
  Lock,
  MousePointer2,
  Pencil,
  Redo2,
  Shapes,
  StickyNote,
  Ticket,
  Trash2,
  Type,
  Undo2,
  Unlock,
} from "lucide-react";
import { cn } from "@plane/utils";
import type {
  IBoardEdge,
  TBoardNode,
  TBoardTool,
  TConnectorCurve,
  TPenStyle,
  TShapeKind,
  TStrokeStyle,
  TTextAlign,
} from "../types";
import { SHAPE_FILL_COLORS, STICKY_COLORS, STROKE_COLORS } from "../types";
import { SHAPE_CATALOG, ShapePreviewIcon } from "./shape-renderer";

interface LeftToolDockProps {
  activeTool: TBoardTool;
  activeShapeKind: TShapeKind;
  activeStickyColor: string;
  activePenColor: string;
  activePenWidth: number;
  activePenStyle: TPenStyle;
  stylusAutoDraw: boolean;
  canUndo: boolean;
  canRedo: boolean;
  onSelectTool: (tool: TBoardTool) => void;
  onSelectShapeKind: (kind: TShapeKind) => void;
  onSelectStickyColor: (color: string) => void;
  onChangePenColor: (color: string) => void;
  onChangePenWidth: (width: number) => void;
  onChangePenStyle: (style: TPenStyle) => void;
  onToggleStylusAutoDraw: () => void;
  onOpenTicketModal: () => void;
  onUndo: () => void;
  onRedo: () => void;
}

export function LeftToolDock({
  activeTool,
  activeShapeKind,
  activeStickyColor,
  activePenColor,
  activePenWidth,
  activePenStyle,
  stylusAutoDraw,
  canUndo,
  canRedo,
  onSelectTool,
  onSelectShapeKind,
  onSelectStickyColor,
  onChangePenColor,
  onChangePenWidth,
  onChangePenStyle,
  onToggleStylusAutoDraw,
  onOpenTicketModal,
  onUndo,
  onRedo,
}: LeftToolDockProps) {
  const [openDrawer, setOpenDrawer] = useState<"sticky" | "shape" | "draw" | null>(null);

  const tools: {
    id: TBoardTool;
    label: string;
    shortcut: string;
    icon: React.ReactNode;
    hasDrawer?: "sticky" | "shape" | "draw";
    onClick?: () => void;
  }[] = [
    { id: "select", label: "Select", shortcut: "V", icon: <MousePointer2 className="size-[18px]" /> },
    { id: "hand", label: "Pan canvas", shortcut: "H", icon: <Hand className="size-[18px]" /> },
    {
      id: "sticky",
      label: "Sticky note",
      shortcut: "N",
      icon: <StickyNote className="size-[18px]" />,
      hasDrawer: "sticky",
    },
    {
      id: "shape",
      label: "Shapes",
      shortcut: "S",
      icon: <Shapes className="size-[18px]" />,
      hasDrawer: "shape",
    },
    { id: "text", label: "Text", shortcut: "T", icon: <Type className="size-[18px]" /> },
    { id: "connector", label: "Connector arrow", shortcut: "L", icon: <ArrowUpRight className="size-[18px]" /> },
    { id: "frame", label: "Frame", shortcut: "F", icon: <Frame className="size-[18px]" /> },
    {
      id: "draw",
      label: activePenStyle === "highlighter" ? "Highlighter" : "Pen (Apple Pencil / Stylus)",
      shortcut: "P",
      icon:
        activePenStyle === "highlighter" ? <Highlighter className="size-[18px]" /> : <Pencil className="size-[18px]" />,
      hasDrawer: "draw",
    },
    { id: "eraser", label: "Stroke eraser", shortcut: "E", icon: <Eraser className="size-[18px]" /> },
    {
      id: "ticket",
      label: "Add / Link Plane Ticket",
      shortcut: "I",
      icon: <Ticket className="size-[18px]" />,
      onClick: () => {
        setOpenDrawer(null);
        onOpenTicketModal();
      },
    },
  ];

  return (
    <div
      role="toolbar"
      aria-label="Board tools"
      className="pointer-events-auto absolute top-1/2 left-3.5 z-30 flex -translate-y-1/2 flex-col gap-2.5"
      onMouseDown={(e) => e.stopPropagation()}
    >
      {/* Main Miro-style floating vertical tool dock */}
      <div className="relative flex flex-col items-center gap-1 rounded-2xl border border-subtle bg-surface-1/95 p-1.5 shadow-[0_8px_28px_rgba(15,23,42,0.12)] backdrop-blur-sm">
        {tools.map((tool) => {
          const isActive = activeTool === tool.id;
          return (
            <button
              key={tool.id}
              type="button"
              title={`${tool.label} (${tool.shortcut})`}
              onClick={() => {
                if (tool.onClick) {
                  tool.onClick();
                  return;
                }
                onSelectTool(tool.id);
                if (tool.hasDrawer) {
                  setOpenDrawer((prev) => (prev === tool.hasDrawer ? null : tool.hasDrawer!));
                } else {
                  setOpenDrawer(null);
                }
              }}
              className={cn(
                "relative flex size-10 items-center justify-center rounded-xl transition-all",
                isActive
                  ? "bg-blue-600 shadow-xs text-white"
                  : tool.id === "ticket"
                    ? "text-blue-600 hover:bg-blue-50 dark:text-blue-400 dark:hover:bg-blue-950/50"
                    : "text-secondary hover:bg-surface-2 hover:text-primary"
              )}
            >
              {tool.icon}
              {tool.id === "sticky" && (
                <span
                  className="absolute right-1.5 bottom-1.5 size-2 rounded-full border border-black/15"
                  style={{ backgroundColor: activeStickyColor }}
                />
              )}
            </button>
          );
        })}

        {/* Sticky color flyout */}
        {openDrawer === "sticky" && (
          <div className="shadow-xl absolute top-16 left-14 w-44 rounded-xl border border-subtle bg-surface-1 p-3">
            <p className="mb-2 text-[11px] font-semibold text-secondary">Sticky note color</p>
            <div className="grid grid-cols-4 gap-2">
              {STICKY_COLORS.map((c) => (
                <button
                  key={c.fill}
                  type="button"
                  title={c.name}
                  onClick={() => {
                    onSelectStickyColor(c.fill);
                    onSelectTool("sticky");
                    setOpenDrawer(null);
                  }}
                  className={cn(
                    "shadow-xs size-8 rounded-md border border-black/10 transition-transform hover:scale-110",
                    activeStickyColor === c.fill && "ring-blue-500 ring-2 ring-offset-1"
                  )}
                  style={{ backgroundColor: c.fill }}
                />
              ))}
            </div>
            <p className="mt-2 text-[10px] text-tertiary">Click anywhere on canvas to drop</p>
          </div>
        )}

        {/* Miro-style Shapes flyout drawer */}
        {openDrawer === "shape" && (
          <div className="shadow-xl absolute top-20 left-14 w-56 rounded-xl border border-subtle bg-surface-1 p-3">
            {(["Basic", "Flowchart"] as const).map((group) => (
              <div key={group} className="mb-2.5 last:mb-0">
                <p className="mb-1.5 text-[11px] font-semibold text-secondary">{group} shapes</p>
                <div className="grid grid-cols-4 gap-1.5">
                  {SHAPE_CATALOG.filter((s) => s.group === group).map((s) => (
                    <button
                      key={s.kind}
                      type="button"
                      title={s.label}
                      onClick={() => {
                        onSelectShapeKind(s.kind);
                        onSelectTool("shape");
                        setOpenDrawer(null);
                      }}
                      className={cn(
                        "flex size-11 items-center justify-center rounded-lg border transition-colors",
                        activeShapeKind === s.kind
                          ? "border-blue-500 bg-blue-50 text-blue-600 dark:bg-blue-950/40 dark:text-blue-400"
                          : "border-transparent text-secondary hover:bg-surface-2 hover:text-primary"
                      )}
                    >
                      <ShapePreviewIcon kind={s.kind} />
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Pen / Highlighter / Stylus flyout */}
        {openDrawer === "draw" && (
          <div className="shadow-xl absolute bottom-8 left-14 w-56 rounded-xl border border-subtle bg-surface-1 p-3">
            <p className="mb-1.5 text-[11px] font-semibold text-secondary">Ink mode</p>
            <div className="mb-3 grid grid-cols-3 gap-1">
              <button
                type="button"
                onClick={() => {
                  onChangePenStyle("pen");
                  onSelectTool("draw");
                }}
                className={cn(
                  "flex flex-col items-center gap-0.5 rounded-lg border py-1.5 text-[10px] font-medium",
                  activeTool === "draw" && activePenStyle === "pen"
                    ? "border-blue-500 bg-blue-50 text-blue-600 dark:bg-blue-950/40 dark:text-blue-400"
                    : "border-subtle text-secondary hover:bg-surface-2"
                )}
              >
                <Pencil className="size-3.5" />
                Pen
              </button>
              <button
                type="button"
                onClick={() => {
                  onChangePenStyle("highlighter");
                  onChangePenWidth(16);
                  onSelectTool("draw");
                }}
                className={cn(
                  "flex flex-col items-center gap-0.5 rounded-lg border py-1.5 text-[10px] font-medium",
                  activeTool === "draw" && activePenStyle === "highlighter"
                    ? "border-blue-500 bg-blue-50 text-blue-600 dark:bg-blue-950/40 dark:text-blue-400"
                    : "border-subtle text-secondary hover:bg-surface-2"
                )}
              >
                <Highlighter className="size-3.5" />
                Marker
              </button>
              <button
                type="button"
                onClick={() => {
                  onSelectTool("eraser");
                  setOpenDrawer(null);
                }}
                className={cn(
                  "flex flex-col items-center gap-0.5 rounded-lg border py-1.5 text-[10px] font-medium",
                  activeTool === "eraser"
                    ? "border-blue-500 bg-blue-50 text-blue-600 dark:bg-blue-950/40 dark:text-blue-400"
                    : "border-subtle text-secondary hover:bg-surface-2"
                )}
              >
                <Eraser className="size-3.5" />
                Eraser
              </button>
            </div>

            <p className="mb-1.5 text-[11px] font-semibold text-secondary">Ink color</p>
            <div className="mb-3 grid grid-cols-4 gap-1.5">
              {STROKE_COLORS.map((color) => (
                <button
                  key={color}
                  type="button"
                  onClick={() => {
                    onChangePenColor(color);
                    onSelectTool("draw");
                  }}
                  className={cn(
                    "size-7 rounded-full border border-black/10 transition-transform hover:scale-110",
                    activePenColor === color && "ring-blue-500 ring-2 ring-offset-1"
                  )}
                  style={{ backgroundColor: color }}
                />
              ))}
            </div>

            <p className="mb-1.5 text-[11px] font-semibold text-secondary">Stroke size</p>
            <div className="mb-3 flex items-center gap-1.5">
              {[2, 4, 7, 16].map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => {
                    onChangePenWidth(w);
                    onSelectTool("draw");
                  }}
                  className={cn(
                    "flex h-8 flex-1 items-center justify-center rounded-lg border",
                    activePenWidth === w
                      ? "border-blue-500 bg-blue-50 dark:bg-blue-950/40"
                      : "border-subtle hover:bg-surface-2"
                  )}
                >
                  <span
                    className="rounded-full bg-current"
                    style={{ width: Math.min(18, Math.max(8, w + 6)), height: Math.min(12, w) }}
                  />
                </button>
              ))}
            </div>

            <label className="flex cursor-pointer items-center justify-between gap-2 border-t border-subtle pt-2 text-[11px] text-secondary">
              <span>Apple Pencil auto-write</span>
              <input
                type="checkbox"
                checked={stylusAutoDraw}
                onChange={onToggleStylusAutoDraw}
                className="accent-blue-600 size-3.5"
              />
            </label>
          </div>
        )}
      </div>

      {/* Separated Undo / Redo pill (matching Miro Mobbin ref) */}
      <div className="flex flex-col items-center gap-1 rounded-2xl border border-subtle bg-surface-1/95 p-1.5 shadow-[0_8px_28px_rgba(15,23,42,0.12)] backdrop-blur-sm">
        <button
          type="button"
          title="Undo (Cmd+Z)"
          disabled={!canUndo}
          onClick={onUndo}
          className="flex size-9 items-center justify-center rounded-xl text-secondary transition-colors hover:bg-surface-2 hover:text-primary disabled:opacity-35"
        >
          <Undo2 className="size-4" />
        </button>
        <button
          type="button"
          title="Redo (Cmd+Shift+Z)"
          disabled={!canRedo}
          onClick={onRedo}
          className="flex size-9 items-center justify-center rounded-xl text-secondary transition-colors hover:bg-surface-2 hover:text-primary disabled:opacity-35"
        >
          <Redo2 className="size-4" />
        </button>
      </div>
    </div>
  );
}

interface SelectionFormattingBarProps {
  selectedNodes: TBoardNode[];
  selectedEdge: IBoardEdge | null;
  onUpdateNodes: (patch: Partial<TBoardNode>) => void;
  onUpdateEdge: (edgeId: string, patch: Partial<IBoardEdge>) => void;
  onBringForward: () => void;
  onSendBackward: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  onConvertToTicket: (node: TBoardNode) => void;
}

export function SelectionFormattingBar({
  selectedNodes,
  selectedEdge,
  onUpdateNodes,
  onUpdateEdge,
  onBringForward,
  onSendBackward,
  onDuplicate,
  onDelete,
  onConvertToTicket,
}: SelectionFormattingBarProps) {
  const [openMenu, setOpenMenu] = useState<"fill" | "stroke" | null>(null);

  if (selectedNodes.length === 0 && !selectedEdge) return null;

  // Edge formatting bar
  if (selectedEdge && selectedNodes.length === 0) {
    return (
      <div
        role="toolbar"
        aria-label="Connector formatting"
        onMouseDown={(e) => e.stopPropagation()}
        className="pointer-events-auto absolute top-16 left-1/2 z-30 flex -translate-x-1/2 items-center gap-1.5 rounded-xl border border-subtle bg-surface-1/95 px-2.5 py-1.5 shadow-[0_8px_28px_rgba(15,23,42,0.14)] backdrop-blur-sm"
      >
        {/* Color dots */}
        <div className="flex items-center gap-1 pr-1">
          {STROKE_COLORS.slice(0, 6).map((color) => (
            <button
              key={color}
              type="button"
              onClick={() => onUpdateEdge(selectedEdge.id, { color })}
              className={cn(
                "size-5 rounded-full border border-black/10 transition-transform hover:scale-110",
                selectedEdge.color === color && "ring-blue-500 ring-2 ring-offset-1"
              )}
              style={{ backgroundColor: color }}
            />
          ))}
        </div>

        <div className="bg-subtle h-5 w-px" />

        {/* Curve type */}
        {(["curved", "straight", "elbow"] as TConnectorCurve[]).map((curve) => (
          <button
            key={curve}
            type="button"
            onClick={() => onUpdateEdge(selectedEdge.id, { curve })}
            className={cn(
              "rounded-md px-2 py-1 text-[11px] font-medium capitalize",
              selectedEdge.curve === curve ? "bg-blue-600 text-white" : "text-secondary hover:bg-surface-2"
            )}
          >
            {curve}
          </button>
        ))}

        <div className="bg-subtle h-5 w-px" />

        {/* Stroke style */}
        {(["solid", "dashed", "dotted"] as TStrokeStyle[]).map((style) => (
          <button
            key={style}
            type="button"
            onClick={() => onUpdateEdge(selectedEdge.id, { strokeStyle: style })}
            className={cn(
              "rounded-md px-2 py-1 text-[11px] font-medium capitalize",
              selectedEdge.strokeStyle === style ? "bg-surface-2 text-primary" : "text-tertiary hover:bg-surface-2"
            )}
          >
            {style}
          </button>
        ))}

        <div className="bg-subtle h-5 w-px" />

        <button
          type="button"
          title="Toggle arrowhead"
          onClick={() => onUpdateEdge(selectedEdge.id, { endArrow: !selectedEdge.endArrow })}
          className={cn(
            "rounded-md p-1.5",
            selectedEdge.endArrow ? "bg-blue-50 text-blue-600 dark:bg-blue-950/50" : "text-secondary hover:bg-surface-2"
          )}
        >
          <ArrowRight className="size-3.5" />
        </button>

        <button
          type="button"
          title="Delete connector"
          onClick={onDelete}
          className="rounded-md p-1.5 text-danger-primary hover:bg-danger-subtle"
        >
          <Trash2 className="size-3.5" />
        </button>
      </div>
    );
  }

  const primary = selectedNodes[0];
  const isSingle = selectedNodes.length === 1;
  const canFill = primary.type === "sticky" || primary.type === "shape" || primary.type === "frame";
  const canStroke = primary.type === "shape" || primary.type === "frame" || primary.type === "draw";
  const canText = primary.type === "sticky" || primary.type === "shape" || primary.type === "text";
  const canConvertToTicket =
    isSingle && (primary.type === "sticky" || primary.type === "shape" || primary.type === "text");
  const isLocked = Boolean(primary.locked);

  const fillPalette = primary.type === "sticky" ? STICKY_COLORS.map((c) => c.fill) : [...SHAPE_FILL_COLORS];

  return (
    <div
      role="toolbar"
      aria-label="Selection formatting"
      onMouseDown={(e) => e.stopPropagation()}
      className="pointer-events-auto absolute top-16 left-1/2 z-30 flex -translate-x-1/2 items-center gap-1 rounded-xl border border-subtle bg-surface-1/95 px-2 py-1.5 shadow-[0_8px_28px_rgba(15,23,42,0.14)] backdrop-blur-sm"
    >
      {/* Convert Sticky/Shape to real Plane Ticket */}
      {canConvertToTicket && (
        <>
          <button
            type="button"
            onClick={() => onConvertToTicket(primary)}
            className="bg-blue-600 text-xs hover:bg-blue-700 inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 font-medium text-white transition-colors"
          >
            <Ticket className="size-3.5" />
            Convert to Ticket
          </button>
          <div className="bg-subtle mx-0.5 h-5 w-px" />
        </>
      )}

      {/* Fill color */}
      {canFill && (
        <div className="relative">
          <button
            type="button"
            title="Fill color"
            onClick={() => setOpenMenu((m) => (m === "fill" ? null : "fill"))}
            className="flex h-7 items-center gap-1.5 rounded-md px-1.5 hover:bg-surface-2"
          >
            <span
              className="size-4 rounded-full border border-black/20"
              style={{ backgroundColor: primary.fill || "#FFFFFF" }}
            />
          </button>
          {openMenu === "fill" && (
            <div className="shadow-xl absolute top-9 left-0 z-40 grid w-40 grid-cols-4 gap-1.5 rounded-xl border border-subtle bg-surface-1 p-2.5">
              {fillPalette.map((color) => (
                <button
                  key={color}
                  type="button"
                  onClick={() => {
                    onUpdateNodes({ fill: color });
                    setOpenMenu(null);
                  }}
                  className={cn(
                    "size-7 rounded-full border border-black/15 transition-transform hover:scale-110",
                    primary.fill === color && "ring-blue-500 ring-2 ring-offset-1"
                  )}
                  style={{ backgroundColor: color === "transparent" ? "#FFFFFF" : color }}
                />
              ))}
            </div>
          )}
        </div>
      )}

      {/* Stroke color */}
      {canStroke && (
        <div className="relative">
          <button
            type="button"
            title="Border / stroke color"
            onClick={() => setOpenMenu((m) => (m === "stroke" ? null : "stroke"))}
            className="flex h-7 items-center gap-1 rounded-md px-1.5 hover:bg-surface-2"
          >
            <span
              className="size-4 rounded-full border-2 bg-transparent"
              style={{ borderColor: primary.stroke || "#3B82F6" }}
            />
          </button>
          {openMenu === "stroke" && (
            <div className="shadow-xl absolute top-9 left-0 z-40 w-44 rounded-xl border border-subtle bg-surface-1 p-2.5">
              <div className="mb-2 grid grid-cols-4 gap-1.5">
                {STROKE_COLORS.map((color) => (
                  <button
                    key={color}
                    type="button"
                    onClick={() => {
                      onUpdateNodes({ stroke: color });
                      setOpenMenu(null);
                    }}
                    className="size-7 rounded-full border border-black/15 transition-transform hover:scale-110"
                    style={{ backgroundColor: color }}
                  />
                ))}
              </div>
              {primary.type === "shape" && (
                <div className="flex gap-1 border-t border-subtle pt-2">
                  {(["solid", "dashed", "dotted"] as TStrokeStyle[]).map((style) => (
                    <button
                      key={style}
                      type="button"
                      onClick={() => {
                        onUpdateNodes({ strokeStyle: style });
                        setOpenMenu(null);
                      }}
                      className={cn(
                        "flex-1 rounded py-1 text-[10px] font-medium capitalize",
                        primary.strokeStyle === style ? "bg-blue-600 text-white" : "bg-surface-2 text-secondary"
                      )}
                    >
                      {style}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Typography controls */}
      {canText && (
        <>
          <div className="bg-subtle mx-0.5 h-5 w-px" />
          <select
            value={primary.fontSize ?? (primary.type === "text" ? 20 : 14)}
            onChange={(e) => onUpdateNodes({ fontSize: Number(e.target.value) })}
            className="text-xs h-7 rounded-md border border-subtle bg-surface-1 px-1.5 text-primary focus:outline-none"
          >
            {[12, 14, 16, 18, 22, 28, 36].map((sz) => (
              <option key={sz} value={sz}>
                {sz}px
              </option>
            ))}
          </select>

          <button
            type="button"
            title="Bold"
            onClick={() => onUpdateNodes({ fontWeight: primary.fontWeight === "bold" ? "normal" : "bold" })}
            className={cn(
              "rounded-md p-1.5",
              primary.fontWeight === "bold"
                ? "bg-blue-50 text-blue-600 dark:bg-blue-950/50"
                : "text-secondary hover:bg-surface-2"
            )}
          >
            <Bold className="size-3.5" />
          </button>

          {(
            [
              ["left", AlignLeft],
              ["center", AlignCenter],
              ["right", AlignRight],
            ] as [TTextAlign, typeof AlignLeft][]
          ).map(([align, Icon]) => (
            <button
              key={align}
              type="button"
              title={`Align ${align}`}
              onClick={() => onUpdateNodes({ textAlign: align })}
              className={cn(
                "rounded-md p-1.5",
                primary.textAlign === align ? "bg-surface-2 text-primary" : "text-secondary hover:bg-surface-2"
              )}
            >
              <Icon className="size-3.5" />
            </button>
          ))}
        </>
      )}

      <div className="bg-subtle mx-0.5 h-5 w-px" />

      {/* Layer order */}
      <button
        type="button"
        title="Bring to front"
        onClick={onBringForward}
        className="rounded-md p-1.5 text-secondary hover:bg-surface-2 hover:text-primary"
      >
        <ArrowUpToLine className="size-3.5" />
      </button>
      <button
        type="button"
        title="Send to back"
        onClick={onSendBackward}
        className="rounded-md p-1.5 text-secondary hover:bg-surface-2 hover:text-primary"
      >
        <ArrowDownToLine className="size-3.5" />
      </button>

      {/* Lock / Duplicate / Delete */}
      <button
        type="button"
        title={isLocked ? "Unlock" : "Lock position"}
        onClick={() => onUpdateNodes({ locked: !isLocked })}
        className={cn(
          "rounded-md p-1.5",
          isLocked ? "bg-amber-50 text-amber-600 dark:bg-amber-950/50" : "text-secondary hover:bg-surface-2"
        )}
      >
        {isLocked ? <Unlock className="size-3.5" /> : <Lock className="size-3.5" />}
      </button>

      <button
        type="button"
        title="Duplicate (Cmd+D)"
        onClick={onDuplicate}
        className="rounded-md p-1.5 text-secondary hover:bg-surface-2 hover:text-primary"
      >
        <Copy className="size-3.5" />
      </button>

      <button
        type="button"
        title="Delete (Backspace)"
        onClick={onDelete}
        className="rounded-md p-1.5 text-danger-primary hover:bg-danger-subtle"
      >
        <Trash2 className="size-3.5" />
      </button>
    </div>
  );
}
