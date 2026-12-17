/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { IShapeNode, TShapeKind, TStrokeStyle } from "../types";

function strokeDashArray(style?: TStrokeStyle): string | undefined {
  if (style === "dashed") return "8 5";
  if (style === "dotted") return "2 5";
  return undefined;
}

export function ShapeSvg({
  shapeKind,
  width,
  height,
  fill,
  stroke,
  strokeWidth = 2,
  strokeStyle = "solid",
}: {
  shapeKind: TShapeKind;
  width: number;
  height: number;
  fill: string;
  stroke: string;
  strokeWidth?: number;
  strokeStyle?: TStrokeStyle;
}) {
  const pad = Math.max(2, strokeWidth);
  const w = Math.max(10, width - pad * 2);
  const h = Math.max(10, height - pad * 2);
  const dash = strokeDashArray(strokeStyle);
  const common = {
    fill: fill || "#FFFFFF",
    stroke: stroke || "#3B82F6",
    strokeWidth,
    strokeDasharray: dash,
    strokeLinejoin: "round" as const,
  };

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="pointer-events-none absolute inset-0 overflow-visible"
    >
      {shapeKind === "rectangle" && <rect x={pad} y={pad} width={w} height={h} rx={3} {...common} />}
      {shapeKind === "rounded" && <rect x={pad} y={pad} width={w} height={h} rx={14} {...common} />}
      {shapeKind === "pill" && <rect x={pad} y={pad} width={w} height={h} rx={Math.min(w, h) / 2} {...common} />}
      {shapeKind === "ellipse" && <ellipse cx={width / 2} cy={height / 2} rx={w / 2} ry={h / 2} {...common} />}
      {shapeKind === "diamond" && (
        <polygon
          points={`${width / 2},${pad} ${width - pad},${height / 2} ${width / 2},${height - pad} ${pad},${height / 2}`}
          {...common}
        />
      )}
      {shapeKind === "triangle" && (
        <polygon points={`${width / 2},${pad} ${width - pad},${height - pad} ${pad},${height - pad}`} {...common} />
      )}
      {shapeKind === "hexagon" && (
        <polygon
          points={`${pad + w * 0.22},${pad} ${pad + w * 0.78},${pad} ${width - pad},${height / 2} ${pad + w * 0.78},${height - pad} ${pad + w * 0.22},${height - pad} ${pad},${height / 2}`}
          {...common}
        />
      )}
      {shapeKind === "parallelogram" && (
        <polygon
          points={`${pad + w * 0.16},${pad} ${width - pad},${pad} ${pad + w * 0.84},${height - pad} ${pad},${height - pad}`}
          {...common}
        />
      )}
      {shapeKind === "cylinder" && (
        <g>
          <path
            d={`M ${pad} ${pad + 12} L ${pad} ${height - pad - 12} A ${w / 2} 12 0 0 0 ${width - pad} ${height - pad - 12} L ${width - pad} ${pad + 12}`}
            {...common}
          />
          <ellipse cx={width / 2} cy={pad + 12} rx={w / 2} ry={12} {...common} />
        </g>
      )}
    </svg>
  );
}

export const SHAPE_CATALOG: { kind: TShapeKind; label: string; group: "Basic" | "Flowchart" }[] = [
  { kind: "rectangle", label: "Rectangle", group: "Basic" },
  { kind: "rounded", label: "Rounded", group: "Basic" },
  { kind: "ellipse", label: "Circle / Oval", group: "Basic" },
  { kind: "triangle", label: "Triangle", group: "Basic" },
  { kind: "diamond", label: "Decision", group: "Flowchart" },
  { kind: "pill", label: "Start / End", group: "Flowchart" },
  { kind: "parallelogram", label: "Input / Output", group: "Flowchart" },
  { kind: "hexagon", label: "Preparation", group: "Flowchart" },
  { kind: "cylinder", label: "Database", group: "Flowchart" },
];

export function ShapePreviewIcon({ kind }: { kind: TShapeKind }) {
  return (
    <div className="relative size-6">
      <ShapeSvg shapeKind={kind} width={24} height={24} fill="transparent" stroke="currentColor" strokeWidth={1.6} />
    </div>
  );
}

export type TShapeNodeProps = IShapeNode;
