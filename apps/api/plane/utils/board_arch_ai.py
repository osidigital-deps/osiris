# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""AI Architecture Diagram Generator for Plane Boards (Eraser / Lucidchart / Excalidraw Studio).

Uses Claude Sonnet 4.5 on AWS Bedrock (live via EC2 IAM role on PSR) or Anthropic/OpenAI API keys
to turn a natural-language prompt into a clean, multi-tier cloud/system architecture with:
  - Enclosing group frames (AWS Cloud, VPC, Private Subnet, K8s Cluster, AI Layer, etc.)
  - Typed icon-centered architecture nodes (`type: "arch"`)
  - Labeled orthogonal connectors (`elbow`)
  - Matching Eraser-style Diagram-as-Code (`eraser_dsl`)
"""

import json
import logging
import os
import re
import uuid

logger = logging.getLogger("plane.api")

ICON_META = {
    # AWS
    "aws-cloudfront": ("aws", "#7C3AED"),
    "aws-route53": ("aws", "#7C3AED"),
    "aws-apigw": ("aws", "#DB2777"),
    "aws-alb": ("aws", "#7C3AED"),
    "aws-vpc-gw": ("aws", "#7C3AED"),
    "aws-waf": ("aws", "#DC2626"),
    "aws-lambda": ("aws", "#EA580C"),
    "aws-ecs": ("aws", "#EA580C"),
    "aws-eks": ("aws", "#EA580C"),
    "aws-ec2": ("aws", "#EA580C"),
    "aws-s3": ("aws", "#16A34A"),
    "aws-rds": ("aws", "#2563EB"),
    "aws-dynamodb": ("aws", "#2563EB"),
    "aws-elasticache": ("aws", "#2563EB"),
    "aws-redshift": ("aws", "#7C3AED"),
    "aws-sqs": ("aws", "#DB2777"),
    "aws-sns": ("aws", "#DB2777"),
    "aws-eventbridge": ("aws", "#DB2777"),
    "aws-kinesis": ("aws", "#7C3AED"),
    "aws-stepfunctions": ("aws", "#DB2777"),
    "aws-cognito": ("aws", "#DC2626"),
    "aws-kms": ("aws", "#DC2626"),
    "aws-cloudwatch": ("aws", "#DB2777"),
    "aws-sagemaker": ("aws", "#0D9488"),
    # Azure
    "azure-aks": ("azure", "#0078D4"),
    "azure-functions": ("azure", "#0078D4"),
    "azure-appservice": ("azure", "#0078D4"),
    "azure-containerapps": ("azure", "#0078D4"),
    "azure-apim": ("azure", "#0284C7"),
    "azure-frontdoor": ("azure", "#0284C7"),
    "azure-cosmos": ("azure", "#0078D4"),
    "azure-sql": ("azure", "#0078D4"),
    "azure-blob": ("azure", "#0284C7"),
    "azure-servicebus": ("azure", "#0078D4"),
    "azure-entra": ("azure", "#0369A1"),
    "azure-openai": ("azure", "#0D9488"),
    "azure-synapse": ("azure", "#0F766E"),
    # GCP
    "gcp-gke": ("gcp", "#4285F4"),
    "gcp-cloudrun": ("gcp", "#4285F4"),
    "gcp-functions": ("gcp", "#4285F4"),
    "gcp-bigquery": ("gcp", "#1A73E8"),
    "gcp-gcs": ("gcp", "#1E8E3E"),
    "gcp-pubsub": ("gcp", "#4285F4"),
    "gcp-cloudsql": ("gcp", "#1A73E8"),
    "gcp-apigee": ("gcp", "#EA4335"),
    "gcp-vertex": ("gcp", "#4285F4"),
    # Oracle
    "oracle-db": ("oracle", "#C74634"),
    "oracle-oci": ("oracle", "#C74634"),
    "oracle-oke": ("oracle", "#C74634"),
    "oracle-erp": ("oracle", "#C74634"),
    "oracle-oic": ("oracle", "#B91C1C"),
    "oracle-netsuite": ("oracle", "#C74634"),
    # Enterprise SaaS / ERP
    "salesforce": ("enterprise", "#00A1E0"),
    "salesforce-mulesoft": ("enterprise", "#00A1E0"),
    "salesforce-data": ("enterprise", "#0284C7"),
    "sap": ("enterprise", "#0FAAFF"),
    "servicenow": ("enterprise", "#293E40"),
    "workday": ("enterprise", "#005CB9"),
    "dynamics365": ("enterprise", "#0078D4"),
    "powerbi": ("enterprise", "#CA8A04"),
    "m365-teams": ("enterprise", "#4F46E5"),
    "slack": ("enterprise", "#7C3AED"),
    "stripe": ("enterprise", "#635BFF"),
    "jira-plane": ("enterprise", "#3F76FF"),
    # Data & Streaming
    "snowflake": ("data", "#29B5E8"),
    "databricks": ("data", "#FF3621"),
    "postgres": ("data", "#2563EB"),
    "mysql": ("data", "#0369A1"),
    "mongodb": ("data", "#16A34A"),
    "redis": ("data", "#DC2626"),
    "kafka": ("data", "#0F172A"),
    "airflow": ("data", "#0D9488"),
    "elasticsearch": ("data", "#0284C7"),
    "clickhouse": ("data", "#D97706"),
    "vector-db": ("data", "#0D9488"),
    "data-warehouse": ("data", "#0284C7"),
    # Containers & DevOps
    "docker": ("containers", "#2496ED"),
    "kubernetes": ("containers", "#326CE5"),
    "k8s-ingress": ("containers", "#326CE5"),
    "k8s-service": ("containers", "#4F46E5"),
    "container-registry": ("containers", "#0284C7"),
    "helm": ("containers", "#EA580C"),
    "terraform": ("containers", "#7C3AED"),
    "cicd": ("containers", "#0F172A"),
    "prometheus": ("containers", "#E6522C"),
    "vault": ("containers", "#475569"),
    # GenAI
    "aws-bedrock": ("ai", "#0D9488"),
    "llm-agent": ("ai", "#7C3AED"),
    "mcp-server": ("ai", "#4F46E5"),
    "openai-model": ("ai", "#10A37F"),
    "gemini-model": ("ai", "#4285F4"),
    "guardrails": ("ai", "#DC2626"),
    # Networking & Core Infra
    "users": ("infra", "#475569"),
    "client-web": ("infra", "#2563EB"),
    "client-mobile": ("infra", "#2563EB"),
    "dns": ("infra", "#F97316"),
    "load-balancer": ("infra", "#7C3AED"),
    "firewall": ("infra", "#DC2626"),
    "vpn-gateway": ("infra", "#0F766E"),
    "api-server": ("infra", "#0F766E"),
    "microservice": ("infra", "#4F46E5"),
    "worker": ("infra", "#D97706"),
    "message-queue": ("infra", "#EA580C"),
    "auth-shield": ("infra", "#DC2626"),
    "on-prem-server": ("infra", "#475569"),
    "webhook": ("infra", "#64748B"),
}

VALID_ICON_KEYS = set(ICON_META.keys())

FRAME_PALETTE = [
    ("rgba(239, 246, 255, 0.55)", "#60A5FA"),
    ("rgba(240, 253, 244, 0.55)", "#4ADE80"),
    ("rgba(255, 247, 237, 0.55)", "#FB923C"),
    ("rgba(245, 243, 255, 0.55)", "#A78BFA"),
    ("rgba(240, 253, 250, 0.58)", "#2DD4BF"),
]

DEFAULT_BEDROCK_MODELS = (
    "global.anthropic.claude-sonnet-4-5-20250929-v1:0",
    "apac.anthropic.claude-sonnet-4-20250514-v1:0",
    "apac.amazon.nova-pro-v1:0",
)

ARCH_SYSTEM_PROMPT = f"""You are a principal cloud solutions architect designing crisp, executive-grade system architecture diagrams (like Eraser.io and Lucidchart).

Given a user's prompt, return a structured architecture graph with:
1. 1 to 4 logical enclosing groups (e.g., "Edge & Auth", "AWS VPC / Application Tier", "GenAI & Data Layer", "Async Event Pipeline").
2. 6 to 14 concrete architecture service nodes, each assigned a valid icon_key from:
   {", ".join(sorted(VALID_ICON_KEYS))}
   Include a short crisp label (2 to 4 words) and a concise technical sublabel (e.g. "REST / JWT", "PostgreSQL 16", "Claude Sonnet 4.5", "Opus / S3").
3. Clear directional edges with short protocol/flow labels (e.g. "HTTPS", "JWT Verify", "SQL", "Async Queue", "Vector Search", "Converse API"). Use dashed=true for async/event/observability flows.

Keep the graph acyclic left-to-right where possible so topological layering produces a super clean diagram. Never use em dashes."""

ARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "direction": {"type": "string", "enum": ["LR", "TB"]},
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                },
                "required": ["id", "title"],
                "additionalProperties": False,
            },
        },
        "nodes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "label": {"type": "string"},
                    "sublabel": {"type": "string"},
                    "icon_key": {"type": "string"},
                    "group_id": {"type": "string"},
                },
                "required": ["id", "label", "sublabel", "icon_key", "group_id"],
                "additionalProperties": False,
            },
        },
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from_id": {"type": "string"},
                    "to_id": {"type": "string"},
                    "label": {"type": "string"},
                    "dashed": {"type": "boolean"},
                },
                "required": ["from_id", "to_id", "label", "dashed"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "direction", "groups", "nodes", "edges"],
    "additionalProperties": False,
}


def _sanitize_alias(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")
    return cleaned[:24] or "svc"


def _layout_architecture_spec(spec: dict, direction_override: str = "") -> dict:
    """Convert raw AI architecture spec into positioned Plane canvas nodes, edges, and Eraser DSL."""
    direction = (direction_override or spec.get("direction") or "LR").upper()
    if direction not in ("LR", "TB"):
        direction = "LR"

    raw_groups = [g for g in (spec.get("groups") or []) if isinstance(g, dict) and g.get("id")]
    raw_nodes = [n for n in (spec.get("nodes") or []) if isinstance(n, dict) and n.get("id") and n.get("label")]
    raw_edges = [e for e in (spec.get("edges") or []) if isinstance(e, dict) and e.get("from_id") and e.get("to_id")]

    if not raw_nodes:
        raw_nodes = [
            {"id": "client", "label": "Web App", "sublabel": "React SPA", "icon_key": "client-web", "group_id": ""},
            {"id": "apigw", "label": "API Gateway", "sublabel": "REST / Auth", "icon_key": "aws-apigw", "group_id": "app"},
            {"id": "service", "label": "Core Service", "sublabel": "Container API", "icon_key": "aws-ecs", "group_id": "app"},
            {"id": "db", "label": "PostgreSQL", "sublabel": "Primary DB", "icon_key": "aws-rds", "group_id": "data"},
        ]
        raw_groups = [{"id": "app", "title": "Application Tier"}, {"id": "data", "title": "Data Tier"}]
        raw_edges = [
            {"from_id": "client", "to_id": "apigw", "label": "HTTPS", "dashed": False},
            {"from_id": "apigw", "to_id": "service", "label": "Route", "dashed": False},
            {"from_id": "service", "to_id": "db", "label": "SQL", "dashed": False},
        ]

    # Topological layering
    node_ids = [str(n["id"]) for n in raw_nodes]
    node_set = set(node_ids)
    outgoing = {nid: [] for nid in node_ids}
    indegree = {nid: 0 for nid in node_ids}
    for e in raw_edges:
        f, t = str(e["from_id"]), str(e["to_id"])
        if f in node_set and t in node_set and f != t:
            outgoing[f].append(t)
            indegree[t] += 1

    layers = {}
    queue = [nid for nid in node_ids if indegree[nid] == 0]
    for nid in queue:
        layers[nid] = 0
    visited = set()
    while queue:
        curr = queue.pop(0)
        if curr in visited:
            continue
        visited.add(curr)
        for nxt in outgoing[curr]:
            layers[nxt] = max(layers.get(nxt, 0), layers[curr] + 1)
            indegree[nxt] -= 1
            if indegree[nxt] <= 0 and nxt not in visited:
                queue.append(nxt)
    for nid in node_ids:
        layers.setdefault(nid, 0)

    by_layer = {}
    for n in raw_nodes:
        l = layers[str(n["id"])]
        by_layer.setdefault(l, []).append(n)

    node_w, node_h = 204, 84
    gap_x = 116 if direction == "LR" else 76
    gap_y = 66 if direction == "LR" else 104
    start_x, start_y = 120, 120

    canvas_id_by_spec_id = {}
    canvas_nodes = []
    node_group_map = {}

    for layer_idx in sorted(by_layer.keys()):
        bucket = sorted(by_layer[layer_idx], key=lambda item: str(item.get("group_id") or ""))
        for row_idx, item in enumerate(bucket):
            spec_id = str(item["id"])
            icon_key = str(item.get("icon_key") or "api-server").strip()
            if icon_key not in VALID_ICON_KEYS:
                icon_key = "api-server"
            provider, accent = ICON_META.get(icon_key, ("infra", "#3B82F6"))

            if direction == "LR":
                x = start_x + layer_idx * (node_w + gap_x)
                y = start_y + row_idx * (node_h + gap_y)
            else:
                x = start_x + row_idx * (node_w + gap_x)
                y = start_y + layer_idx * (node_h + gap_y)

            cid = f"arch-{uuid.uuid4().hex[:8]}"
            canvas_id_by_spec_id[spec_id] = cid
            gid = str(item.get("group_id") or "").strip()
            if gid:
                node_group_map[cid] = gid
            canvas_nodes.append(
                {
                    "id": cid,
                    "type": "arch",
                    "x": x,
                    "y": y,
                    "width": node_w,
                    "height": node_h,
                    "iconKey": icon_key,
                    "label": str(item.get("label") or "Service")[:64],
                    "sublabel": str(item.get("sublabel") or "")[:64],
                    "provider": provider,
                    "accentColor": accent,
                    "fill": "#FFFFFF",
                    "stroke": accent,
                    "zIndex": 2,
                }
            )

    # Enclosing frames per group
    frames = []
    for idx, grp in enumerate(raw_groups):
        gid = str(grp["id"])
        members = [n for n in canvas_nodes if node_group_map.get(n["id"]) == gid]
        if not members:
            continue
        min_x = min(m["x"] for m in members)
        min_y = min(m["y"] for m in members)
        max_x = max(m["x"] + m["width"] for m in members)
        max_y = max(m["y"] + m["height"] for m in members)
        fill, stroke = FRAME_PALETTE[idx % len(FRAME_PALETTE)]
        frames.append(
            {
                "id": f"frame-{uuid.uuid4().hex[:8]}",
                "type": "frame",
                "x": min_x - 36,
                "y": min_y - 48,
                "width": (max_x - min_x) + 72,
                "height": (max_y - min_y) + 84,
                "title": str(grp.get("title") or "Tier")[:80],
                "fill": fill,
                "stroke": stroke,
                "strokeStyle": "dashed",
                "zIndex": 0,
            }
        )

    # Orthogonal elbow edges
    node_lookup = {n["id"]: n for n in canvas_nodes}
    canvas_edges = []
    for e in raw_edges:
        fid = canvas_id_by_spec_id.get(str(e["from_id"]))
        tid = canvas_id_by_spec_id.get(str(e["to_id"]))
        if not fid or not tid or fid == tid:
            continue
        fn, tn = node_lookup[fid], node_lookup[tid]
        dx = (tn["x"] + tn["width"] / 2) - (fn["x"] + fn["width"] / 2)
        dy = (tn["y"] + tn["height"] / 2) - (fn["y"] + fn["height"] / 2)
        horizontal = abs(dx) >= abs(dy)
        dashed = bool(e.get("dashed", False))
        edge = {
            "id": f"edge-{uuid.uuid4().hex[:8]}",
            "fromNodeId": fid,
            "toNodeId": tid,
            "fromAnchor": ("right" if dx >= 0 else "left") if horizontal else ("bottom" if dy >= 0 else "top"),
            "toAnchor": ("left" if dx >= 0 else "right") if horizontal else ("top" if dy >= 0 else "bottom"),
            "color": "#64748B" if dashed else "#334155",
            "strokeWidth": 2,
            "strokeStyle": "dashed" if dashed else "solid",
            "curve": "elbow",
            "endArrow": True,
        }
        lbl = str(e.get("label") or "").strip()[:40]
        if lbl:
            edge["label"] = lbl
        canvas_edges.append(edge)

    # Also build clean Eraser DSL text matching the generated architecture
    dsl_lines = [f"direction {direction}", ""]
    alias_by_spec_id = {}
    used = set()
    for item in raw_nodes:
        base = _sanitize_alias(item.get("id") or item.get("label"))
        cand = base
        k = 2
        while cand in used:
            cand = f"{base}_{k}"
            k += 1
        used.add(cand)
        alias_by_spec_id[str(item["id"])] = cand

    grouped_spec_ids = set()
    for grp in raw_groups:
        gid = str(grp["id"])
        grp_nodes = [n for n in raw_nodes if str(n.get("group_id") or "") == gid]
        if not grp_nodes:
            continue
        dsl_lines.append(f'group "{str(grp.get("title") or "Tier").replace(chr(34), chr(39))}" {{')
        for n in grp_nodes:
            sid = str(n["id"])
            grouped_spec_ids.add(sid)
            alias = alias_by_spec_id[sid]
            lbl = str(n["label"]).replace('"', "'")
            sub = str(n.get("sublabel") or "").replace('"', "'")
            ic = n.get("icon_key") if n.get("icon_key") in VALID_ICON_KEYS else "api-server"
            dsl_lines.append(f'  {alias} [icon: {ic}, label: "{lbl}", sub: "{sub}"]')
        dsl_lines.append("}")
        dsl_lines.append("")

    for n in raw_nodes:
        sid = str(n["id"])
        if sid in grouped_spec_ids:
            continue
        alias = alias_by_spec_id[sid]
        lbl = str(n["label"]).replace('"', "'")
        sub = str(n.get("sublabel") or "").replace('"', "'")
        ic = n.get("icon_key") if n.get("icon_key") in VALID_ICON_KEYS else "api-server"
        dsl_lines.append(f'{alias} [icon: {ic}, label: "{lbl}", sub: "{sub}"]')

    dsl_lines.append("")
    for e in raw_edges:
        fa = alias_by_spec_id.get(str(e["from_id"]))
        ta = alias_by_spec_id.get(str(e["to_id"]))
        if not fa or not ta:
            continue
        op = "-.->" if e.get("dashed") else ">"
        lbl = f": {e['label']}" if e.get("label") else ""
        dsl_lines.append(f"{fa} {op} {ta}{lbl}")

    return {
        "title": str(spec.get("title") or "Architecture Diagram")[:120],
        "direction": direction,
        "nodes": frames + canvas_nodes,
        "edges": canvas_edges,
        "eraser_dsl": "\n".join(dsl_lines).strip(),
    }


def _fallback_architecture(prompt: str, direction: str = "LR") -> dict:
    """High-quality deterministic fallback when offline/testing without cloud LLM access."""
    lower = (prompt or "").lower()
    if any(k in lower for k in ("rag", "bedrock", "llm", "genai", "ai", "agent")):
        spec = {
            "title": "AWS Serverless GenAI / RAG Architecture",
            "direction": direction or "LR",
            "groups": [
                {"id": "edge", "title": "Edge & Auth"},
                {"id": "app", "title": "AWS Serverless Compute"},
                {"id": "ai", "title": "GenAI & Knowledge Layer"},
            ],
            "nodes": [
                {"id": "users", "label": "Web Users", "sublabel": "Browser / SPA", "icon_key": "client-web", "group_id": ""},
                {"id": "cf", "label": "CloudFront + WAF", "sublabel": "Global CDN", "icon_key": "aws-cloudfront", "group_id": "edge"},
                {"id": "cognito", "label": "Amazon Cognito", "sublabel": "OIDC / JWT", "icon_key": "aws-cognito", "group_id": "edge"},
                {"id": "apigw", "label": "API Gateway", "sublabel": "REST / SSE", "icon_key": "aws-apigw", "group_id": "app"},
                {"id": "orchestrator", "label": "Agent Orchestrator", "sublabel": "AWS Lambda", "icon_key": "aws-lambda", "group_id": "app"},
                {"id": "bedrock", "label": "Amazon Bedrock", "sublabel": "Claude Sonnet 4.5", "icon_key": "aws-bedrock", "group_id": "ai"},
                {"id": "vectordb", "label": "Vector Index", "sublabel": "OpenSearch / pgvector", "icon_key": "vector-db", "group_id": "ai"},
                {"id": "s3", "label": "Document Lake", "sublabel": "Amazon S3", "icon_key": "aws-s3", "group_id": "ai"},
            ],
            "edges": [
                {"from_id": "users", "to_id": "cf", "label": "HTTPS", "dashed": False},
                {"from_id": "users", "to_id": "cognito", "label": "Sign In", "dashed": True},
                {"from_id": "cf", "to_id": "apigw", "label": "JWT Request", "dashed": False},
                {"from_id": "apigw", "to_id": "orchestrator", "label": "Invoke", "dashed": False},
                {"from_id": "orchestrator", "to_id": "vectordb", "label": "Top-K Search", "dashed": False},
                {"from_id": "orchestrator", "to_id": "bedrock", "label": "Converse API", "dashed": False},
                {"from_id": "s3", "to_id": "vectordb", "label": "Ingest / Embed", "dashed": True},
            ],
        }
    else:
        spec = {
            "title": "Cloud Microservices Architecture",
            "direction": direction or "LR",
            "groups": [
                {"id": "ingress", "title": "Ingress & Edge"},
                {"id": "services", "title": "VPC Application Tier"},
                {"id": "data", "title": "Data & Async Messaging"},
            ],
            "nodes": [
                {"id": "web", "label": "Web & Mobile", "sublabel": "React / iOS", "icon_key": "client-web", "group_id": ""},
                {"id": "alb", "label": "Load Balancer", "sublabel": "ALB + WAF", "icon_key": "aws-alb", "group_id": "ingress"},
                {"id": "auth", "label": "Auth Service", "sublabel": "OAuth2 / RBAC", "icon_key": "auth-shield", "group_id": "services"},
                {"id": "api", "label": "Core API", "sublabel": "ECS / Fargate", "icon_key": "aws-ecs", "group_id": "services"},
                {"id": "worker", "label": "Async Worker", "sublabel": "Event Consumer", "icon_key": "worker", "group_id": "services"},
                {"id": "pg", "label": "PostgreSQL", "sublabel": "Aurora Multi-AZ", "icon_key": "aws-rds", "group_id": "data"},
                {"id": "redis", "label": "Redis Cache", "sublabel": "Sessions & Rate Limit", "icon_key": "redis", "group_id": "data"},
                {"id": "sqs", "label": "Event Queue", "sublabel": "Amazon SQS", "icon_key": "aws-sqs", "group_id": "data"},
            ],
            "edges": [
                {"from_id": "web", "to_id": "alb", "label": "HTTPS", "dashed": False},
                {"from_id": "alb", "to_id": "api", "label": "Route", "dashed": False},
                {"from_id": "api", "to_id": "auth", "label": "Verify JWT", "dashed": True},
                {"from_id": "api", "to_id": "pg", "label": "SQL", "dashed": False},
                {"from_id": "api", "to_id": "redis", "label": "Cache", "dashed": False},
                {"from_id": "api", "to_id": "sqs", "label": "Publish Event", "dashed": True},
                {"from_id": "sqs", "to_id": "worker", "label": "Consume", "dashed": True},
                {"from_id": "worker", "to_id": "pg", "label": "Persist", "dashed": False},
            ],
        }
    return _layout_architecture_spec(spec, direction)


def _bedrock_enabled() -> bool:
    if (os.environ.get("DISABLE_BEDROCK_AI") or "").strip().lower() in ("1", "true", "yes"):
        return False
    return bool((os.environ.get("AWS_REGION") or os.environ.get("BEDROCK_REGION") or "").strip())


def generate_architecture_diagram(prompt: str, direction: str = "LR") -> tuple[dict, str]:
    """Generate a positioned cloud architecture diagram + Eraser DSL from a natural-language prompt."""
    user_content = json.dumps({"prompt": (prompt or "").strip()[:4000], "preferred_direction": direction or "LR"})

    # 1. AWS Bedrock Claude Sonnet 4.5 (live on PSR with zero extra API keys!)
    if _bedrock_enabled():
        region = (os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "ap-south-1").strip()
        custom_model = (os.environ.get("BEDROCK_MEETING_MODEL") or "").strip()
        models = ([custom_model] if custom_model else []) + [m for m in DEFAULT_BEDROCK_MODELS if m != custom_model]
        try:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=region,
                config=Config(read_timeout=90, connect_timeout=10, retries={"max_attempts": 2}),
            )
            tool_config = {
                "tools": [
                    {
                        "toolSpec": {
                            "name": "emit_architecture_diagram",
                            "description": "Emit a clean multi-tier architecture diagram with groups, icon nodes, and labeled edges.",
                            "inputSchema": {"json": ARCH_SCHEMA},
                        }
                    }
                ],
                "toolChoice": {"tool": {"name": "emit_architecture_diagram"}},
            }
            for model_id in models:
                try:
                    resp = client.converse(
                        modelId=model_id,
                        system=[{"text": ARCH_SYSTEM_PROMPT}],
                        messages=[{"role": "user", "content": [{"text": user_content}]}],
                        toolConfig=tool_config,
                        inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
                    )
                    for block in resp.get("output", {}).get("message", {}).get("content", []):
                        if "toolUse" in block and isinstance(block["toolUse"].get("input"), dict):
                            short = model_id.split(".")[-1].split("-202")[0]
                            return _layout_architecture_spec(block["toolUse"]["input"], direction), f"bedrock:{short}"
                except Exception as exc:
                    logger.warning("board architecture generation via Bedrock (%s) failed: %s", model_id, exc)
        except Exception as exc:
            logger.warning("board architecture bedrock init failed: %s", exc)

    # 2. Direct Anthropic API (if configured)
    anthropic_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if anthropic_key:
        try:
            import anthropic

            client = anthropic.Anthropic(api_key=anthropic_key, timeout=90.0)
            resp = client.beta.messages.create(
                model=os.environ.get("MEETING_SUMMARY_MODEL", "claude-opus-5-5"),
                max_tokens=4096,
                system=ARCH_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_content}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": ARCH_SCHEMA}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            text = next((b.text for b in resp.content if b.type == "text"), "")
            return _layout_architecture_spec(json.loads(text), direction), getattr(resp, "model", "claude")
        except Exception as exc:
            logger.warning("board architecture generation via Anthropic failed: %s", exc)

    # 3. Deterministic high-quality fallback
    return _fallback_architecture(prompt, direction), "template"
