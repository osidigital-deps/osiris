/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef } from "react";
import type { IBoardViewport, TBoardNode } from "../types";
import { getNodesBounds } from "./canvas-utils";

interface CanvasMinimapProps {
  nodes: TBoardNode[];
  viewport: IBoardViewport;
  containerSize: { width: number; height: number };
  onNavigate: (nextViewport: IBoardViewport) => void;
}

const MAP_W = 196;
const MAP_H = 128;

export function CanvasMinimap({ nodes, viewport, containerSize, onNavigate }: CanvasMinimapProps) {
  const draggingRef = useRef(false);

  const viewLeft = -viewport.x / viewport.zoom;
  const viewTop = -viewport.y / viewport.zoom;
  const viewW = (containerSize.width || 1200) / viewport.zoom;
  const viewH = (containerSize.height || 800) / viewport.zoom;

  const nodeBounds = getNodesBounds(nodes);
  const minX = Math.min(viewLeft, nodeBounds ? nodeBounds.x : 0) - 200;
  const minY = Math.min(viewTop, nodeBounds ? nodeBounds.y : 0) - 200;
  const maxX = Math.max(viewLeft + viewW, nodeBounds ? nodeBounds.x + nodeBounds.width : 1000) + 200;
  const maxY = Math.max(viewTop + viewH, nodeBounds ? nodeBounds.y + nodeBounds.height : 700) + 200;

  const worldW = Math.max(1, maxX - minX);
  const worldH = Math.max(1, maxY - minY);
  const scale = Math.min((MAP_W - 16) / worldW, (MAP_H - 16) / worldH);
  const offsetX = (MAP_W - worldW * scale) / 2;
  const offsetY = (MAP_H - worldH * scale) / 2;

  const toMapX = (wx: number) => offsetX + (wx - minX) * scale;
  const toMapY = (wy: number) => offsetY + (wy - minY) * scale;

  const panToPointer = (e: React.PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const targetWorldX = minX + (mx - offsetX) / scale;
    const targetWorldY = minY + (my - offsetY) / scale;
    onNavigate({
      ...viewport,
      x: containerSize.width / 2 - targetWorldX * viewport.zoom,
      y: containerSize.height / 2 - targetWorldY * viewport.zoom,
    });
  };

  return (
    <div
      role="presentation"
      onPointerDown={(e) => {
        e.stopPropagation();
        draggingRef.current = true;
        e.currentTarget.setPointerCapture?.(e.pointerId);
        panToPointer(e);
      }}
      onPointerMove={(e) => {
        if (!draggingRef.current) return;
        e.stopPropagation();
        panToPointer(e);
      }}
      onPointerUp={(e) => {
        if (!draggingRef.current) return;
        draggingRef.current = false;
        e.currentTarget.releasePointerCapture?.(e.pointerId);
      }}
      className="shadow-lg pointer-events-auto relative cursor-pointer overflow-hidden rounded-xl border border-subtle bg-surface-1/95 backdrop-blur-sm"
      style={{ width: MAP_W, height: MAP_H }}
      title="Click or drag inside minimap to pan"
    >
      <svg width={MAP_W} height={MAP_H} className="block">
        {nodes.map((node) => {
          const fill =
            node.type === "ticket"
              ? "#3B82F6"
              : node.type === "frame"
                ? "#CBD5E1"
                : node.type === "sticky"
                  ? node.fill || "#FEF08A"
                  : node.type === "shape"
                    ? node.stroke || "#64748B"
                    : "#94A3B8";
          return (
            <rect
              key={node.id}
              x={toMapX(node.x)}
              y={toMapY(node.y)}
              width={Math.max(3, node.width * scale)}
              height={Math.max(3, node.height * scale)}
              rx={node.type === "frame" ? 2 : 1}
              fill={fill}
              fillOpacity={node.type === "frame" ? 0.35 : 0.9}
              stroke={node.type === "frame" ? "#94A3B8" : "none"}
              strokeWidth={0.75}
            />
          );
        })}

        {/* Active viewport frame */}
        <rect
          x={toMapX(viewLeft)}
          y={toMapY(viewTop)}
          width={Math.max(10, viewW * scale)}
          height={Math.max(8, viewH * scale)}
          rx={2}
          fill="#3B82F6"
          fillOpacity={0.14}
          stroke="#3B82F6"
          strokeWidth={1.5}
        />
      </svg>
    </div>
  );
}
