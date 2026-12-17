/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { IArchNode, IBoardEdge, IFrameNode, TBoardNode } from "../types";
import { getArchIconSpec } from "./arch-icons";
import { generateId } from "./canvas-utils";

export interface IAlignmentGuide {
  orientation: "v" | "h";
  position: number;
  start: number;
  end: number;
}

export interface IParsedDiagramSpec {
  nodes: TBoardNode[];
  edges: IBoardEdge[];
  direction: "LR" | "TB";
}

function sortedCopy<T>(items: T[], compareFn: (a: T, b: T) => number): T[] {
  return Reflect.apply(Array.prototype.sort, [...items], [compareFn]) as T[];
}

function hashSeed(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function seededOffset(seed: number, step: number, amplitude: number): number {
  const x = Math.sin(seed * 0.001 + step * 12.9898) * 43758.5453;
  const frac = x - Math.floor(x);
  return (frac * 2 - 1) * amplitude;
}

/** Generate an Excalidraw-style organic hand-drawn rounded rectangle SVG path. */
export function buildSketchRectPath(id: string, width: number, height: number, radius = 10, pass = 0): string {
  const seed = hashSeed(`${id}-${pass}`);
  const r = Math.min(radius, width / 4, height / 4);
  const pad = 2;
  const x0 = pad;
  const y0 = pad;
  const x1 = Math.max(x0 + 4, width - pad);
  const y1 = Math.max(y0 + 4, height - pad);
  const mx = (x0 + x1) / 2;
  const my = (y0 + y1) / 2;
  const j = (step: number, amp = 1.6) => seededOffset(seed, step, amp);

  return [
    `M ${x0 + r + j(1)} ${y0 + j(2)}`,
    `Q ${mx + j(3, 2.2)} ${y0 + j(4, 1.8)} ${x1 - r + j(5)} ${y0 + j(6)}`,
    `Q ${x1 + j(7, 1.2)} ${y0 + j(8, 1.2)} ${x1 + j(9)} ${y0 + r + j(10)}`,
    `Q ${x1 + j(11, 1.8)} ${my + j(12, 2.2)} ${x1 + j(13)} ${y1 - r + j(14)}`,
    `Q ${x1 + j(15, 1.2)} ${y1 + j(16, 1.2)} ${x1 - r + j(17)} ${y1 + j(18)}`,
    `Q ${mx + j(19, 2.2)} ${y1 + j(20, 1.8)} ${x0 + r + j(21)} ${y1 + j(22)}`,
    `Q ${x0 + j(23, 1.2)} ${y1 + j(24, 1.2)} ${x0 + j(25)} ${y1 - r + j(26)}`,
    `Q ${x0 + j(27, 1.8)} ${my + j(28, 2.2)} ${x0 + j(29)} ${y0 + r + j(30)}`,
    `Q ${x0 + j(31, 1.2)} ${y0 + j(32, 1.2)} ${x0 + r + j(33)} ${y0 + j(34)}`,
  ].join(" ");
}

/** Smart Lucidchart/Figma alignment snapping while dragging a node. */
export function computeAlignmentGuides(
  dragRect: { x: number; y: number; width: number; height: number },
  otherNodes: TBoardNode[],
  threshold = 6
): { x: number; y: number; guides: IAlignmentGuide[] } {
  const candidates = otherNodes.filter((n) => n.type !== "draw");
  if (candidates.length === 0) return { x: dragRect.x, y: dragRect.y, guides: [] };

  let bestDx = threshold + 1;
  let snappedX = dragRect.x;
  let vGuide: IAlignmentGuide | null = null;

  let bestDy = threshold + 1;
  let snappedY = dragRect.y;
  let hGuide: IAlignmentGuide | null = null;

  const dragXPoints = [
    { val: dragRect.x, offset: 0 },
    { val: dragRect.x + dragRect.width / 2, offset: dragRect.width / 2 },
    { val: dragRect.x + dragRect.width, offset: dragRect.width },
  ];
  const dragYPoints = [
    { val: dragRect.y, offset: 0 },
    { val: dragRect.y + dragRect.height / 2, offset: dragRect.height / 2 },
    { val: dragRect.y + dragRect.height, offset: dragRect.height },
  ];

  for (const other of candidates) {
    const oXs = [other.x, other.x + other.width / 2, other.x + other.width];
    for (const dp of dragXPoints) {
      for (const ox of oXs) {
        const diff = Math.abs(dp.val - ox);
        if (diff < bestDx) {
          bestDx = diff;
          snappedX = ox - dp.offset;
          vGuide = {
            orientation: "v",
            position: ox,
            start: Math.min(dragRect.y, other.y) - 24,
            end: Math.max(dragRect.y + dragRect.height, other.y + other.height) + 24,
          };
        }
      }
    }

    const oYs = [other.y, other.y + other.height / 2, other.y + other.height];
    for (const dp of dragYPoints) {
      for (const oy of oYs) {
        const diff = Math.abs(dp.val - oy);
        if (diff < bestDy) {
          bestDy = diff;
          snappedY = oy - dp.offset;
          hGuide = {
            orientation: "h",
            position: oy,
            start: Math.min(dragRect.x, other.x) - 24,
            end: Math.max(dragRect.x + dragRect.width, other.x + other.width) + 24,
          };
        }
      }
    }
  }

  const guides: IAlignmentGuide[] = [];
  if (vGuide && bestDx <= threshold) guides.push(vGuide);
  if (hGuide && bestDy <= threshold) guides.push(hGuide);
  return { x: Math.round(snappedX), y: Math.round(snappedY), guides };
}

/** Topological layered auto-layout (LR or TB) that also cleanly resizes enclosing group frames. */
export function autoLayoutArchitecture(
  inputNodes: TBoardNode[],
  inputEdges: IBoardEdge[],
  direction: "LR" | "TB" = "LR",
  groupMembership?: Map<string, string>
): { nodes: TBoardNode[]; edges: IBoardEdge[] } {
  const frames = inputNodes.filter((n): n is IFrameNode => n.type === "frame");
  const drawNodes = inputNodes.filter((n) => n.type === "draw");
  const layoutNodes = inputNodes.filter((n) => n.type !== "frame" && n.type !== "draw");

  if (layoutNodes.length === 0) {
    return { nodes: inputNodes, edges: inputEdges };
  }

  // Infer frame membership geometrically when not explicitly provided
  const memberFrame = new Map<string, string>();
  if (groupMembership) {
    for (const [nid, fid] of groupMembership.entries()) memberFrame.set(nid, fid);
  } else {
    for (const node of layoutNodes) {
      const cx = node.x + node.width / 2;
      const cy = node.y + node.height / 2;
      const enclosing = sortedCopy(
        frames.filter((f) => cx >= f.x && cx <= f.x + f.width && cy >= f.y && cy <= f.y + f.height),
        (a, b) => a.width * a.height - b.width * b.height
      );
      if (enclosing[0]) memberFrame.set(node.id, enclosing[0].id);
    }
  }

  const ids = new Set(layoutNodes.map((n) => n.id));
  const outgoing = new Map<string, string[]>();
  const inDegree = new Map<string, number>();
  for (const n of layoutNodes) {
    outgoing.set(n.id, []);
    inDegree.set(n.id, 0);
  }

  for (const e of inputEdges) {
    if (e.fromNodeId && e.toNodeId && ids.has(e.fromNodeId) && ids.has(e.toNodeId) && e.fromNodeId !== e.toNodeId) {
      outgoing.get(e.fromNodeId)?.push(e.toNodeId);
      inDegree.set(e.toNodeId, (inDegree.get(e.toNodeId) ?? 0) + 1);
    }
  }

  // Kahn's algorithm with longest-path layer assignment (cycle-safe)
  const layer = new Map<string, number>();
  const queue: string[] = [];
  for (const n of layoutNodes) {
    if ((inDegree.get(n.id) ?? 0) === 0) {
      queue.push(n.id);
      layer.set(n.id, 0);
    }
  }
  const visited = new Set<string>();
  while (queue.length > 0) {
    const curr = queue.shift();
    if (!curr || visited.has(curr)) continue;
    visited.add(curr);
    const currLayer = layer.get(curr) ?? 0;
    for (const nxt of outgoing.get(curr) ?? []) {
      layer.set(nxt, Math.max(layer.get(nxt) ?? 0, currLayer + 1));
      const rem = (inDegree.get(nxt) ?? 1) - 1;
      inDegree.set(nxt, rem);
      if (rem <= 0 && !visited.has(nxt)) queue.push(nxt);
    }
  }
  // Assign any cyclic/disconnected nodes neatly
  for (const n of layoutNodes) {
    if (!layer.has(n.id)) layer.set(n.id, 0);
  }

  // Group nodes by layer; sort within each layer by frame id so grouped items sit together
  const buckets = new Map<number, TBoardNode[]>();
  for (const n of layoutNodes) {
    const l = layer.get(n.id) ?? 0;
    const arr = buckets.get(l) ?? [];
    arr.push(n);
    buckets.set(l, arr);
  }

  const sortedLayers = sortedCopy(Array.from(buckets.keys()), (a, b) => a - b);
  const gapX = direction === "LR" ? 110 : 76;
  const gapY = direction === "LR" ? 64 : 100;
  const startX = 120;
  const startY = 120;

  const positioned = new Map<string, TBoardNode>();
  let cursorPrimary = direction === "LR" ? startX : startY;

  for (const l of sortedLayers) {
    const list = sortedCopy(buckets.get(l) ?? [], (a, b) => {
      const fa = memberFrame.get(a.id) ?? "";
      const fb = memberFrame.get(b.id) ?? "";
      return fa.localeCompare(fb);
    });
    let maxPrimarySize = 0;
    let cursorSecondary = direction === "LR" ? startY : startX;

    for (const node of list) {
      if (direction === "LR") {
        positioned.set(node.id, { ...node, x: Math.round(cursorPrimary), y: Math.round(cursorSecondary) });
        maxPrimarySize = Math.max(maxPrimarySize, node.width);
        cursorSecondary += node.height + gapY;
      } else {
        positioned.set(node.id, { ...node, x: Math.round(cursorSecondary), y: Math.round(cursorPrimary) });
        maxPrimarySize = Math.max(maxPrimarySize, node.height);
        cursorSecondary += node.width + gapX;
      }
    }
    cursorPrimary += maxPrimarySize + (direction === "LR" ? gapX : gapY);
  }

  // Fit frames cleanly around their member nodes
  const updatedFrames: IFrameNode[] = [];
  for (const frame of frames) {
    const children = layoutNodes
      .filter((n) => memberFrame.get(n.id) === frame.id)
      .map((n) => positioned.get(n.id) || n);
    if (children.length === 0) {
      updatedFrames.push(frame);
      continue;
    }
    const minX = Math.min(...children.map((c) => c.x));
    const minY = Math.min(...children.map((c) => c.y));
    const maxX = Math.max(...children.map((c) => c.x + c.width));
    const maxY = Math.max(...children.map((c) => c.y + c.height));
    updatedFrames.push({
      ...frame,
      x: Math.round(minX - 36),
      y: Math.round(minY - 48),
      width: Math.round(maxX - minX + 72),
      height: Math.round(maxY - minY + 84),
    });
  }

  // Update edge anchors to follow flow direction cleanly
  const updatedEdges = inputEdges.map((edge) => {
    const from = edge.fromNodeId ? positioned.get(edge.fromNodeId) : undefined;
    const to = edge.toNodeId ? positioned.get(edge.toNodeId) : undefined;
    if (!from || !to) return edge;
    const dx = to.x + to.width / 2 - (from.x + from.width / 2);
    const dy = to.y + to.height / 2 - (from.y + from.height / 2);
    const horizontal = Math.abs(dx) >= Math.abs(dy);
    return {
      ...edge,
      curve: "elbow" as const,
      fromAnchor: horizontal
        ? dx >= 0
          ? ("right" as const)
          : ("left" as const)
        : dy >= 0
          ? ("bottom" as const)
          : ("top" as const),
      toAnchor: horizontal
        ? dx >= 0
          ? ("left" as const)
          : ("right" as const)
        : dy >= 0
          ? ("top" as const)
          : ("bottom" as const),
    };
  });

  const finalNodes: TBoardNode[] = [
    ...updatedFrames,
    ...layoutNodes.map((n) => positioned.get(n.id) || n),
    ...drawNodes,
  ];
  return { nodes: finalNodes, edges: updatedEdges };
}

function guessIconKeyFromText(text: string): string {
  const lower = text.toLowerCase();
  if (/snowflake|snowpark|cortex/.test(lower)) return "snowflake";
  if (/databricks|delta\s*lake|spark/.test(lower)) return "databricks";
  if (/mulesoft|anypoint/.test(lower)) return "salesforce-mulesoft";
  if (/salesforce|sfdc|agentforce/.test(lower)) return "salesforce";
  if (/netsuite/.test(lower)) return "oracle-netsuite";
  if (/oracle.*erp|fusion\s*erp/.test(lower)) return "oracle-erp";
  if (/oracle.*oic|oracle\s*integration/.test(lower)) return "oracle-oic";
  if (/oracle.*oke/.test(lower)) return "oracle-oke";
  if (/oci\b|oracle\s*cloud/.test(lower)) return "oracle-oci";
  if (/oracle/.test(lower)) return "oracle-db";
  if (/\bsap\b|s\/?4hana/.test(lower)) return "sap";
  if (/servicenow|itsm/.test(lower)) return "servicenow";
  if (/workday/.test(lower)) return "workday";
  if (/dynamics\s*365/.test(lower)) return "dynamics365";
  if (/power\s*bi|tableau|looker/.test(lower)) return "powerbi";
  if (/teams|m365|sharepoint|outlook/.test(lower)) return "m365-teams";
  if (/slack/.test(lower)) return "slack";
  if (/stripe|payment/.test(lower)) return "stripe";
  if (/plane|jira/.test(lower)) return "jira-plane";
  if (/azure.*aks/.test(lower)) return "azure-aks";
  if (/azure.*function/.test(lower)) return "azure-functions";
  if (/azure.*openai|ai\s*foundry/.test(lower)) return "azure-openai";
  if (/azure.*cosmos|cosmos\s*db/.test(lower)) return "azure-cosmos";
  if (/azure.*apim|api\s*management/.test(lower)) return "azure-apim";
  if (/front\s*door/.test(lower)) return "azure-frontdoor";
  if (/entra|azure\s*ad/.test(lower)) return "azure-entra";
  if (/fabric|synapse|data\s*factory/.test(lower)) return "azure-synapse";
  if (/blob|adls/.test(lower)) return "azure-blob";
  if (/service\s*bus|event\s*hub/.test(lower)) return "azure-servicebus";
  if (/azure.*sql/.test(lower)) return "azure-sql";
  if (/bigquery/.test(lower)) return "gcp-bigquery";
  if (/cloud\s*run/.test(lower)) return "gcp-cloudrun";
  if (/vertex\s*ai/.test(lower)) return "gcp-vertex";
  if (/\bgke\b/.test(lower)) return "gcp-gke";
  if (/apigee/.test(lower)) return "gcp-apigee";
  if (/pub\/?sub/.test(lower)) return "gcp-pubsub";
  if (/docker|container/.test(lower)) return "docker";
  if (/helm|argocd/.test(lower)) return "helm";
  if (/terraform|cdk|cloudformation/.test(lower)) return "terraform";
  if (/prometheus|grafana|datadog|otel/.test(lower)) return "prometheus";
  if (/istio|mesh|envoy/.test(lower)) return "k8s-service";
  if (/ingress|nginx|traefik/.test(lower)) return "k8s-ingress";
  if (/cloudfront|cdn/.test(lower)) return "aws-cloudfront";
  if (/route\s*53|\bdns\b|cloudflare/.test(lower)) return "aws-route53";
  if (/api\s*gateway|apigw/.test(lower)) return "aws-apigw";
  if (/transit\s*gateway|nat\s*gateway|privatelink/.test(lower)) return "aws-vpc-gw";
  if (/vpn|direct\s*connect|expressroute/.test(lower)) return "vpn-gateway";
  if (/load\s*balanc|alb|nlb|elb/.test(lower)) return "aws-alb";
  if (/lambda|serverless|function/.test(lower)) return "aws-lambda";
  if (/fargate|ecs/.test(lower)) return "aws-ecs";
  if (/eks/.test(lower)) return "aws-eks";
  if (/kubernetes|k8s/.test(lower)) return "kubernetes";
  if (/ec2|vm|compute/.test(lower)) return "aws-ec2";
  if (/\bs3\b|bucket|object\s*storage/.test(lower)) return "aws-s3";
  if (/redshift/.test(lower)) return "aws-redshift";
  if (/dynamo/.test(lower)) return "aws-dynamodb";
  if (/aurora|rds/.test(lower)) return "aws-rds";
  if (/mongo/.test(lower)) return "mongodb";
  if (/mysql|mariadb/.test(lower)) return "mysql";
  if (/postgres|sql|database|\bdb\b/.test(lower)) return "postgres";
  if (/elasticache|redis|valkey|cache/.test(lower)) return "redis";
  if (/sqs/.test(lower)) return "aws-sqs";
  if (/sns/.test(lower)) return "aws-sns";
  if (/eventbridge/.test(lower)) return "aws-eventbridge";
  if (/kinesis|firehose/.test(lower)) return "aws-kinesis";
  if (/rabbitmq|activemq|queue/.test(lower)) return "message-queue";
  if (/kafka|confluent|stream/.test(lower)) return "kafka";
  if (/airflow|dbt|etl|fivetran/.test(lower)) return "airflow";
  if (/sagemaker/.test(lower)) return "aws-sagemaker";
  if (/bedrock|claude/.test(lower)) return "aws-bedrock";
  if (/openai|gpt/.test(lower)) return "openai-model";
  if (/gemini/.test(lower)) return "gemini-model";
  if (/guardrail/.test(lower)) return "guardrails";
  if (/agent|copilot|bot|llm/.test(lower)) return "llm-agent";
  if (/mcp/.test(lower)) return "mcp-server";
  if (/vector|pinecone|qdrant|rag|embed/.test(lower)) return "vector-db";
  if (/opensearch|elastic/.test(lower)) return "elasticsearch";
  if (/cognito|iam/.test(lower)) return "aws-cognito";
  if (/kms|secret|vault/.test(lower)) return "aws-kms";
  if (/waf|firewall|shield/.test(lower)) return "aws-waf";
  if (/cloudwatch|log|metric/.test(lower)) return "aws-cloudwatch";
  if (/step\s*function|workflow/.test(lower)) return "aws-stepfunctions";
  if (/warehouse|lakehouse/.test(lower)) return "data-warehouse";
  if (/on.?prem|datacenter|mainframe/.test(lower)) return "on-prem-server";
  if (/mobile|ios|android/.test(lower)) return "client-mobile";
  if (/browser|web|react|frontend|ui|client/.test(lower)) return "client-web";
  if (/user|customer|team|admin/.test(lower)) return "users";
  if (/worker|celery|cron|job/.test(lower)) return "worker";
  if (/webhook|external/.test(lower)) return "webhook";
  return "api-server";
}

function sanitizeId(raw: string): string {
  return (
    raw
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 28) || "node"
  );
}

/**
 * Parse Eraser-style Diagram-as-Code OR Mermaid flowchart syntax into auto-laid-out Plane architecture nodes & edges.
 *
 * Supported Eraser DSL examples:
 *   direction LR
 *   group "AWS Cloud" {
 *     apigw [icon: aws-apigw, label: "API Gateway", sub: "REST / JWT"]
 *     fn [icon: aws-lambda, label: "Order Handler", sub: "Python 3.12"]
 *   }
 *   client [icon: client-web, label: "Web Client"]
 *   client > apigw: HTTPS
 *   apigw > fn: Invoke
 *   fn -.-> db: Async Write
 *
 * Supported Mermaid examples:
 *   flowchart LR
 *   subgraph AWS VPC
 *     A[API Gateway] -->|HTTPS| B[AWS Lambda]
 *     B -.->|SQL| C[(PostgreSQL)]
 *   end
 */
export function parseDiagramCode(source: string): IParsedDiagramSpec {
  const lines = source.split(/\r?\n/);
  let direction: "LR" | "TB" = "LR";

  const nodeByAlias = new Map<string, IArchNode>();
  const frames: IFrameNode[] = [];
  const groupMembership = new Map<string, string>();
  const edges: IBoardEdge[] = [];
  const groupStack: IFrameNode[] = [];

  const FRAME_PALETTE = [
    { fill: "rgba(239, 246, 255, 0.52)", stroke: "#60A5FA" },
    { fill: "rgba(240, 253, 244, 0.55)", stroke: "#4ADE80" },
    { fill: "rgba(255, 247, 237, 0.55)", stroke: "#FB923C" },
    { fill: "rgba(245, 243, 255, 0.55)", stroke: "#A78BFA" },
    { fill: "rgba(240, 253, 250, 0.55)", stroke: "#2DD4BF" },
  ];

  const ensureNode = (
    alias: string,
    explicitLabel?: string,
    explicitIcon?: string,
    explicitSub?: string
  ): IArchNode => {
    const key = sanitizeId(alias);
    const existing = nodeByAlias.get(key);
    if (existing) {
      if (explicitLabel && existing.label === existing.id) existing.label = explicitLabel;
      if (explicitIcon) {
        const spec = getArchIconSpec(explicitIcon);
        existing.iconKey = spec.key;
        existing.provider = spec.provider;
        existing.accentColor = spec.accent;
      }
      if (explicitSub) existing.sublabel = explicitSub;
      if (groupStack.length > 0 && !groupMembership.has(existing.id)) {
        groupMembership.set(existing.id, groupStack[groupStack.length - 1].id);
      }
      return existing;
    }

    const label = (explicitLabel || alias).trim().replace(/^["']|["']$/g, "");
    const iconKey = explicitIcon ? getArchIconSpec(explicitIcon).key : guessIconKeyFromText(label);
    const spec = getArchIconSpec(iconKey);
    const node: IArchNode = {
      id: generateId("arch"),
      type: "arch",
      x: 100,
      y: 100,
      width: 196,
      height: 82,
      iconKey: spec.key,
      label,
      sublabel: explicitSub || spec.sublabel,
      provider: spec.provider,
      accentColor: spec.accent,
      fill: "#FFFFFF",
      stroke: spec.accent,
      zIndex: 2,
    };
    nodeByAlias.set(key, node);
    if (groupStack.length > 0) {
      groupMembership.set(node.id, groupStack[groupStack.length - 1].id);
    }
    return node;
  };

  const parseMermaidToken = (token: string): IArchNode => {
    const trimmed = token.trim();
    const match = trimmed.match(
      /^([A-Za-z0-9_-]+)\s*(?:\[\(([^)]+)\)\]|\(\(([^)]+)\)\)|\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})?$/
    );
    if (match) {
      const alias = match[1];
      const lbl = match[2] || match[3] || match[4] || match[5] || match[6];
      return ensureNode(alias, lbl);
    }
    return ensureNode(trimmed, trimmed);
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line || line.startsWith("//") || line.startsWith("#") || line.startsWith("%%")) continue;

    // Direction header (Eraser or Mermaid)
    const dirMatch = line.match(/^(?:direction|flowchart|graph)\s+(LR|RL|TB|TD|BT)\b/i);
    if (dirMatch) {
      const d = dirMatch[1].toUpperCase();
      direction = d === "TB" || d === "TD" || d === "BT" ? "TB" : "LR";
      continue;
    }

    // Group open: `group "AWS Cloud" {` or `AWS VPC {` or `subgraph AWS VPC`
    const eraserGroup = line.match(/^(?:group\s+)?["']?([^"'{]+?)["']?\s*\{$/i);
    if (eraserGroup) {
      const title = eraserGroup[1].trim();
      const pal = FRAME_PALETTE[frames.length % FRAME_PALETTE.length];
      const frame: IFrameNode = {
        id: generateId("frame"),
        type: "frame",
        x: 80,
        y: 80,
        width: 480,
        height: 300,
        title,
        fill: pal.fill,
        stroke: pal.stroke,
        strokeStyle: "dashed",
        zIndex: 0,
      };
      frames.push(frame);
      groupStack.push(frame);
      continue;
    }

    const mermaidSubgraph = line.match(/^subgraph\s+(.+)$/i);
    if (mermaidSubgraph) {
      const rawTitle = mermaidSubgraph[1].trim().replace(/^["']|["']$/g, "");
      const bracketLabel = rawTitle.match(/^[^\s[]+\s*\[([^\]]+)\]$/);
      const title = bracketLabel ? bracketLabel[1] : rawTitle;
      const pal = FRAME_PALETTE[frames.length % FRAME_PALETTE.length];
      const frame: IFrameNode = {
        id: generateId("frame"),
        type: "frame",
        x: 80,
        y: 80,
        width: 480,
        height: 300,
        title,
        fill: pal.fill,
        stroke: pal.stroke,
        strokeStyle: "dashed",
        zIndex: 0,
      };
      frames.push(frame);
      groupStack.push(frame);
      continue;
    }

    if (line === "}" || line.toLowerCase() === "end") {
      groupStack.pop();
      continue;
    }

    // Edge syntax: supports `a > b: label`, `a --> b`, `a -.->|label| b`, `a <-> b: label`, `a -- label --> b`
    const edgeMatch = line.match(
      /^(.+?)\s*(<->|<-->|<--?>|-\.->|-->|==>|->|>|--\s*[^->]+?\s*-->)\s*(?:\|([^|]+)\|\s*)?([^:]+?)(?:\s*:\s*(.+))?$/
    );
    if (edgeMatch) {
      const leftToken = edgeMatch[1].trim();
      const op = edgeMatch[2].trim();
      const pipeLabel = edgeMatch[3]?.trim();
      const rightToken = edgeMatch[4].trim();
      const colonLabel = edgeMatch[5]?.trim();
      const inlineLabel = op.match(/^--\s*(.+?)\s*-->$/)?.[1]?.trim();

      const fromNode = parseMermaidToken(leftToken);
      const toNode = parseMermaidToken(rightToken);
      const isDashed = op.includes(".-") || op.includes("-.");
      const isBi = op.startsWith("<");
      const label = (pipeLabel || colonLabel || inlineLabel || "").replace(/^["']|["']$/g, "");

      edges.push({
        id: generateId("edge"),
        fromNodeId: fromNode.id,
        toNodeId: toNode.id,
        color: isDashed ? "#64748B" : "#334155",
        strokeWidth: 2,
        strokeStyle: isDashed ? "dashed" : "solid",
        curve: "elbow",
        endArrow: true,
        startArrow: isBi,
        label: label || undefined,
      });
      continue;
    }

    // Eraser node declaration: `apigw [icon: aws-apigw, label: "API Gateway", sub: "REST"]`
    const eraserNode = line.match(/^["']?([^"'[\]]+?)["']?\s*\[([^\]]+)\]$/);
    if (eraserNode) {
      const alias = eraserNode[1].trim();
      const attrsRaw = eraserNode[2];
      // If it contains key:value pairs, parse Eraser attributes; else treat as Mermaid label `A[Label]`
      if (/:/.test(attrsRaw)) {
        const icon = attrsRaw.match(/icon\s*:\s*["']?([^,"']+)["']?/i)?.[1]?.trim();
        const label = attrsRaw.match(/label\s*:\s*["']?([^,"']+)["']?/i)?.[1]?.trim();
        const sub = attrsRaw.match(/(?:sub|sublabel|desc)\s*:\s*["']?([^,"']+)["']?/i)?.[1]?.trim();
        ensureNode(alias, label || alias, icon, sub);
      } else {
        ensureNode(alias, attrsRaw.trim());
      }
      continue;
    }

    // Standalone node line inside a group
    if (/^[A-Za-z0-9 _-]+$/.test(line)) {
      ensureNode(line, line);
    }
  }

  const allNodes: TBoardNode[] = [...frames, ...Array.from(nodeByAlias.values())];
  const laidOut = autoLayoutArchitecture(allNodes, edges, direction, groupMembership);
  return { ...laidOut, direction };
}

function getNodeDisplayLabel(node: TBoardNode): string {
  if (node.type === "arch") return node.label || "Service";
  if (node.type === "shape" || node.type === "sticky" || node.type === "text") return node.text || node.type;
  if (node.type === "ticket") return node.snapshot?.identifier || "Ticket";
  if (node.type === "frame") return node.title || "Group";
  return node.id;
}

/** Serialize current board architecture into clean Eraser-style Diagram-as-Code. */
export function boardToEraserDsl(nodes: TBoardNode[], edges: IBoardEdge[]): string {
  const frames = nodes.filter((n): n is IFrameNode => n.type === "frame");
  const items = nodes.filter((n) => n.type !== "frame" && n.type !== "draw");
  if (items.length === 0) {
    return [
      "direction LR",
      "",
      'client [icon: client-web, label: "Web App", sub: "React SPA"]',
      'group "AWS Cloud" {',
      '  apigw [icon: aws-apigw, label: "API Gateway", sub: "REST / JWT"]',
      '  lambda [icon: aws-lambda, label: "App Service", sub: "Serverless"]',
      '  bedrock [icon: aws-bedrock, label: "Amazon Bedrock", sub: "Claude Sonnet"]',
      '  rds [icon: aws-rds, label: "PostgreSQL", sub: "Primary DB"]',
      "}",
      "",
      "client > apigw: HTTPS",
      "apigw > lambda: Invoke",
      "lambda > bedrock: Converse API",
      "lambda > rds: SQL",
    ].join("\n");
  }

  const aliasMap = new Map<string, string>();
  const usedAliases = new Set<string>();
  for (const n of items) {
    let base = sanitizeId(getNodeDisplayLabel(n));
    let candidate = base;
    let suffix = 2;
    while (usedAliases.has(candidate)) {
      candidate = `${base}_${suffix++}`;
    }
    usedAliases.add(candidate);
    aliasMap.set(n.id, candidate);
  }

  const formatNodeLine = (n: TBoardNode, indent = ""): string => {
    const alias = aliasMap.get(n.id) || n.id;
    const label = getNodeDisplayLabel(n).replace(/"/g, "'");
    if (n.type === "arch") {
      const parts = [`icon: ${n.iconKey}`, `label: "${label}"`];
      if (n.sublabel) parts.push(`sub: "${n.sublabel.replace(/"/g, "'")}"`);
      return `${indent}${alias} [${parts.join(", ")}]`;
    }
    return `${indent}${alias} [icon: ${guessIconKeyFromText(label)}, label: "${label}"]`;
  };

  const assigned = new Set<string>();
  const lines: string[] = ["direction LR", ""];

  for (const frame of frames) {
    const children = items.filter((n) => {
      if (assigned.has(n.id)) return false;
      const cx = n.x + n.width / 2;
      const cy = n.y + n.height / 2;
      return cx >= frame.x && cx <= frame.x + frame.width && cy >= frame.y && cy <= frame.y + frame.height;
    });
    if (children.length === 0) continue;
    lines.push(`group "${(frame.title || "Group").replace(/"/g, "'")}" {`);
    for (const child of children) {
      assigned.add(child.id);
      lines.push(formatNodeLine(child, "  "));
    }
    lines.push("}");
    lines.push("");
  }

  const ungrouped = items.filter((n) => !assigned.has(n.id));
  if (ungrouped.length > 0) {
    for (const n of ungrouped) lines.push(formatNodeLine(n));
    lines.push("");
  }

  for (const edge of edges) {
    if (!edge.fromNodeId || !edge.toNodeId) continue;
    const fromAlias = aliasMap.get(edge.fromNodeId);
    const toAlias = aliasMap.get(edge.toNodeId);
    if (!fromAlias || !toAlias) continue;
    const op = edge.startArrow ? "<->" : edge.strokeStyle === "dashed" ? "-.->" : ">";
    const lbl = edge.label ? `: ${edge.label}` : "";
    lines.push(`${fromAlias} ${op} ${toAlias}${lbl}`);
  }

  return lines.join("\n").trim();
}

/** Serialize current board architecture into standard Mermaid flowchart syntax. */
export function boardToMermaid(nodes: TBoardNode[], edges: IBoardEdge[]): string {
  const frames = nodes.filter((n): n is IFrameNode => n.type === "frame");
  const items = nodes.filter((n) => n.type !== "frame" && n.type !== "draw");
  const aliasMap = new Map<string, string>();
  const used = new Set<string>();

  for (const n of items) {
    let base = sanitizeId(getNodeDisplayLabel(n));
    let cand = base;
    let i = 2;
    while (used.has(cand)) cand = `${base}_${i++}`;
    used.add(cand);
    aliasMap.set(n.id, cand);
  }

  const lines = ["flowchart LR"];
  const assigned = new Set<string>();

  for (const frame of frames) {
    const children = items.filter((n) => {
      if (assigned.has(n.id)) return false;
      const cx = n.x + n.width / 2;
      const cy = n.y + n.height / 2;
      return cx >= frame.x && cx <= frame.x + frame.width && cy >= frame.y && cy <= frame.y + frame.height;
    });
    if (children.length === 0) continue;
    lines.push(`  subgraph ${(frame.title || "Group").replace(/[^\w\s-]/g, "")}`);
    for (const c of children) {
      assigned.add(c.id);
      const id = aliasMap.get(c.id) || c.id;
      const label = getNodeDisplayLabel(c).replace(/["[\]]/g, "");
      const isDb =
        c.type === "arch" && (c.provider === "data" || c.iconKey.includes("rds") || c.iconKey.includes("s3"));
      lines.push(isDb ? `    ${id}[("${label}")]` : `    ${id}["${label}"]`);
    }
    lines.push("  end");
  }

  for (const n of items.filter((item) => !assigned.has(item.id))) {
    const id = aliasMap.get(n.id) || n.id;
    const label = getNodeDisplayLabel(n).replace(/["[\]]/g, "");
    lines.push(`  ${id}["${label}"]`);
  }

  for (const e of edges) {
    if (!e.fromNodeId || !e.toNodeId) continue;
    const f = aliasMap.get(e.fromNodeId);
    const t = aliasMap.get(e.toNodeId);
    if (!f || !t) continue;
    const arrow = e.strokeStyle === "dashed" ? "-.->" : "-->";
    const lbl = e.label ? `|"${e.label.replace(/"/g, "'")}"|` : "";
    lines.push(`  ${f} ${arrow}${lbl} ${t}`);
  }

  return lines.join("\n");
}
