/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type TBoardTool =
  | "select"
  | "hand"
  | "sticky"
  | "shape"
  | "text"
  | "connector"
  | "frame"
  | "draw"
  | "eraser"
  | "ticket";

export type TPenStyle = "pen" | "highlighter";

export type TShapeKind =
  | "rectangle"
  | "rounded"
  | "ellipse"
  | "diamond"
  | "pill"
  | "triangle"
  | "hexagon"
  | "cylinder"
  | "parallelogram";

export type TBoardVisibility = "private" | "public";

export type TStrokeStyle = "solid" | "dashed" | "dotted";
export type TTextAlign = "left" | "center" | "right";
export type TAnchorSide = "top" | "right" | "bottom" | "left";
export type TConnectorCurve = "curved" | "straight" | "elbow";
export type TBoardRenderStyle = "clean" | "sketch";
export type TArchProvider = "aws" | "azure" | "gcp" | "oracle" | "enterprise" | "data" | "containers" | "infra" | "ai";

export interface IBoardViewport {
  x: number;
  y: number;
  zoom: number;
}

export interface IBoardPoint {
  x: number;
  y: number;
  /** Stylus pressure in [0, 1] when captured from Apple Pencil / pen input */
  p?: number;
}

export interface IBoardNodeBase {
  id: string;
  type: "sticky" | "shape" | "text" | "frame" | "ticket" | "draw" | "arch" | "embed";
  x: number;
  y: number;
  width: number;
  height: number;
  zIndex?: number;
  locked?: boolean;
  fill?: string;
  stroke?: string;
  strokeWidth?: number;
  strokeStyle?: TStrokeStyle;
  opacity?: number;
  fontSize?: number;
  fontWeight?: "normal" | "semibold" | "bold";
  textAlign?: TTextAlign;
  textColor?: string;
}

export interface IStickyNode extends IBoardNodeBase {
  type: "sticky";
  text: string;
  fill: string;
}

export interface IShapeNode extends IBoardNodeBase {
  type: "shape";
  shapeKind: TShapeKind;
  text: string;
  fill: string;
  stroke: string;
}

export interface ITextNode extends IBoardNodeBase {
  type: "text";
  text: string;
}

export interface IFrameNode extends IBoardNodeBase {
  type: "frame";
  title: string;
  fill: string;
  badge?: string;
}

export interface ITicketSnapshot {
  identifier: string;
  name: string;
  project_id: string;
  project_name: string;
  project_identifier: string;
  priority: string;
  state_name: string;
  state_color: string;
  state_group: string;
}

export interface ITicketNode extends IBoardNodeBase {
  type: "ticket";
  issueId: string;
  projectId: string;
  snapshot?: ITicketSnapshot;
}

export interface IDrawNode extends IBoardNodeBase {
  type: "draw";
  /** Points relative to (x, y), optionally carrying stylus pressure p */
  points: IBoardPoint[];
  stroke: string;
  strokeWidth: number;
  penStyle?: TPenStyle;
}

export interface IArchNode extends IBoardNodeBase {
  type: "arch";
  iconKey: string;
  label: string;
  sublabel?: string;
  provider: TArchProvider;
  badge?: string;
  accentColor?: string;
}

export interface IEmbedNode extends IBoardNodeBase {
  type: "embed";
  sourceBoardId: string;
  title?: string;
}

export type TBoardNode =
  | IStickyNode
  | IShapeNode
  | ITextNode
  | IFrameNode
  | ITicketNode
  | IDrawNode
  | IArchNode
  | IEmbedNode;

export interface IBoardEdge {
  id: string;
  fromNodeId?: string;
  fromAnchor?: TAnchorSide;
  fromPoint?: IBoardPoint;
  toNodeId?: string;
  toAnchor?: TAnchorSide;
  toPoint?: IBoardPoint;
  color: string;
  strokeWidth: number;
  strokeStyle: TStrokeStyle;
  curve: TConnectorCurve;
  endArrow: boolean;
  startArrow?: boolean;
  label?: string;
}

export interface IBoardCanvasData {
  version: number;
  nodes: TBoardNode[];
  edges: IBoardEdge[];
  viewport?: IBoardViewport;
  renderStyle?: TBoardRenderStyle;
}

export interface IBoardThumbnailSummary {
  node_count: number;
  edge_count?: number;
  ticket_count: number;
  sticky_count: number;
  frame_count: number;
  colors: string[];
}

export interface IBoardIssueAssignee {
  id: string;
  display_name: string;
  avatar_url: string;
}

export interface IBoardLinkedIssue {
  id: string;
  name: string;
  sequence_id: number;
  identifier: string;
  project_id: string;
  project_name: string;
  project_identifier: string;
  priority: string;
  state_id: string | null;
  state_name: string;
  state_color: string;
  state_group: string;
  start_date: string | null;
  target_date: string | null;
  assignees: IBoardIssueAssignee[];
}

export interface IBoardProjectStateOption {
  id: string;
  name: string;
  color: string;
  group: string;
  default?: boolean;
}

export interface IBoardProjectOption {
  id: string;
  name: string;
  identifier: string;
  states: IBoardProjectStateOption[];
}

export interface IBoardSummary {
  id: string;
  name: string;
  description: string;
  icon_color: string;
  template_key: string;
  project_id: string | null;
  project_name: string | null;
  project_identifier: string | null;
  is_starred: boolean;
  is_public: boolean;
  visibility: TBoardVisibility;
  is_owner: boolean;
  can_change_visibility?: boolean;
  thumbnail_summary: IBoardThumbnailSummary;
  created_at: string | null;
  updated_at: string | null;
  created_by_id: string | null;
  created_by_name: string | null;
  updated_by_name: string | null;
}

export interface IBoardEmbeddedSnapshot {
  id: string;
  name: string;
  icon_color: string;
  updated_at: string | null;
  renderStyle?: TBoardRenderStyle;
  nodes: TBoardNode[];
  edges: IBoardEdge[];
}

export interface IBoardDetail extends IBoardSummary {
  data: IBoardCanvasData;
  linked_issues: Record<string, IBoardLinkedIssue>;
  project_states: Record<string, IBoardProjectStateOption[]>;
  embedded_boards?: Record<string, IBoardEmbeddedSnapshot>;
}

export const STICKY_COLORS = [
  { name: "Sunny Yellow", fill: "#FEF08A", border: "#EAB308", text: "#422006" },
  { name: "Soft Peach", fill: "#FED7AA", border: "#F97316", text: "#431407" },
  { name: "Rose Pink", fill: "#FBCFE8", border: "#EC4899", text: "#500724" },
  { name: "Lavender", fill: "#DDD6FE", border: "#8B5CF6", text: "#2E1065" },
  { name: "Sky Blue", fill: "#BAE6FD", border: "#0EA5E9", text: "#082F49" },
  { name: "Mint Green", fill: "#BBF7D0", border: "#22C55E", text: "#052E16" },
  { name: "Warm Lime", fill: "#D9F99D", border: "#84CC16", text: "#1A2E05" },
  { name: "Cloud Gray", fill: "#E5E7EB", border: "#9CA3AF", text: "#111827" },
] as const;

export const SHAPE_FILL_COLORS = [
  "#FFFFFF",
  "#EFF6FF",
  "#FEF3C7",
  "#DCFCE7",
  "#FCE7F3",
  "#EDE9FE",
  "#FEE2E2",
  "#F3F4F6",
  "transparent",
] as const;

export const STROKE_COLORS = [
  "#1E293B",
  "#3B82F6",
  "#8B5CF6",
  "#10B981",
  "#F59E0B",
  "#EF4444",
  "#EC4899",
  "#64748B",
] as const;

export const BOARD_ICON_COLORS = [
  "#3F76FF",
  "#7C3AED",
  "#0EA5E9",
  "#10B981",
  "#F59E0B",
  "#EC4899",
  "#EF4444",
  "#14B8A6",
] as const;
