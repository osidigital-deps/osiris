/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type {
  IBoardEdge,
  IBoardLinkedIssue,
  IBoardPoint,
  IBoardViewport,
  TAnchorSide,
  TBoardNode,
  TConnectorCurve,
} from "../types";

export const MIN_ZOOM = 0.15;
export const MAX_ZOOM = 3;
export const GRID_SIZE = 20;

export function generateId(prefix = "node"): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

export function clampZoom(zoom: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(zoom * 1000) / 1000));
}

export function snapValue(value: number, enabled: boolean, gridSize = GRID_SIZE): number {
  if (!enabled) return value;
  return Math.round(value / gridSize) * gridSize;
}

export function screenToCanvas(
  clientX: number,
  clientY: number,
  rect: Pick<DOMRect, "left" | "top">,
  viewport: IBoardViewport
): IBoardPoint {
  return {
    x: (clientX - rect.left - viewport.x) / viewport.zoom,
    y: (clientY - rect.top - viewport.y) / viewport.zoom,
  };
}

export function canvasToScreen(point: IBoardPoint, viewport: IBoardViewport): IBoardPoint {
  return {
    x: point.x * viewport.zoom + viewport.x,
    y: point.y * viewport.zoom + viewport.y,
  };
}

export function getAnchorPoint(node: TBoardNode, side: TAnchorSide): IBoardPoint {
  switch (side) {
    case "top":
      return { x: node.x + node.width / 2, y: node.y };
    case "right":
      return { x: node.x + node.width, y: node.y + node.height / 2 };
    case "bottom":
      return { x: node.x + node.width / 2, y: node.y + node.height };
    case "left":
      return { x: node.x, y: node.y + node.height / 2 };
  }
}

export function findClosestAnchor(node: TBoardNode, target: IBoardPoint): TAnchorSide {
  const sides: TAnchorSide[] = ["top", "right", "bottom", "left"];
  let best: TAnchorSide = "right";
  let bestDist = Infinity;
  for (const side of sides) {
    const pt = getAnchorPoint(node, side);
    const dist = Math.hypot(pt.x - target.x, pt.y - target.y);
    if (dist < bestDist) {
      bestDist = dist;
      best = side;
    }
  }
  return best;
}

function anchorVector(side?: TAnchorSide): IBoardPoint {
  switch (side) {
    case "top":
      return { x: 0, y: -1 };
    case "right":
      return { x: 1, y: 0 };
    case "bottom":
      return { x: 0, y: 1 };
    case "left":
      return { x: -1, y: 0 };
    default:
      return { x: 0, y: 0 };
  }
}

export function buildEdgePath(
  from: IBoardPoint,
  to: IBoardPoint,
  curve: TConnectorCurve,
  fromAnchor?: TAnchorSide,
  toAnchor?: TAnchorSide
): { path: string; midpoint: IBoardPoint } {
  if (curve === "straight") {
    return {
      path: `M ${from.x} ${from.y} L ${to.x} ${to.y}`,
      midpoint: { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 },
    };
  }

  if (curve === "elbow") {
    const midX = (from.x + to.x) / 2;
    const midY = (from.y + to.y) / 2;
    const horizontalStart = !fromAnchor || fromAnchor === "left" || fromAnchor === "right";
    if (horizontalStart) {
      return {
        path: `M ${from.x} ${from.y} L ${midX} ${from.y} L ${midX} ${to.y} L ${to.x} ${to.y}`,
        midpoint: { x: midX, y: midY },
      };
    }
    return {
      path: `M ${from.x} ${from.y} L ${from.x} ${midY} L ${to.x} ${midY} L ${to.x} ${to.y}`,
      midpoint: { x: midX, y: midY },
    };
  }

  // Smooth cubic Bezier (Miro default)
  const dist = Math.hypot(to.x - from.x, to.y - from.y);
  const offset = Math.min(180, Math.max(48, dist * 0.4));
  const fv = anchorVector(fromAnchor);
  const tv = anchorVector(toAnchor);

  const c1 = fromAnchor
    ? { x: from.x + fv.x * offset, y: from.y + fv.y * offset }
    : { x: from.x + (to.x - from.x) * 0.35, y: from.y };
  const c2 = toAnchor
    ? { x: to.x + tv.x * offset, y: to.y + tv.y * offset }
    : { x: to.x - (to.x - from.x) * 0.35, y: to.y };

  // Evaluate cubic Bezier at t = 0.5 for midpoint
  const mx = 0.125 * from.x + 0.375 * c1.x + 0.375 * c2.x + 0.125 * to.x;
  const my = 0.125 * from.y + 0.375 * c1.y + 0.375 * c2.y + 0.125 * to.y;

  return {
    path: `M ${from.x} ${from.y} C ${c1.x} ${c1.y}, ${c2.x} ${c2.y}, ${to.x} ${to.y}`,
    midpoint: { x: mx, y: my },
  };
}

export function resolveEdgeEndpoints(
  edge: IBoardEdge,
  nodeMap: Map<string, TBoardNode>
): { from: IBoardPoint; to: IBoardPoint; fromAnchor?: TAnchorSide; toAnchor?: TAnchorSide } | null {
  const fromNode = edge.fromNodeId ? nodeMap.get(edge.fromNodeId) : undefined;
  const toNode = edge.toNodeId ? nodeMap.get(edge.toNodeId) : undefined;

  let from = edge.fromPoint;
  let to = edge.toPoint;
  let fromAnchor = edge.fromAnchor;
  let toAnchor = edge.toAnchor;

  if (fromNode && toNode) {
    const fromCenter = { x: fromNode.x + fromNode.width / 2, y: fromNode.y + fromNode.height / 2 };
    const toCenter = { x: toNode.x + toNode.width / 2, y: toNode.y + toNode.height / 2 };
    fromAnchor = fromAnchor ?? findClosestAnchor(fromNode, toCenter);
    toAnchor = toAnchor ?? findClosestAnchor(toNode, fromCenter);
    from = getAnchorPoint(fromNode, fromAnchor);
    to = getAnchorPoint(toNode, toAnchor);
  } else if (fromNode && to) {
    fromAnchor = fromAnchor ?? findClosestAnchor(fromNode, to);
    from = getAnchorPoint(fromNode, fromAnchor);
  } else if (toNode && from) {
    toAnchor = toAnchor ?? findClosestAnchor(toNode, from);
    to = getAnchorPoint(toNode, toAnchor);
  }

  if (!from || !to) return null;
  return { from, to, fromAnchor, toAnchor };
}

export function buildFreehandPath(points: IBoardPoint[]): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M ${points[0].x} ${points[0].y} L ${points[0].x + 0.5} ${points[0].y + 0.5}`;
  let d = `M ${points[0].x} ${points[0].y}`;
  for (let i = 1; i < points.length - 1; i++) {
    const midX = (points[i].x + points[i + 1].x) / 2;
    const midY = (points[i].y + points[i + 1].y) / 2;
    d += ` Q ${points[i].x} ${points[i].y}, ${midX} ${midY}`;
  }
  const last = points[points.length - 1];
  d += ` L ${last.x} ${last.y}`;
  return d;
}

const formatSvgPoint = (p: IBoardPoint) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`;

/**
 * Generates a closed variable-width ink polygon path for pressure-sensitive stylus strokes
 * (e.g. Apple Pencil on iPad). Falls back to null when points have no varying pressure.
 */
export function buildVariableWidthStrokePath(points: IBoardPoint[], baseWidth: number): string | null {
  if (points.length < 3) return null;
  const hasPressure = points.some((pt) => typeof pt.p === "number" && pt.p > 0 && pt.p !== 0.5);
  if (!hasPressure) return null;

  const leftSide: IBoardPoint[] = [];
  const rightSide: IBoardPoint[] = [];

  for (let i = 0; i < points.length; i++) {
    const prev = points[Math.max(0, i - 1)];
    const curr = points[i];
    const next = points[Math.min(points.length - 1, i + 1)];

    let tx = next.x - prev.x;
    let ty = next.y - prev.y;
    const len = Math.hypot(tx, ty) || 1;
    tx /= len;
    ty /= len;

    // Perpendicular unit normal
    const nx = -ty;
    const ny = tx;

    // Smooth taper at start & end + pressure response
    const edgeTaper = i === 0 || i === points.length - 1 ? 0.35 : i === 1 || i === points.length - 2 ? 0.72 : 1;
    const pressure = typeof curr.p === "number" ? Math.min(1, Math.max(0.15, curr.p)) : 0.5;
    const radius = Math.max(0.75, baseWidth * (0.35 + pressure * 0.95) * 0.5 * edgeTaper);

    leftSide.push({ x: curr.x + nx * radius, y: curr.y + ny * radius });
    rightSide.push({ x: curr.x - nx * radius, y: curr.y - ny * radius });
  }

  const parts: string[] = [`M ${formatSvgPoint(leftSide[0])}`];
  for (let i = 1; i < leftSide.length; i++) {
    const prev = leftSide[i - 1];
    const curr = leftSide[i];
    const mid = { x: (prev.x + curr.x) / 2, y: (prev.y + curr.y) / 2 };
    parts.push(`Q ${formatSvgPoint(prev)} ${formatSvgPoint(mid)}`);
  }
  parts.push(`L ${formatSvgPoint(leftSide[leftSide.length - 1])}`);
  parts.push(`L ${formatSvgPoint(rightSide[rightSide.length - 1])}`);
  for (let i = rightSide.length - 2; i >= 0; i--) {
    const prev = rightSide[i + 1];
    const curr = rightSide[i];
    const mid = { x: (prev.x + curr.x) / 2, y: (prev.y + curr.y) / 2 };
    parts.push(`Q ${formatSvgPoint(prev)} ${formatSvgPoint(mid)}`);
  }
  parts.push("Z");
  return parts.join(" ");
}

/** Distance from point to line segment squared, used by the stroke eraser tool. */
export function isPointNearDrawNode(pt: IBoardPoint, node: TBoardNode, tolerance = 14): boolean {
  if (node.type !== "draw" || node.points.length === 0) return false;
  const hitPad = tolerance + (node.strokeWidth || 3) * 0.6;
  if (
    pt.x < node.x - hitPad ||
    pt.x > node.x + node.width + hitPad ||
    pt.y < node.y - hitPad ||
    pt.y > node.y + node.height + hitPad
  ) {
    return false;
  }
  const rx = pt.x - node.x;
  const ry = pt.y - node.y;
  const tolSq = hitPad * hitPad;
  for (let i = 0; i < node.points.length; i++) {
    const a = node.points[i];
    const b = node.points[Math.min(node.points.length - 1, i + 1)];
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const lenSq = dx * dx + dy * dy;
    const t = lenSq === 0 ? 0 : Math.max(0, Math.min(1, ((rx - a.x) * dx + (ry - a.y) * dy) / lenSq));
    const px = a.x + t * dx;
    const py = a.y + t * dy;
    const distSq = (rx - px) * (rx - px) + (ry - py) * (ry - py);
    if (distSq <= tolSq) return true;
  }
  return false;
}

export interface IRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export function rectsIntersect(a: IRect, b: IRect): boolean {
  return a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;
}

export function isNodeInsideFrame(node: TBoardNode, frame: TBoardNode): boolean {
  if (node.id === frame.id || node.type === "frame") return false;
  const cx = node.x + node.width / 2;
  const cy = node.y + node.height / 2;
  return cx >= frame.x && cx <= frame.x + frame.width && cy >= frame.y && cy <= frame.y + frame.height;
}

export function getNodesBounds(nodes: TBoardNode[]): IRect | null {
  if (nodes.length === 0) return null;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const n of nodes) {
    minX = Math.min(minX, n.x);
    minY = Math.min(minY, n.y);
    maxX = Math.max(maxX, n.x + n.width);
    maxY = Math.max(maxY, n.y + n.height);
  }
  return { x: minX, y: minY, width: Math.max(1, maxX - minX), height: Math.max(1, maxY - minY) };
}

export function computeFitViewport(
  nodes: TBoardNode[],
  containerWidth: number,
  containerHeight: number,
  padding = 96
): IBoardViewport {
  const bounds = getNodesBounds(nodes);
  if (!bounds || containerWidth <= 0 || containerHeight <= 0) {
    return { x: 0, y: 0, zoom: 1 };
  }
  const availW = Math.max(100, containerWidth - padding * 2);
  const availH = Math.max(100, containerHeight - padding * 2);
  const zoom = clampZoom(Math.min(1.2, availW / bounds.width, availH / bounds.height));
  const cx = bounds.x + bounds.width / 2;
  const cy = bounds.y + bounds.height / 2;
  return {
    x: containerWidth / 2 - cx * zoom,
    y: containerHeight / 2 - cy * zoom,
    zoom,
  };
}

function escapeXml(str: string): string {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

export function exportBoardToSvg(
  nodes: TBoardNode[],
  edges: IBoardEdge[],
  linkedIssues: Record<string, IBoardLinkedIssue>
): string {
  const bounds = getNodesBounds(nodes) ?? { x: 0, y: 0, width: 800, height: 600 };
  const pad = 60;
  const vx = bounds.x - pad;
  const vy = bounds.y - pad;
  const vw = bounds.width + pad * 2;
  const vh = bounds.height + pad * 2;

  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const sorted = nodes.toSorted((a, b) => (a.zIndex ?? 1) - (b.zIndex ?? 1));

  const parts: string[] = [];
  parts.push(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vx} ${vy} ${vw} ${vh}" width="${Math.round(vw)}" height="${Math.round(vh)}" style="font-family: Inter, system-ui, sans-serif;">`
  );
  parts.push(`<rect x="${vx}" y="${vy}" width="${vw}" height="${vh}" fill="#F8FAFC" />`);

  for (const n of sorted) {
    if (n.type === "frame") {
      parts.push(
        `<rect x="${n.x}" y="${n.y}" width="${n.width}" height="${n.height}" rx="12" fill="${n.fill || "#FFFFFF"}" stroke="${n.stroke || "#CBD5E1"}" stroke-width="1.5" />`
      );
      parts.push(
        `<text x="${n.x + 12}" y="${n.y - 8}" font-size="13" font-weight="600" fill="#475569">${escapeXml(n.title)}</text>`
      );
    } else if (n.type === "sticky") {
      parts.push(
        `<rect x="${n.x}" y="${n.y}" width="${n.width}" height="${n.height}" rx="6" fill="${n.fill}" stroke="rgba(0,0,0,0.08)" />`
      );
      parts.push(
        `<text x="${n.x + 14}" y="${n.y + 28}" font-size="${n.fontSize ?? 14}" fill="#1E293B">${escapeXml(n.text.slice(0, 80))}</text>`
      );
    } else if (n.type === "shape") {
      const rx = n.shapeKind === "pill" ? n.height / 2 : n.shapeKind === "rounded" ? 12 : 2;
      if (n.shapeKind === "ellipse") {
        parts.push(
          `<ellipse cx="${n.x + n.width / 2}" cy="${n.y + n.height / 2}" rx="${n.width / 2}" ry="${n.height / 2}" fill="${n.fill}" stroke="${n.stroke}" stroke-width="${n.strokeWidth ?? 2}" />`
        );
      } else {
        parts.push(
          `<rect x="${n.x}" y="${n.y}" width="${n.width}" height="${n.height}" rx="${rx}" fill="${n.fill}" stroke="${n.stroke}" stroke-width="${n.strokeWidth ?? 2}" />`
        );
      }
      if (n.text) {
        parts.push(
          `<text x="${n.x + n.width / 2}" y="${n.y + n.height / 2 + 5}" text-anchor="middle" font-size="${n.fontSize ?? 14}" font-weight="600" fill="#0F172A">${escapeXml(n.text)}</text>`
        );
      }
    } else if (n.type === "text") {
      parts.push(
        `<text x="${n.x + 4}" y="${n.y + (n.fontSize ?? 20) + 4}" font-size="${n.fontSize ?? 20}" font-weight="${n.fontWeight === "bold" ? "700" : "500"}" fill="#0F172A">${escapeXml(n.text)}</text>`
      );
    } else if (n.type === "ticket") {
      const issue = linkedIssues[n.issueId];
      const ident = issue?.identifier || n.snapshot?.identifier || "TICKET";
      const title = issue?.name || n.snapshot?.name || "Work item";
      const stName = issue?.state_name || n.snapshot?.state_name || "Backlog";
      const stColor = issue?.state_color || n.snapshot?.state_color || "#3B82F6";
      parts.push(
        `<rect x="${n.x}" y="${n.y}" width="${n.width}" height="${n.height}" rx="10" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" />`
      );
      parts.push(
        `<text x="${n.x + 14}" y="${n.y + 24}" font-size="11" font-weight="600" fill="#64748B">${escapeXml(ident)}</text>`
      );
      parts.push(
        `<text x="${n.x + 14}" y="${n.y + 48}" font-size="14" font-weight="600" fill="#0F172A">${escapeXml(title.slice(0, 48))}</text>`
      );
      parts.push(
        `<rect x="${n.x + 14}" y="${n.y + n.height - 32}" width="96" height="20" rx="5" fill="${stColor}" fill-opacity="0.16" />`
      );
      parts.push(
        `<text x="${n.x + 22}" y="${n.y + n.height - 18}" font-size="11" font-weight="600" fill="${stColor}">${escapeXml(stName)}</text>`
      );
    } else if (n.type === "draw" && n.points.length > 0) {
      const absPoints = n.points.map((p) => ({ x: p.x + n.x, y: p.y + n.y }));
      parts.push(
        `<path d="${buildFreehandPath(absPoints)}" fill="none" stroke="${n.stroke}" stroke-width="${n.strokeWidth}" stroke-linecap="round" stroke-linejoin="round" />`
      );
    }
  }

  for (const edge of edges) {
    const pts = resolveEdgeEndpoints(edge, nodeMap);
    if (!pts) continue;
    const { path } = buildEdgePath(pts.from, pts.to, edge.curve, pts.fromAnchor, pts.toAnchor);
    const dash =
      edge.strokeStyle === "dashed"
        ? ' stroke-dasharray="8 6"'
        : edge.strokeStyle === "dotted"
          ? ' stroke-dasharray="2 5"'
          : "";
    parts.push(
      `<path d="${path}" fill="none" stroke="${edge.color}" stroke-width="${edge.strokeWidth}"${dash} stroke-linecap="round" />`
    );
  }

  for (const n of nodes) {
    if (n.type !== "arch") continue;
    const accent = n.accentColor || n.stroke || "#3B82F6";
    const safeLabel = (n.label || "Service").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const safeSub = (n.sublabel || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const safeProv = (n.badge || n.provider || "").toUpperCase();
    parts.push(
      `<g>`,
      `<rect x="${n.x}" y="${n.y}" width="${n.width}" height="${n.height}" rx="12" fill="${n.fill || "#FFFFFF"}" stroke="${accent}" stroke-width="1.6" />`,
      `<rect x="${n.x}" y="${n.y}" width="5" height="${n.height}" rx="2" fill="${accent}" />`,
      `<text x="${n.x + 18}" y="${n.y + 34}" font-family="Inter, sans-serif" font-size="13" font-weight="600" fill="#0F172A">${safeLabel}</text>`,
      safeSub
        ? `<text x="${n.x + 18}" y="${n.y + 54}" font-family="Inter, sans-serif" font-size="11" fill="#64748B">${safeSub}</text>`
        : "",
      safeProv
        ? `<text x="${n.x + n.width - 12}" y="${n.y + 22}" text-anchor="end" font-family="Inter, sans-serif" font-size="9" font-weight="700" fill="${accent}">${safeProv}</text>`
        : "",
      `</g>`
    );
  }

  parts.push("</svg>");
  return parts.join("\n");
}

/** Rasterize exported board SVG onto a 2x HiDPI canvas and download a sharp PNG image. */
export async function exportBoardToPng(nodes: TBoardNode[], edges: IBoardEdge[], filename: string): Promise<void> {
  const svgMarkup = exportBoardToSvg(nodes, edges);
  const viewBoxMatch = svgMarkup.match(/viewBox="([^"]+)"/);
  const parts = (viewBoxMatch?.[1] || "0 0 1200 800").split(/\s+/).map(Number);
  const w = Math.max(400, Math.min(4096, Math.round(parts[2] || 1200)));
  const h = Math.max(300, Math.min(4096, Math.round(parts[3] || 800)));

  const svgBlob = new Blob([svgMarkup], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(svgBlob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.addEventListener("load", () => resolve(el));
      el.addEventListener("error", () => reject(new Error("Could not render PNG")));
      el.src = url;
    });
    const scale = 2;
    const canvas = document.createElement("canvas");
    canvas.width = w * scale;
    canvas.height = h * scale;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas context unavailable");
    ctx.scale(scale, scale);
    ctx.fillStyle = "#F8FAFC";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(img, 0, 0, w, h);

    const pngUrl = canvas.toDataURL("image/png");
    const link = document.createElement("a");
    link.href = pngUrl;
    link.download = filename;
    link.click();
  } finally {
    URL.revokeObjectURL(url);
  }
}
