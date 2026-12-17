/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { Boxes, Layers, Loader2, Lock, Search, Shapes, X } from "lucide-react";
import { cn } from "@plane/utils";
import { boardService } from "@/services/board.service";
import type { IBoardEmbeddedSnapshot, IBoardSummary } from "../types";
import { buildSketchRectPath } from "./arch-dsl";
import { buildEdgePath, buildFreehandPath, resolveEdgeEndpoints } from "./canvas-utils";

/** Crisp, live auto-fitted vector preview of any referenced Board / Architecture Diagram. */
export function EmbeddedDiagramPreview({ snapshot }: { snapshot: IBoardEmbeddedSnapshot }) {
  const nodes = useMemo(() => snapshot.nodes || [], [snapshot.nodes]);
  const edges = snapshot.edges || [];
  const isSketch = snapshot.renderStyle === "sketch";

  const { viewBox, nodeMap } = useMemo(() => {
    const map = new Map(nodes.map((n) => [n.id, n]));
    if (nodes.length === 0) {
      return { viewBox: "0 0 800 460", nodeMap: map };
    }
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const n of nodes) {
      minX = Math.min(minX, n.x);
      minY = Math.min(minY, n.y - (n.type === "frame" ? 28 : 0));
      maxX = Math.max(maxX, n.x + n.width);
      maxY = Math.max(maxY, n.y + n.height);
    }
    const pad = 42;
    const w = Math.max(300, maxX - minX + pad * 2);
    const h = Math.max(200, maxY - minY + pad * 2);
    return { viewBox: `${minX - pad} ${minY - pad} ${w} ${h}`, nodeMap: map };
  }, [nodes]);

  if (nodes.length === 0) {
    return (
      <div className="text-xs flex h-full w-full items-center justify-center text-tertiary">
        Referenced diagram is empty. Open source to add architecture elements.
      </div>
    );
  }

  const frames = nodes.filter((n) => n.type === "frame");
  const foreground = nodes.filter((n) => n.type !== "frame" && n.type !== "embed");

  return (
    <svg
      viewBox={viewBox}
      preserveAspectRatio="xMidYMid meet"
      className="pointer-events-none h-full w-full select-none"
    >
      <defs>
        <marker
          id={`embed-arrow-${snapshot.id}`}
          markerWidth="9"
          markerHeight="9"
          refX="8"
          refY="4.5"
          orient="auto"
          markerUnits="strokeWidth"
        >
          <path d="M 1 1.5 L 8.5 4.5 L 1 7.5 z" fill="#475569" />
        </marker>
      </defs>

      {/* Enclosing cloud zone frames */}
      {frames.map((fr) => {
        const stroke = fr.stroke || "#94A3B8";
        const dash = fr.strokeStyle === "dashed" ? "8 6" : undefined;
        return (
          <g key={fr.id}>
            {isSketch ? (
              <path
                d={buildSketchRectPath(fr.id, fr.width, fr.height, 14, 0)}
                transform={`translate(${fr.x}, ${fr.y})`}
                fill={fr.fill || "rgba(248,250,252,0.7)"}
                stroke={stroke}
                strokeWidth={1.8}
                strokeDasharray={dash}
              />
            ) : (
              <rect
                x={fr.x}
                y={fr.y}
                width={fr.width}
                height={fr.height}
                rx={12}
                fill={fr.fill || "rgba(248,250,252,0.7)"}
                stroke={stroke}
                strokeWidth={1.6}
                strokeDasharray={dash}
              />
            )}
            <text
              x={fr.x + 8}
              y={fr.y - 8}
              fontSize={13}
              fontWeight={600}
              fill="#475569"
              fontFamily={isSketch ? '"Virgil", "Segoe Print", cursive' : "Inter, system-ui, sans-serif"}
            >
              {fr.type === "frame" ? fr.title : "Zone"}
            </text>
          </g>
        );
      })}

      {/* Connectors */}
      {edges.map((edge) => {
        const pts = resolveEdgeEndpoints(edge, nodeMap);
        if (!pts) return null;
        const { path, midpoint } = buildEdgePath(pts.from, pts.to, edge.curve || "elbow", pts.fromAnchor, pts.toAnchor);
        const dash = edge.strokeStyle === "dashed" ? "8 6" : edge.strokeStyle === "dotted" ? "2 5" : undefined;
        return (
          <g key={edge.id}>
            <path
              d={path}
              fill="none"
              stroke={edge.color || "#475569"}
              strokeWidth={edge.strokeWidth || 2}
              strokeDasharray={dash}
              strokeLinecap="round"
              strokeLinejoin="round"
              markerEnd={edge.endArrow ? `url(#embed-arrow-${snapshot.id})` : undefined}
            />
            {edge.label && (
              <g>
                <rect
                  x={midpoint.x - Math.max(28, edge.label.length * 3.8 + 10)}
                  y={midpoint.y - 10}
                  width={Math.max(56, edge.label.length * 7.6 + 20)}
                  height={20}
                  rx={10}
                  fill="#FFFFFF"
                  stroke="#E2E8F0"
                  strokeWidth={1}
                />
                <text
                  x={midpoint.x}
                  y={midpoint.y + 4}
                  textAnchor="middle"
                  fontSize={10.5}
                  fontWeight={500}
                  fill="#334155"
                  fontFamily={isSketch ? '"Virgil", "Segoe Print", cursive' : "Inter, system-ui, sans-serif"}
                >
                  {edge.label}
                </text>
              </g>
            )}
          </g>
        );
      })}

      {/* Foreground nodes: arch cards, shapes, stickies, text, tickets, draw */}
      {foreground.map((n) => {
        if (n.type === "arch") {
          const accent = n.accentColor || n.stroke || "#3B82F6";
          return (
            <g key={n.id}>
              {isSketch ? (
                <path
                  d={buildSketchRectPath(n.id, n.width, n.height, 12, 0)}
                  transform={`translate(${n.x}, ${n.y})`}
                  fill={n.fill || "#FFFFFF"}
                  stroke={accent}
                  strokeWidth={2}
                />
              ) : (
                <>
                  <rect
                    x={n.x}
                    y={n.y}
                    width={n.width}
                    height={n.height}
                    rx={12}
                    fill={n.fill || "#FFFFFF"}
                    stroke={`${accent}88`}
                    strokeWidth={1.6}
                  />
                  <rect x={n.x} y={n.y} width={5} height={n.height} rx={2.5} fill={accent} />
                </>
              )}
              <circle cx={n.x + 28} cy={n.y + n.height / 2} r={14} fill={`${accent}18`} stroke={`${accent}44`} />
              <text
                x={n.x + 28}
                y={n.y + n.height / 2 + 4}
                textAnchor="middle"
                fontSize={9}
                fontWeight={700}
                fill={accent}
                fontFamily="Inter, system-ui, sans-serif"
              >
                {(n.badge || n.provider || "SVC").slice(0, 4).toUpperCase()}
              </text>
              <text
                x={n.x + 50}
                y={n.y + n.height / 2 - 4}
                fontSize={13}
                fontWeight={600}
                fill="#0F172A"
                fontFamily={isSketch ? '"Virgil", "Segoe Print", cursive' : "Inter, system-ui, sans-serif"}
              >
                {(n.label || "Service").slice(0, 22)}
              </text>
              {n.sublabel && (
                <text
                  x={n.x + 50}
                  y={n.y + n.height / 2 + 13}
                  fontSize={10.5}
                  fill="#64748B"
                  fontFamily="Inter, system-ui, sans-serif"
                >
                  {n.sublabel.slice(0, 24)}
                </text>
              )}
            </g>
          );
        }

        if (n.type === "sticky") {
          return (
            <g key={n.id}>
              <rect x={n.x} y={n.y} width={n.width} height={n.height} rx={6} fill={n.fill || "#FEF08A"} />
              <text x={n.x + 12} y={n.y + 26} fontSize={13} fontWeight={500} fill="#0F172A">
                {(n.text || "").slice(0, 28)}
              </text>
            </g>
          );
        }

        if (n.type === "shape") {
          return (
            <g key={n.id}>
              <rect
                x={n.x}
                y={n.y}
                width={n.width}
                height={n.height}
                rx={n.shapeKind === "ellipse" || n.shapeKind === "pill" ? n.height / 2 : 10}
                fill={n.fill || "#FFFFFF"}
                stroke={n.stroke || "#3B82F6"}
                strokeWidth={n.strokeWidth ?? 2}
              />
              <text
                x={n.x + n.width / 2}
                y={n.y + n.height / 2 + 5}
                textAnchor="middle"
                fontSize={13}
                fontWeight={600}
                fill="#0F172A"
              >
                {(n.text || "").slice(0, 26)}
              </text>
            </g>
          );
        }

        if (n.type === "ticket") {
          return (
            <g key={n.id}>
              <rect
                x={n.x}
                y={n.y}
                width={n.width}
                height={n.height}
                rx={10}
                fill="#FFFFFF"
                stroke="#CBD5E1"
                strokeWidth={1.5}
              />
              <text x={n.x + 14} y={n.y + 24} fontSize={11} fontWeight={700} fill="#3B82F6">
                {n.snapshot?.identifier || "TICKET"}
              </text>
              <text x={n.x + 14} y={n.y + 46} fontSize={13} fontWeight={600} fill="#0F172A">
                {(n.snapshot?.name || "Plane Work Item").slice(0, 32)}
              </text>
            </g>
          );
        }

        if (n.type === "text") {
          return (
            <text
              key={n.id}
              x={n.x}
              y={n.y + (n.fontSize ?? 20)}
              fontSize={n.fontSize ?? 20}
              fontWeight={n.fontWeight === "bold" ? 700 : 600}
              fill={n.textColor || "#0F172A"}
            >
              {n.text}
            </text>
          );
        }

        if (n.type === "draw" && n.points.length > 0) {
          const abs = n.points.map((p) => ({ x: p.x + n.x, y: p.y + n.y }));
          return (
            <path
              key={n.id}
              d={buildFreehandPath(abs)}
              fill="none"
              stroke={n.stroke || "#1E293B"}
              strokeWidth={n.strokeWidth || 3}
              strokeOpacity={n.penStyle === "highlighter" ? 0.35 : 1}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          );
        }

        return null;
      })}
    </svg>
  );
}

interface EmbedDiagramModalProps {
  workspaceSlug: string;
  currentBoardId: string;
  isOpen: boolean;
  onClose: () => void;
  onSelectBoard: (board: IBoardSummary, lockAsBackground: boolean) => Promise<void>;
}

export function EmbedDiagramModal({
  workspaceSlug,
  currentBoardId,
  isOpen,
  onClose,
  onSelectBoard,
}: EmbedDiagramModalProps) {
  const [boards, setBoards] = useState<IBoardSummary[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [lockAsBackground, setLockAsBackground] = useState(true);
  const [embeddingId, setEmbeddingId] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    setIsLoading(true);
    void boardService
      .listBoards(workspaceSlug)
      .then((list) => {
        if (!cancelled) setBoards(list.filter((b) => b.id !== currentBoardId));
        return list;
      })
      .catch(() => {
        if (!cancelled) setBoards([]);
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, workspaceSlug, currentBoardId]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return boards.filter((b) => {
      if (!q) return true;
      return (
        b.name.toLowerCase().includes(q) ||
        (b.description || "").toLowerCase().includes(q) ||
        (b.project_identifier || "").toLowerCase().includes(q)
      );
    });
  }, [boards, search]);

  if (!isOpen) return null;

  return (
    <div
      role="presentation"
      onClick={onClose}
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
    >
      <div
        role="presentation"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
        className="shadow-2xl flex max-h-[82vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-subtle bg-surface-1"
      >
        <div className="flex items-center justify-between border-b border-subtle px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-lg bg-accent-subtle text-accent-primary">
              <Layers className="size-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-primary">Embed Architecture Diagram / Board</h2>
              <p className="text-[11px] text-tertiary">
                Reference a live architecture diagram on this board so you can draw, highlight, and add tickets right on
                top of it.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
          >
            <X className="size-4" />
          </button>
        </div>

        <div className="flex flex-col gap-2.5 border-b border-subtle px-5 py-3">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-tertiary" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search boards & architecture diagrams..."
              className="text-xs h-9 w-full rounded-lg border border-subtle bg-surface-2/50 pr-3 pl-9 text-primary focus:border-accent-strong focus:bg-surface-1 focus:outline-none"
            />
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-[11px] text-secondary">
            <input
              type="checkbox"
              checked={lockAsBackground}
              onChange={(e) => setLockAsBackground(e.target.checked)}
              className="accent-accent-primary size-3.5"
            />
            <Lock className="size-3 text-accent-primary" />
            <span>Lock embedded diagram as background layer (write with pen &amp; drop stickies/tickets on top)</span>
          </label>
        </div>

        <div className="flex-1 overflow-y-auto p-3">
          {isLoading ? (
            <div className="text-xs flex h-40 items-center justify-center gap-2 text-tertiary">
              <Loader2 className="size-4 animate-spin text-accent-primary" />
              Loading workspace diagrams...
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <Boxes className="mb-2 size-7 text-tertiary" />
              <p className="text-xs font-medium text-primary">No other boards found to embed</p>
              <p className="mt-0.5 text-[11px] text-tertiary">
                Create an architecture diagram board first, then embed it into any planning or client board.
              </p>
            </div>
          ) : (
            <div className="flex flex-col gap-1.5">
              {filtered.map((b) => {
                const isArch =
                  b.template_key?.includes("aws") ||
                  b.template_key?.includes("micro") ||
                  b.template_key?.includes("sketch") ||
                  b.template_key?.includes("flow");
                const busy = embeddingId === b.id;
                return (
                  <button
                    key={b.id}
                    type="button"
                    disabled={Boolean(embeddingId)}
                    onClick={async () => {
                      setEmbeddingId(b.id);
                      try {
                        await onSelectBoard(b, lockAsBackground);
                        onClose();
                      } finally {
                        setEmbeddingId(null);
                      }
                    }}
                    className={cn(
                      "flex w-full items-center justify-between gap-3 rounded-xl border border-subtle bg-surface-1 px-3.5 py-2.5 text-left transition-all hover:border-accent-strong hover:bg-surface-2/50 disabled:opacity-60"
                    )}
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <span
                        className="flex size-8 shrink-0 items-center justify-center rounded-lg text-white"
                        style={{ backgroundColor: b.icon_color || "#3F76FF" }}
                      >
                        {isArch ? <Boxes className="size-4" /> : <Shapes className="size-4" />}
                      </span>
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="text-xs truncate font-semibold text-primary">{b.name}</span>
                          {b.project_identifier && (
                            <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold text-secondary">
                              {b.project_identifier}
                            </span>
                          )}
                        </div>
                        <p className="truncate text-[11px] text-tertiary">
                          {b.thumbnail_summary?.node_count ?? 0} elements · {b.thumbnail_summary?.edge_count ?? 0}{" "}
                          connectors
                        </p>
                      </div>
                    </div>
                    <span className="text-xs inline-flex shrink-0 items-center gap-1 rounded-lg bg-accent-subtle px-2.5 py-1 font-semibold text-accent-primary">
                      {busy ? <Loader2 className="size-3 animate-spin" /> : <Layers className="size-3" />}
                      {busy ? "Embedding..." : "Embed"}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
