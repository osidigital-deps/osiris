/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import type { IBoardEdge, IBoardPoint, TAnchorSide, TBoardNode, TBoardRenderStyle, TConnectorCurve } from "../types";
import type { IAlignmentGuide } from "./arch-dsl";
import { buildEdgePath, resolveEdgeEndpoints } from "./canvas-utils";

interface DraftEdge {
  fromNodeId?: string;
  fromAnchor?: TAnchorSide;
  fromPoint: IBoardPoint;
  toPoint: IBoardPoint;
}

interface CanvasEdgesProps {
  nodes: TBoardNode[];
  edges: IBoardEdge[];
  selectedEdgeId: string | null;
  draftEdge: DraftEdge | null;
  defaultCurve?: TConnectorCurve;
  renderStyle?: TBoardRenderStyle;
  guides?: IAlignmentGuide[];
  onSelectEdge: (edgeId: string, e: React.MouseEvent) => void;
  onUpdateEdgeLabel: (edgeId: string, label: string) => void;
}

export function CanvasEdges({
  nodes,
  edges,
  selectedEdgeId,
  draftEdge,
  defaultCurve = "elbow",
  renderStyle = "clean",
  guides = [],
  onSelectEdge,
  onUpdateEdgeLabel,
}: CanvasEdgesProps) {
  const [editingEdgeId, setEditingEdgeId] = useState<string | null>(null);
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const isSketch = renderStyle === "sketch";

  return (
    <svg className="pointer-events-none absolute inset-0 overflow-visible" style={{ width: 1, height: 1 }}>
      <defs>
        {edges.map((edge) => {
          const isSelected = edge.id === selectedEdgeId;
          const color = isSelected ? "#3B82F6" : edge.color || "#475569";
          return (
            <g key={`defs-${edge.id}`}>
              <marker
                id={`arrow-end-${edge.id}`}
                markerWidth="10"
                markerHeight="10"
                refX="8.5"
                refY="5"
                orient="auto"
                markerUnits="strokeWidth"
              >
                <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill={color} />
              </marker>
              <marker
                id={`arrow-start-${edge.id}`}
                markerWidth="10"
                markerHeight="10"
                refX="1.5"
                refY="5"
                orient="auto"
                markerUnits="strokeWidth"
              >
                <path d="M 9 1.5 L 1 5 L 9 8.5 z" fill={color} />
              </marker>
            </g>
          );
        })}
        <marker
          id="arrow-draft"
          markerWidth="10"
          markerHeight="10"
          refX="8.5"
          refY="5"
          orient="auto"
          markerUnits="strokeWidth"
        >
          <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="#3B82F6" />
        </marker>
      </defs>

      {edges.map((edge) => {
        const resolved = resolveEdgeEndpoints(edge, nodeMap);
        if (!resolved) return null;
        const { path, midpoint } = buildEdgePath(
          resolved.from,
          resolved.to,
          edge.curve || "curved",
          resolved.fromAnchor,
          resolved.toAnchor
        );
        const isSelected = edge.id === selectedEdgeId;
        const strokeColor = isSelected ? "#3B82F6" : edge.color || "#475569";
        const dash = edge.strokeStyle === "dashed" ? "8 6" : edge.strokeStyle === "dotted" ? "2 5" : undefined;

        return (
          <g key={edge.id} className="pointer-events-auto cursor-pointer">
            {/* Wide invisible hit target */}
            <path
              d={path}
              fill="none"
              stroke="transparent"
              strokeWidth={16}
              onMouseDown={(e) => {
                e.stopPropagation();
                onSelectEdge(edge.id, e);
              }}
              onDoubleClick={(e) => {
                e.stopPropagation();
                setEditingEdgeId(edge.id);
              }}
            />
            {/* Selection glow */}
            {isSelected && (
              <path
                d={path}
                fill="none"
                stroke="#3B82F6"
                strokeOpacity={0.22}
                strokeWidth={(edge.strokeWidth || 2) + 6}
                strokeLinecap="round"
              />
            )}
            {/* Visible connector path */}
            <path
              d={path}
              fill="none"
              stroke={strokeColor}
              strokeWidth={edge.strokeWidth || 2}
              strokeDasharray={dash}
              strokeLinecap="round"
              strokeLinejoin="round"
              markerEnd={edge.endArrow ? `url(#arrow-end-${edge.id})` : undefined}
              markerStart={edge.startArrow ? `url(#arrow-start-${edge.id})` : undefined}
              onMouseDown={(e) => {
                e.stopPropagation();
                onSelectEdge(edge.id, e);
              }}
              onDoubleClick={(e) => {
                e.stopPropagation();
                setEditingEdgeId(edge.id);
              }}
            />
            {isSketch && (
              <path
                d={path}
                fill="none"
                stroke={strokeColor}
                strokeOpacity={0.35}
                strokeWidth={Math.max(1, (edge.strokeWidth || 2) - 0.6)}
                strokeDasharray={dash}
                strokeLinecap="round"
                transform="translate(1.2, 1.1)"
              />
            )}
            {/* Endpoint indicators when selected */}
            {isSelected && (
              <>
                <circle
                  cx={resolved.from.x}
                  cy={resolved.from.y}
                  r={4.5}
                  fill="#FFFFFF"
                  stroke="#3B82F6"
                  strokeWidth={2}
                />
                <circle cx={resolved.to.x} cy={resolved.to.y} r={4.5} fill="#FFFFFF" stroke="#3B82F6" strokeWidth={2} />
              </>
            )}
            {/* Optional midpoint label */}
            {(edge.label || editingEdgeId === edge.id) && (
              <foreignObject
                x={midpoint.x - 75}
                y={midpoint.y - 16}
                width={150}
                height={32}
                className="overflow-visible"
              >
                <div className="flex h-full w-full items-center justify-center">
                  {editingEdgeId === edge.id ? (
                    <input
                      type="text"
                      defaultValue={edge.label || ""}
                      placeholder="Label..."
                      onMouseDown={(e) => e.stopPropagation()}
                      onBlur={(e) => {
                        onUpdateEdgeLabel(edge.id, e.target.value.trim());
                        setEditingEdgeId(null);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === "Escape") {
                          onUpdateEdgeLabel(edge.id, (e.target as HTMLInputElement).value.trim());
                          setEditingEdgeId(null);
                        }
                      }}
                      className="shadow-sm h-6 w-28 rounded-full border border-accent-strong bg-white px-2 text-center text-[11px] font-medium text-[#1E293B] focus:outline-none"
                    />
                  ) : (
                    <span
                      onDoubleClick={(e) => {
                        e.stopPropagation();
                        setEditingEdgeId(edge.id);
                      }}
                      className="shadow-xs rounded-full border border-subtle bg-white/95 px-2 py-0.5 text-[11px] font-medium text-[#334155]"
                    >
                      {edge.label}
                    </span>
                  )}
                </div>
              </foreignObject>
            )}
          </g>
        );
      })}

      {/* Live draft connector while dragging from an anchor or using connector tool */}
      {draftEdge && (
        <path
          d={buildEdgePath(draftEdge.fromPoint, draftEdge.toPoint, defaultCurve, draftEdge.fromAnchor).path}
          fill="none"
          stroke="#3B82F6"
          strokeWidth={2}
          strokeDasharray="6 4"
          strokeLinecap="round"
          markerEnd="url(#arrow-draft)"
        />
      )}

      {/* Lucidchart / Figma smart alignment guides while dragging */}
      {guides.map((g) => (
        <line
          key={`${g.orientation}-${g.position}`}
          x1={g.orientation === "v" ? g.position : g.start}
          y1={g.orientation === "h" ? g.position : g.start}
          x2={g.orientation === "v" ? g.position : g.end}
          y2={g.orientation === "h" ? g.position : g.end}
          stroke="#EC4899"
          strokeWidth={1.25}
          strokeDasharray="4 4"
        />
      ))}
    </svg>
  );
}
