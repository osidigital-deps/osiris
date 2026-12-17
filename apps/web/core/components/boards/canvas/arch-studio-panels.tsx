/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import { Boxes, Check, Code2, Copy, GitBranch, Loader2, RefreshCw, Search, Sparkles, Wand2, X } from "lucide-react";
import { cn } from "@plane/utils";
import type { IBoardEdge, TBoardNode, TConnectorCurve, TStrokeStyle } from "../types";
import { boardToEraserDsl, boardToMermaid, parseDiagramCode } from "./arch-dsl";
import { ARCH_CATALOG, ARCH_GROUP_PRESETS, ArchServiceIcon } from "./arch-icons";
import type { IArchGroupPreset, IArchIconSpec } from "./arch-icons";

type TLibraryTab =
  | "all"
  | "groups"
  | "aws"
  | "azure"
  | "gcp"
  | "oracle"
  | "enterprise"
  | "data"
  | "containers"
  | "ai"
  | "infra";

interface ArchLibraryDrawerProps {
  defaultCurve: TConnectorCurve;
  defaultStrokeStyle: TStrokeStyle;
  onChangeConnectorDefaults: (curve: TConnectorCurve, strokeStyle: TStrokeStyle) => void;
  onPlaceArchNode: (spec: IArchIconSpec) => void;
  onPlaceGroupPreset: (preset: IArchGroupPreset) => void;
  onClose: () => void;
}

export function ArchLibraryDrawer({
  defaultCurve,
  defaultStrokeStyle,
  onChangeConnectorDefaults,
  onPlaceArchNode,
  onPlaceGroupPreset,
  onClose,
}: ArchLibraryDrawerProps) {
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState<TLibraryTab>("all");

  const filteredIcons = useMemo(() => {
    const q = query.trim().toLowerCase();
    return ARCH_CATALOG.filter((item) => {
      if (tab !== "all" && tab !== "groups") {
        if (item.provider !== tab) return false;
      }
      if (!q) return true;
      return (
        item.label.toLowerCase().includes(q) ||
        item.sublabel.toLowerCase().includes(q) ||
        item.provider.toLowerCase().includes(q) ||
        item.keywords.some((kw) => kw.includes(q))
      );
    });
  }, [query, tab]);

  const filteredGroups = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ARCH_GROUP_PRESETS;
    return ARCH_GROUP_PRESETS.filter(
      (g) =>
        g.title.toLowerCase().includes(q) ||
        g.badge.toLowerCase().includes(q) ||
        g.category.toLowerCase().includes(q) ||
        g.key.includes(q)
    );
  }, [query]);

  return (
    <aside
      onPointerDown={(e) => e.stopPropagation()}
      className="shadow-xl absolute top-16 bottom-16 left-[72px] z-30 flex w-[296px] flex-col overflow-hidden rounded-2xl border border-subtle bg-surface-1/95 backdrop-blur-md"
    >
      {/* Header */}
      <div className="flex items-center justify-between border-b border-subtle px-3 py-2.5">
        <div className="flex items-center gap-1.5">
          <Boxes className="size-4 text-accent-primary" />
          <span className="text-xs font-semibold text-primary">Architecture Library</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          title="Close library"
          className="rounded-md p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
        >
          <X className="size-3.5" />
        </button>
      </div>

      {/* Search + Connector Quick Picker (inspired by Miro/Mural diagramming sidebars) */}
      <div className="flex flex-col gap-2 border-b border-subtle p-2.5">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-tertiary" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search AWS, Azure, Oracle, Snowflake, VPC..."
            className="text-xs h-8 w-full rounded-lg border border-subtle bg-surface-2/60 pr-2.5 pl-8 text-primary focus:border-accent-strong focus:bg-surface-1 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-between gap-1 text-[10px]">
          <span className="font-medium text-tertiary">Connectors:</span>
          <div className="inline-flex rounded-md border border-subtle bg-surface-2/60 p-0.5">
            {(
              [
                { label: "Elbow", curve: "elbow" as const, style: "solid" as const },
                { label: "Curved", curve: "curved" as const, style: "solid" as const },
                { label: "Straight", curve: "straight" as const, style: "solid" as const },
                { label: "Dashed", curve: defaultCurve, style: "dashed" as const },
              ] as const
            ).map((opt) => {
              const active =
                opt.label === "Dashed"
                  ? defaultStrokeStyle === "dashed"
                  : defaultCurve === opt.curve && defaultStrokeStyle === "solid";
              return (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => onChangeConnectorDefaults(opt.curve, opt.style)}
                  className={cn(
                    "rounded px-1.5 py-0.5 font-medium transition-colors",
                    active ? "shadow-xs bg-surface-1 text-accent-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Category pills */}
        <div className="flex flex-wrap gap-1">
          {(
            [
              { id: "all", label: "All" },
              { id: "groups", label: "VPC / Zones" },
              { id: "aws", label: "AWS" },
              { id: "azure", label: "Azure" },
              { id: "gcp", label: "GCP" },
              { id: "oracle", label: "Oracle" },
              { id: "enterprise", label: "SaaS/ERP" },
              { id: "data", label: "Data" },
              { id: "containers", label: "K8s/Docker" },
              { id: "ai", label: "GenAI" },
              { id: "infra", label: "Network" },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={cn(
                "rounded-full px-2 py-0.5 text-[10px] font-medium transition-colors",
                tab === item.id ? "bg-accent-primary text-on-color" : "bg-surface-2 text-secondary hover:text-primary"
              )}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {/* Scrollable catalog */}
      <div className="flex-1 overflow-y-auto p-2.5">
        {tab === "groups" || (tab === "all" && query.trim().length > 0 && filteredGroups.length > 0) ? (
          <div className="mb-3 flex flex-col gap-3">
            {(
              [
                { id: "network", title: "Network, VPC & Subnets" },
                { id: "cloud", title: "Cloud Accounts & On-Prem" },
                { id: "containers", title: "Containers & Kubernetes" },
                { id: "enterprise", title: "Enterprise, AI & Swimlanes" },
              ] as const
            ).map((sec) => {
              const items = filteredGroups.filter((g) => g.category === sec.id);
              if (items.length === 0) return null;
              return (
                <div key={sec.id}>
                  <p className="mb-1.5 text-[10px] font-semibold tracking-wide text-tertiary uppercase">
                    {sec.title} ({items.length})
                  </p>
                  <div className="flex flex-col gap-1.5">
                    {items.map((preset) => (
                      <button
                        key={preset.key}
                        type="button"
                        onClick={() => onPlaceGroupPreset(preset)}
                        className="flex items-center justify-between gap-2 rounded-lg border border-subtle bg-surface-1 px-2.5 py-2 text-left transition-colors hover:border-accent-strong hover:bg-surface-2/60"
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          <span
                            className="size-4 shrink-0 rounded border-[1.5px]"
                            style={{
                              backgroundColor: preset.fill,
                              borderColor: preset.stroke,
                              borderStyle: preset.strokeStyle,
                            }}
                          />
                          <span className="truncate text-[11px] font-medium text-primary">{preset.title}</span>
                        </div>
                        <span
                          className="shrink-0 rounded px-1.5 py-0.5 text-[8.5px] font-bold text-white uppercase"
                          style={{ backgroundColor: preset.stroke }}
                        >
                          {preset.badge}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}

        {tab !== "groups" && (
          <div>
            <p className="mb-1.5 text-[10px] font-semibold tracking-wide text-tertiary uppercase">
              Services &amp; Nodes ({filteredIcons.length})
            </p>
            <div className="grid grid-cols-2 gap-1.5">
              {filteredIcons.map((spec) => (
                <button
                  key={spec.key}
                  type="button"
                  onClick={() => onPlaceArchNode(spec)}
                  title={`Add ${spec.label} (${spec.sublabel})`}
                  className="group flex flex-col items-start gap-1.5 rounded-lg border border-subtle bg-surface-1 p-2 text-left transition-all hover:border-accent-strong hover:bg-surface-2/50"
                >
                  <div className="flex w-full items-center justify-between">
                    <span
                      className="flex size-7 items-center justify-center rounded-md border"
                      style={{ backgroundColor: spec.bg, borderColor: `${spec.accent}33` }}
                    >
                      <ArchServiceIcon iconKey={spec.key} className="size-4" color={spec.accent} />
                    </span>
                    <span className="text-[9px] font-bold uppercase" style={{ color: spec.accent }}>
                      {spec.provider}
                    </span>
                  </div>
                  <div className="w-full min-w-0">
                    <div className="truncate text-[11px] font-semibold text-primary">{spec.label}</div>
                    <div className="truncate text-[9px] text-tertiary">{spec.sublabel}</div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="border-t border-subtle bg-surface-2/40 px-3 py-1.5 text-[10px] text-tertiary">
        Click any item to place on canvas. Double-click nodes to edit labels.
      </div>
    </aside>
  );
}

const STARTER_PROMPTS = [
  {
    label: "AWS Serverless RAG",
    prompt:
      "AWS Serverless GenAI RAG architecture with CloudFront, Cognito Auth, API Gateway, Lambda Orchestrator, Amazon Bedrock Claude, OpenSearch Vector DB, and S3 Document Lake",
  },
  {
    label: "Microservices + Kafka",
    prompt:
      "Event-driven microservices platform with Web/Mobile clients, ALB Load Balancer, Auth Service, Orders & Billing microservices, Kafka Event Stream, Async Workers, PostgreSQL, and Redis cache",
  },
  {
    label: "Agentic MCP Platform",
    prompt:
      "Enterprise AI Agent platform with React Web App, API Gateway, AI Agent Orchestrator, MCP Tool Server, Amazon Bedrock LLM, Vector DB, and external Slack/GitHub webhooks",
  },
  {
    label: "Salesforce + Oracle + Snowflake",
    prompt:
      "Enterprise integration architecture connecting Salesforce CRM, Oracle Fusion ERP, and SAP S/4HANA via MuleSoft and Kafka into a Snowflake AI Data Cloud and Power BI dashboards inside an AWS VPC with Private Subnets",
  },
  {
    label: "Azure AKS + Fabric",
    prompt:
      "Enterprise Microsoft Azure architecture inside an Azure VNet with Front Door WAF, Entra ID SSO, Azure APIM, Azure AKS Kubernetes cluster, Cosmos DB, Service Bus, Azure OpenAI, and Microsoft Fabric",
  },
  {
    label: "Data Lakehouse",
    prompt:
      "Modern cloud data lakehouse with Kafka ingestion, Async ETL Workers, Amazon S3 raw/curated buckets, Data Warehouse analytics, Search Index, and CloudWatch observability",
  },
];

interface ArchCodeAiDrawerProps {
  nodes: TBoardNode[];
  edges: IBoardEdge[];
  isGenerating: boolean;
  initialCode?: string;
  onGenerateWithAi: (prompt: string, direction: "LR" | "TB", replace: boolean) => Promise<string | null>;
  onApplyParsedDiagram: (nodes: TBoardNode[], edges: IBoardEdge[], replace: boolean) => void;
  onClose: () => void;
}

export function ArchCodeAiDrawer({
  nodes,
  edges,
  isGenerating,
  initialCode,
  onGenerateWithAi,
  onApplyParsedDiagram,
  onClose,
}: ArchCodeAiDrawerProps) {
  const [activeTab, setActiveTab] = useState<"ai" | "code">("ai");
  const [prompt, setPrompt] = useState("");
  const [direction, setDirection] = useState<"LR" | "TB">("LR");
  const [replaceCanvas, setReplaceCanvas] = useState(false);

  const [codeFormat, setCodeFormat] = useState<"eraser" | "mermaid">("eraser");
  const [codeDraft, setCodeDraft] = useState(() => initialCode || boardToEraserDsl(nodes, edges));
  const [copied, setCopied] = useState(false);

  const handleSyncFromCanvas = (fmt: "eraser" | "mermaid" = codeFormat) => {
    setCodeFormat(fmt);
    setCodeDraft(fmt === "mermaid" ? boardToMermaid(nodes, edges) : boardToEraserDsl(nodes, edges));
  };

  const handleCopyCode = () => {
    void navigator.clipboard.writeText(codeDraft);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  const handleRunAi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim() || isGenerating) return;
    const dsl = await onGenerateWithAi(prompt.trim(), direction, replaceCanvas);
    if (dsl) {
      setCodeFormat("eraser");
      setCodeDraft(dsl);
    }
  };

  const handleApplyCode = () => {
    if (!codeDraft.trim()) return;
    const parsed = parseDiagramCode(codeDraft);
    onApplyParsedDiagram(parsed.nodes, parsed.edges, replaceCanvas);
  };

  return (
    <aside
      onPointerDown={(e) => e.stopPropagation()}
      className="shadow-xl absolute top-16 right-4 bottom-16 z-30 flex w-[364px] flex-col overflow-hidden rounded-2xl border border-subtle bg-surface-1/95 backdrop-blur-md"
    >
      {/* Tabbed Header (Eraser Code + Tines AI split pane pattern) */}
      <div className="flex items-center justify-between border-b border-subtle px-3 py-2">
        <div className="inline-flex rounded-lg border border-subtle bg-surface-2/60 p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setActiveTab("ai")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-semibold transition-colors",
              activeTab === "ai" ? "shadow-xs bg-surface-1 text-accent-primary" : "text-tertiary hover:text-primary"
            )}
          >
            <Sparkles className="size-3.5" />
            AI Architect
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveTab("code");
              if (!codeDraft.trim()) handleSyncFromCanvas("eraser");
            }}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-semibold transition-colors",
              activeTab === "code" ? "shadow-xs bg-surface-1 text-accent-primary" : "text-tertiary hover:text-primary"
            )}
          >
            <Code2 className="size-3.5" />
            Diagram as Code
          </button>
        </div>

        <button
          type="button"
          onClick={onClose}
          title="Close panel"
          className="rounded-md p-1 text-tertiary hover:bg-surface-2 hover:text-primary"
        >
          <X className="size-3.5" />
        </button>
      </div>

      {activeTab === "ai" ? (
        <form onSubmit={(e) => void handleRunAi(e)} className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
          <div>
            <p className="text-xs font-semibold text-primary">Generate Cloud &amp; System Architecture</p>
            <p className="mt-0.5 text-[11px] text-tertiary">
              Describe your system and Claude AI will design tiers, cloud icons, orthogonal connectors, and Eraser DSL
              directly on this board.
            </p>
          </div>

          <textarea
            rows={5}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="e.g. AWS serverless RAG pipeline with CloudFront, Cognito, API Gateway, Lambda, Bedrock Claude, OpenSearch Vector DB, and S3..."
            className="text-xs w-full resize-none rounded-xl border border-subtle bg-surface-2/40 p-3 leading-relaxed text-primary placeholder:text-placeholder focus:border-accent-strong focus:bg-surface-1 focus:outline-none"
          />

          {/* Quick starter chips */}
          <div>
            <p className="mb-1.5 text-[10px] font-semibold tracking-wide text-tertiary uppercase">Quick templates</p>
            <div className="flex flex-wrap gap-1.5">
              {STARTER_PROMPTS.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => setPrompt(item.prompt)}
                  className="rounded-full border border-subtle bg-surface-2/60 px-2.5 py-1 text-[10px] font-medium text-secondary transition-colors hover:border-accent-strong hover:text-accent-primary"
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          {/* Direction + Replace controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-surface-2/50 px-2.5 py-2 text-[11px]">
            <div className="flex items-center gap-1.5">
              <span className="font-medium text-secondary">Flow:</span>
              <button
                type="button"
                onClick={() => setDirection("LR")}
                className={cn(
                  "rounded px-2 py-0.5 font-medium",
                  direction === "LR" ? "bg-accent-subtle text-accent-primary" : "text-tertiary hover:text-primary"
                )}
              >
                Left -&gt; Right
              </button>
              <button
                type="button"
                onClick={() => setDirection("TB")}
                className={cn(
                  "rounded px-2 py-0.5 font-medium",
                  direction === "TB" ? "bg-accent-subtle text-accent-primary" : "text-tertiary hover:text-primary"
                )}
              >
                Top -&gt; Down
              </button>
            </div>
            <label className="flex cursor-pointer items-center gap-1.5 text-secondary">
              <input
                type="checkbox"
                checked={replaceCanvas}
                onChange={(e) => setReplaceCanvas(e.target.checked)}
                className="accent-accent-primary size-3.5"
              />
              <span>Replace board</span>
            </label>
          </div>

          <button
            type="submit"
            disabled={isGenerating || !prompt.trim()}
            className="text-xs shadow-xs mt-auto inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl bg-accent-primary px-4 font-semibold text-on-color transition-colors hover:bg-accent-primary-hover disabled:opacity-50"
          >
            {isGenerating ? <Loader2 className="size-4 animate-spin" /> : <Wand2 className="size-4" />}
            {isGenerating ? "Designing architecture with Claude..." : "Generate Architecture Diagram"}
          </button>
        </form>
      ) : (
        <div className="flex flex-1 flex-col gap-2.5 overflow-hidden p-3">
          {/* Code format & sync bar */}
          <div className="flex items-center justify-between gap-2">
            <div className="inline-flex rounded-md border border-subtle bg-surface-2/60 p-0.5 text-[10px]">
              <button
                type="button"
                onClick={() => handleSyncFromCanvas("eraser")}
                className={cn(
                  "rounded px-2 py-0.5 font-semibold",
                  codeFormat === "eraser" ? "bg-surface-1 text-accent-primary" : "text-tertiary hover:text-primary"
                )}
              >
                Eraser DSL
              </button>
              <button
                type="button"
                onClick={() => handleSyncFromCanvas("mermaid")}
                className={cn(
                  "inline-flex items-center gap-1 rounded px-2 py-0.5 font-semibold",
                  codeFormat === "mermaid" ? "bg-surface-1 text-accent-primary" : "text-tertiary hover:text-primary"
                )}
              >
                <GitBranch className="size-3" />
                Mermaid
              </button>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => handleSyncFromCanvas(codeFormat)}
                title="Refresh code from current canvas"
                className="inline-flex h-7 items-center gap-1 rounded-md border border-subtle bg-surface-1 px-2 text-[10px] font-medium text-secondary hover:bg-surface-2 hover:text-primary"
              >
                <RefreshCw className="size-3" />
                Sync
              </button>
              <button
                type="button"
                onClick={handleCopyCode}
                title="Copy code"
                className="inline-flex h-7 items-center gap-1 rounded-md border border-subtle bg-surface-1 px-2 text-[10px] font-medium text-secondary hover:bg-surface-2 hover:text-primary"
              >
                {copied ? <Check className="size-3 text-success-primary" /> : <Copy className="size-3" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          </div>

          <textarea
            value={codeDraft}
            onChange={(e) => setCodeDraft(e.target.value)}
            spellCheck={false}
            placeholder={
              'group "AWS Cloud" {\n  apigw [icon: aws-apigw, label: "API Gateway"]\n  fn [icon: aws-lambda, label: "Lambda"]\n}\napigw > fn: HTTPS'
            }
            className="font-mono flex-1 resize-none rounded-xl border border-subtle bg-surface-2/40 p-3 text-[11px] leading-relaxed text-primary focus:border-accent-strong focus:bg-surface-1 focus:outline-none"
          />

          <div className="flex items-center justify-between gap-2 text-[11px]">
            <label className="flex cursor-pointer items-center gap-1.5 text-secondary">
              <input
                type="checkbox"
                checked={replaceCanvas}
                onChange={(e) => setReplaceCanvas(e.target.checked)}
                className="accent-accent-primary size-3.5"
              />
              <span>Replace canvas</span>
            </label>
            <button
              type="button"
              onClick={handleApplyCode}
              disabled={!codeDraft.trim()}
              className="text-xs shadow-xs inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent-primary px-3.5 font-semibold text-on-color hover:bg-accent-primary-hover disabled:opacity-50"
            >
              <Code2 className="size-3.5" />
              Apply to Canvas
            </button>
          </div>
        </div>
      )}
    </aside>
  );
}
