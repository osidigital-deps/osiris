/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { IBoardEdge, TBoardNode } from "../types";
import { BOARD_TEMPLATES } from "../templates";
import {
  buildEdgePath,
  buildFreehandPath,
  buildVariableWidthStrokePath,
  computeFitViewport,
  exportBoardToSvg,
  findClosestAnchor,
  getAnchorPoint,
  isNodeInsideFrame,
  isPointNearDrawNode,
  resolveEdgeEndpoints,
  screenToCanvas,
} from "./canvas-utils";

describe("board canvas utilities", () => {
  it("converts screen coordinates to canvas coordinates accurately", () => {
    const pt = screenToCanvas(350, 250, { left: 50, top: 50 }, { x: 100, y: 100, zoom: 2 });
    expect(pt).toEqual({ x: 100, y: 50 });
  });

  it("computes anchor points and finds closest anchor side", () => {
    const node: TBoardNode = {
      id: "n1",
      type: "sticky",
      x: 100,
      y: 200,
      width: 200,
      height: 100,
      fill: "#FEF08A",
      text: "Hello",
    };
    expect(getAnchorPoint(node, "right")).toEqual({ x: 300, y: 250 });
    expect(findClosestAnchor(node, { x: 400, y: 250 })).toBe("right");
    expect(findClosestAnchor(node, { x: 200, y: 120 })).toBe("top");
  });

  it("resolves connected edges and builds smooth curved/elbow/straight paths", () => {
    const a: TBoardNode = {
      id: "a",
      type: "shape",
      shapeKind: "rounded",
      x: 0,
      y: 0,
      width: 100,
      height: 60,
      fill: "#fff",
      stroke: "#000",
      text: "A",
    };
    const b: TBoardNode = {
      id: "b",
      type: "shape",
      shapeKind: "rounded",
      x: 300,
      y: 0,
      width: 100,
      height: 60,
      fill: "#fff",
      stroke: "#000",
      text: "B",
    };
    const edge: IBoardEdge = {
      id: "e1",
      fromNodeId: "a",
      toNodeId: "b",
      color: "#333",
      strokeWidth: 2,
      strokeStyle: "solid",
      curve: "curved",
      endArrow: true,
    };
    const resolved = resolveEdgeEndpoints(
      edge,
      new Map([
        ["a", a],
        ["b", b],
      ])
    );
    expect(resolved?.fromAnchor).toBe("right");
    expect(resolved?.toAnchor).toBe("left");
    const curved = buildEdgePath(resolved!.from, resolved!.to, "curved", "right", "left");
    expect(curved.path.startsWith("M ")).toBe(true);
    expect(curved.midpoint.x).toBeCloseTo(200, 1);

    const elbow = buildEdgePath(resolved!.from, resolved!.to, "elbow", "right", "left");
    expect(elbow.path).toContain("L ");
  });

  it("generates smooth freehand and pressure-sensitive Apple Pencil ink polygons", () => {
    const pts = [
      { x: 0, y: 0, p: 0.2 },
      { x: 20, y: 5, p: 0.7 },
      { x: 40, y: 12, p: 0.9 },
      { x: 60, y: 20, p: 0.3 },
    ];
    expect(buildFreehandPath(pts)).toContain("Q ");
    const ribbon = buildVariableWidthStrokePath(pts, 4);
    expect(ribbon).not.toBeNull();
    expect(ribbon!.endsWith("Z")).toBe(true);

    // Mouse points without pressure gracefully fall back to null (uniform stroke)
    expect(
      buildVariableWidthStrokePath(
        [
          { x: 0, y: 0 },
          { x: 10, y: 10 },
          { x: 20, y: 20 },
        ],
        4
      )
    ).toBeNull();
  });

  it("detects stroke hits for the eraser tool", () => {
    const strokeNode: TBoardNode = {
      id: "d1",
      type: "draw",
      x: 100,
      y: 100,
      width: 100,
      height: 10,
      points: [
        { x: 0, y: 0 },
        { x: 100, y: 0 },
      ],
      stroke: "#000",
      strokeWidth: 4,
    };
    expect(isPointNearDrawNode({ x: 150, y: 105 }, strokeNode, 12)).toBe(true);
    expect(isPointNearDrawNode({ x: 150, y: 150 }, strokeNode, 12)).toBe(false);
  });

  it("detects frame containment and computes fit viewport & SVG export", () => {
    const frame: TBoardNode = {
      id: "f1",
      type: "frame",
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      title: "Sprint 1",
      fill: "#fff",
    };
    const sticky: TBoardNode = {
      id: "s1",
      type: "sticky",
      x: 40,
      y: 40,
      width: 120,
      height: 120,
      fill: "#FEF08A",
      text: "Ship Boards",
    };
    expect(isNodeInsideFrame(sticky, frame)).toBe(true);
    const vp = computeFitViewport([frame, sticky], 1200, 800);
    expect(vp.zoom).toBeGreaterThan(0.15);
    expect(vp.zoom).toBeLessThanOrEqual(1.2);

    const svg = exportBoardToSvg([frame, sticky], [], {});
    expect(svg).toContain("<svg");
    expect(svg).toContain("Sprint 1");
    expect(svg).toContain("Ship Boards");
  });

  it("provides valid starter templates", () => {
    expect(BOARD_TEMPLATES.length).toBeGreaterThanOrEqual(5);
    for (const tpl of BOARD_TEMPLATES) {
      const data = tpl.createData();
      expect(data.version).toBe(1);
      expect(Array.isArray(data.nodes)).toBe(true);
      expect(Array.isArray(data.edges)).toBe(true);
    }
  });
});
