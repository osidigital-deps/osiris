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

ARCH_ZONE_PRESETS = [
    {"key": "vpc", "title": "VPC (10.0.0.0/16)", "category": "network", "badge": "VPC", "fill": "rgba(240, 253, 250, 0.48)", "stroke": "#0D9488", "strokeStyle": "dashed", "width": 760, "height": 440},
    {"key": "public-subnet", "title": "Public Subnet (10.0.1.0/24)", "category": "network", "badge": "PUBLIC SUBNET", "fill": "rgba(240, 253, 244, 0.55)", "stroke": "#22C55E", "strokeStyle": "dashed", "width": 380, "height": 300},
    {"key": "private-subnet", "title": "Private App Subnet (10.0.10.0/24)", "category": "network", "badge": "PRIVATE SUBNET", "fill": "rgba(239, 246, 255, 0.55)", "stroke": "#3B82F6", "strokeStyle": "dashed", "width": 440, "height": 300},
    {"key": "data-subnet", "title": "Isolated Data Subnet (10.0.20.0/24)", "category": "network", "badge": "DATA SUBNET", "fill": "rgba(238, 242, 255, 0.55)", "stroke": "#4F46E5", "strokeStyle": "dashed", "width": 420, "height": 280},
    {"key": "az-zone", "title": "Availability Zone (AZ-1)", "category": "network", "badge": "AZ", "fill": "rgba(248, 250, 252, 0.5)", "stroke": "#64748B", "strokeStyle": "dashed", "width": 340, "height": 420},
    {"key": "dmz-perimeter", "title": "DMZ / Security Perimeter", "category": "network", "badge": "DMZ", "fill": "rgba(254, 242, 242, 0.45)", "stroke": "#EF4444", "strokeStyle": "dashed", "width": 340, "height": 320},
    {"key": "azure-vnet", "title": "Azure Virtual Network (VNet)", "category": "network", "badge": "VNET", "fill": "rgba(240, 249, 255, 0.55)", "stroke": "#0078D4", "strokeStyle": "dashed", "width": 720, "height": 420},
    {"key": "oci-vcn", "title": "Oracle OCI VCN", "category": "network", "badge": "OCI VCN", "fill": "rgba(254, 242, 242, 0.45)", "stroke": "#C74634", "strokeStyle": "dashed", "width": 700, "height": 400},
    {"key": "aws-cloud", "title": "AWS Cloud (Region: ap-south-1)", "category": "cloud", "badge": "AWS CLOUD", "fill": "rgba(255, 247, 237, 0.45)", "stroke": "#EA580C", "strokeStyle": "solid", "width": 880, "height": 520},
    {"key": "azure-cloud", "title": "Microsoft Azure Subscription", "category": "cloud", "badge": "AZURE", "fill": "rgba(239, 246, 255, 0.45)", "stroke": "#0078D4", "strokeStyle": "solid", "width": 860, "height": 500},
    {"key": "gcp-cloud", "title": "Google Cloud Project (GCP)", "category": "cloud", "badge": "GCP", "fill": "rgba(239, 246, 255, 0.45)", "stroke": "#4285F4", "strokeStyle": "solid", "width": 860, "height": 500},
    {"key": "on-prem", "title": "Corporate On-Premises Data Center", "category": "cloud", "badge": "ON-PREM", "fill": "rgba(241, 245, 249, 0.65)", "stroke": "#475569", "strokeStyle": "solid", "width": 520, "height": 360},
    {"key": "k8s-cluster", "title": "Kubernetes Cluster (EKS / AKS / GKE)", "category": "containers", "badge": "K8S CLUSTER", "fill": "rgba(238, 242, 255, 0.52)", "stroke": "#326CE5", "strokeStyle": "solid", "width": 600, "height": 360},
    {"key": "k8s-namespace", "title": "K8s Namespace (prod-core)", "category": "containers", "badge": "NAMESPACE", "fill": "rgba(245, 243, 255, 0.52)", "stroke": "#6366F1", "strokeStyle": "dashed", "width": 440, "height": 280},
    {"key": "docker-host", "title": "Docker Compose / Container Host", "category": "containers", "badge": "DOCKER", "fill": "rgba(240, 249, 255, 0.52)", "stroke": "#2496ED", "strokeStyle": "dashed", "width": 480, "height": 300},
    {"key": "ai-layer", "title": "GenAI & Agentic Layer", "category": "enterprise", "badge": "GENAI", "fill": "rgba(240, 253, 250, 0.58)", "stroke": "#0D9488", "strokeStyle": "dashed", "width": 520, "height": 320},
    {"key": "saas-layer", "title": "Enterprise SaaS & ERP Systems", "category": "enterprise", "badge": "ENTERPRISE", "fill": "rgba(240, 249, 255, 0.55)", "stroke": "#00A1E0", "strokeStyle": "dashed", "width": 540, "height": 300},
    {"key": "swimlane", "title": "Architectural Tier / Swimlane", "category": "enterprise", "badge": "TIER", "fill": "rgba(248, 250, 252, 0.72)", "stroke": "#94A3B8", "strokeStyle": "solid", "width": 680, "height": 220},
]


def _infer_zone_badge(title: str) -> str:
    lower = (title or "").lower()
    if "public subnet" in lower:
        return "PUBLIC SUBNET"
    if "private" in lower and "subnet" in lower:
        return "PRIVATE SUBNET"
    if "data" in lower and "subnet" in lower:
        return "DATA SUBNET"
    if "subnet" in lower:
        return "SUBNET"
    if "vnet" in lower:
        return "VNET"
    if "vcn" in lower:
        return "OCI VCN"
    if "vpc" in lower:
        return "VPC"
    if "availability zone" in lower or re.search(r"\baz[-\s]?\d", lower):
        return "AZ"
    if "dmz" in lower or "perimeter" in lower:
        return "DMZ"
    if "kubernetes" in lower or "k8s" in lower or "eks" in lower or "aks" in lower or "gke" in lower:
        return "K8S CLUSTER"
    if "namespace" in lower:
        return "NAMESPACE"
    if "docker" in lower or "container" in lower:
        return "DOCKER"
    if "aws" in lower:
        return "AWS"
    if "azure" in lower:
        return "AZURE"
    if "gcp" in lower or "google cloud" in lower:
        return "GCP"
    if "oracle" in lower or "oci" in lower:
        return "OCI"
    if "on-prem" in lower or "on prem" in lower or "data center" in lower:
        return "ON-PREM"
    if "ai" in lower or "genai" in lower or "agent" in lower or "bedrock" in lower:
        return "GENAI"
    if "enterprise" in lower or "saas" in lower or "erp" in lower:
        return "ENTERPRISE"
    return "ZONE"


def get_arch_catalog(category: str = "", search: str = "") -> dict:
    """Return available cloud/enterprise architecture icons and VPC/subnet/cloud zone presets."""
    cat = (category or "").strip().lower()
    q = (search or "").strip().lower()

    icons = []
    for key, (provider, accent) in sorted(ICON_META.items()):
        if cat and cat not in ("all", "zones", "groups") and provider != cat:
            continue
        if q and q not in key and q not in provider:
            continue
        icons.append({"iconKey": key, "provider": provider, "accentColor": accent})

    zones = []
    for z in ARCH_ZONE_PRESETS:
        if cat and cat not in ("all", "zones", "groups") and z["category"] != cat:
            continue
        if q and q not in z["key"] and q not in z["title"].lower() and q not in z["badge"].lower():
            continue
        zones.append(z)

    return {
        "icon_count": len(icons),
        "zone_count": len(zones),
        "providers": sorted({p for p, _ in ICON_META.values()}),
        "icons": icons,
        "zones": zones,
    }


def _guess_icon_key(text: str) -> str:
    lower = (text or "").lower()
    checks = [
        (r"snowflake|snowpark", "snowflake"),
        (r"databricks|delta\s*lake|spark", "databricks"),
        (r"mulesoft|anypoint", "salesforce-mulesoft"),
        (r"salesforce|sfdc|agentforce", "salesforce"),
        (r"netsuite", "oracle-netsuite"),
        (r"oracle.*erp|fusion\s*erp", "oracle-erp"),
        (r"oracle.*oic|oracle\s*integration", "oracle-oic"),
        (r"oracle.*oke", "oracle-oke"),
        (r"\boci\b|oracle\s*cloud", "oracle-oci"),
        (r"oracle", "oracle-db"),
        (r"\bsap\b|s/?4hana", "sap"),
        (r"servicenow|itsm", "servicenow"),
        (r"workday", "workday"),
        (r"dynamics\s*365", "dynamics365"),
        (r"power\s*bi|tableau|looker", "powerbi"),
        (r"teams|m365|sharepoint", "m365-teams"),
        (r"slack", "slack"),
        (r"stripe|payment", "stripe"),
        (r"plane|jira", "jira-plane"),
        (r"azure.*aks", "azure-aks"),
        (r"azure.*function", "azure-functions"),
        (r"azure.*openai|ai\s*foundry", "azure-openai"),
        (r"cosmos", "azure-cosmos"),
        (r"apim|api\s*management", "azure-apim"),
        (r"front\s*door", "azure-frontdoor"),
        (r"entra|azure\s*ad", "azure-entra"),
        (r"fabric|synapse|data\s*factory", "azure-synapse"),
        (r"blob|adls", "azure-blob"),
        (r"service\s*bus|event\s*hub", "azure-servicebus"),
        (r"azure.*sql", "azure-sql"),
        (r"bigquery", "gcp-bigquery"),
        (r"cloud\s*run", "gcp-cloudrun"),
        (r"vertex\s*ai", "gcp-vertex"),
        (r"\bgke\b", "gcp-gke"),
        (r"apigee", "gcp-apigee"),
        (r"pub/?sub", "gcp-pubsub"),
        (r"docker", "docker"),
        (r"helm|argocd", "helm"),
        (r"terraform|cdk|cloudformation", "terraform"),
        (r"prometheus|grafana|datadog|otel", "prometheus"),
        (r"istio|mesh|envoy", "k8s-service"),
        (r"ingress|nginx|traefik", "k8s-ingress"),
        (r"cloudfront|cdn", "aws-cloudfront"),
        (r"route\s*53|\bdns\b|cloudflare", "aws-route53"),
        (r"api\s*gateway|apigw", "aws-apigw"),
        (r"transit\s*gateway|nat\s*gateway|privatelink", "aws-vpc-gw"),
        (r"vpn|direct\s*connect|expressroute", "vpn-gateway"),
        (r"load\s*balanc|\balb\b|\bnlb\b|\belb\b", "aws-alb"),
        (r"lambda|serverless", "aws-lambda"),
        (r"fargate|\becs\b", "aws-ecs"),
        (r"\beks\b", "aws-eks"),
        (r"kubernetes|k8s", "kubernetes"),
        (r"\bec2\b", "aws-ec2"),
        (r"\bs3\b|bucket", "aws-s3"),
        (r"redshift", "aws-redshift"),
        (r"dynamo", "aws-dynamodb"),
        (r"aurora|\brds\b", "aws-rds"),
        (r"mongo", "mongodb"),
        (r"mysql|mariadb", "mysql"),
        (r"postgres|sql|database|\bdb\b", "postgres"),
        (r"elasticache|redis|valkey|cache", "redis"),
        (r"\bsqs\b", "aws-sqs"),
        (r"\bsns\b", "aws-sns"),
        (r"eventbridge", "aws-eventbridge"),
        (r"kinesis|firehose", "aws-kinesis"),
        (r"rabbitmq|activemq|queue", "message-queue"),
        (r"kafka|confluent", "kafka"),
        (r"airflow|\bdbt\b|etl|fivetran", "airflow"),
        (r"sagemaker", "aws-sagemaker"),
        (r"bedrock|claude", "aws-bedrock"),
        (r"openai|gpt", "openai-model"),
        (r"gemini", "gemini-model"),
        (r"guardrail", "guardrails"),
        (r"agent|copilot|llm", "llm-agent"),
        (r"\bmcp\b", "mcp-server"),
        (r"vector|pinecone|qdrant|rag", "vector-db"),
        (r"opensearch|elastic", "elasticsearch"),
        (r"cognito|\biam\b", "aws-cognito"),
        (r"\bkms\b|secret|vault", "aws-kms"),
        (r"\bwaf\b|firewall|shield", "aws-waf"),
        (r"cloudwatch", "aws-cloudwatch"),
        (r"step\s*function", "aws-stepfunctions"),
        (r"warehouse|lakehouse", "data-warehouse"),
        (r"on.?prem|datacenter|mainframe", "on-prem-server"),
        (r"mobile|ios|android", "client-mobile"),
        (r"web|browser|react|frontend|client", "client-web"),
        (r"user|customer|team", "users"),
        (r"worker|celery|cron", "worker"),
        (r"webhook|external", "webhook"),
    ]
    for pattern, key in checks:
        if re.search(pattern, lower):
            return key
    return "api-server"


def parse_diagram_code_to_layout(code: str, direction_override: str = "") -> dict:
    """Parse Eraser-style Diagram-as-Code OR Mermaid flowchart syntax into a positioned architecture layout."""
    lines = (code or "").splitlines()
    direction = (direction_override or "LR").upper()
    if direction not in ("LR", "TB"):
        direction = "LR"

    groups = []
    group_stack = []
    nodes_by_alias = {}
    ordered_nodes = []
    edges = []

    def ensure_node(alias: str, label: str = "", icon_key: str = "", sublabel: str = "") -> str:
        key = _sanitize_alias(alias)
        gid = group_stack[-1]["id"] if group_stack else ""
        if key in nodes_by_alias:
            existing = nodes_by_alias[key]
            if label and existing["label"] == alias:
                existing["label"] = label
            if icon_key and icon_key in VALID_ICON_KEYS:
                existing["icon_key"] = icon_key
            if sublabel:
                existing["sublabel"] = sublabel
            if gid and not existing["group_id"]:
                existing["group_id"] = gid
            return key
        clean_label = (label or alias).strip().strip("\"'")
        resolved_icon = icon_key if icon_key in VALID_ICON_KEYS else _guess_icon_key(clean_label)
        entry = {
            "id": key,
            "label": clean_label[:64],
            "sublabel": (sublabel or "").strip().strip("\"'")[:64],
            "icon_key": resolved_icon,
            "group_id": gid,
        }
        nodes_by_alias[key] = entry
        ordered_nodes.append(entry)
        return key

    def parse_mermaid_token(token: str) -> str:
        t = token.strip()
        m = re.match(r'^([A-Za-z0-9_-]+)\s*(?:\[\(([^)]+)\)\]|\(\(([^)]+)\)\)|\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})?$', t)
        if m:
            lbl = m.group(2) or m.group(3) or m.group(4) or m.group(5) or m.group(6) or ""
            return ensure_node(m.group(1), lbl.strip().strip("\"'"))
        return ensure_node(t, t)

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("//", "#", "%%")):
            continue

        dir_m = re.match(r"^(?:direction|flowchart|graph)\s+(LR|RL|TB|TD|BT|right|left|down|up)\b", line, re.I)
        if dir_m:
            d = dir_m.group(1).upper()
            if not direction_override:
                direction = "TB" if d in ("TB", "TD", "BT", "DOWN", "UP") else "LR"
            continue

        if re.match(r"^(?:title|styleMode|colorMode|typeface)\s+", line, re.I):
            continue

        grp_m = re.match(r'^(?:group\s+)?["\']?([^"\'{]+?)["\']?\s*\{$', line, re.I)
        if grp_m:
            gid = f"grp-{len(groups) + 1}"
            grp = {"id": gid, "title": grp_m.group(1).strip()}
            groups.append(grp)
            group_stack.append(grp)
            continue

        sub_m = re.match(r"^subgraph\s+(.+)$", line, re.I)
        if sub_m:
            raw_title = sub_m.group(1).strip().strip("\"'")
            bracket = re.match(r"^[^\s\[]+\s*\[([^\]]+)\]$", raw_title)
            title = bracket.group(1) if bracket else raw_title
            gid = f"grp-{len(groups) + 1}"
            grp = {"id": gid, "title": title}
            groups.append(grp)
            group_stack.append(grp)
            continue

        if line == "}" or line.lower() == "end":
            if group_stack:
                group_stack.pop()
            continue

        edge_m = re.match(
            r"^(.+?)\s*(<->|<-->|<--?>|-\.->|-->|==>|->|>|--\s*[^->]+?\s*-->)\s*(?:\|([^|]+)\|\s*)?([^:]+?)(?:\s*:\s*(.+))?$",
            line,
        )
        if edge_m:
            left_tok, op, pipe_lbl, right_tok, colon_lbl = edge_m.groups()
            inline_m = re.match(r"^--\s*(.+?)\s*-->$", op.strip())
            inline_lbl = inline_m.group(1).strip() if inline_m else ""
            f_id = parse_mermaid_token(left_tok)
            t_id = parse_mermaid_token(right_tok)
            lbl = (pipe_lbl or colon_lbl or inline_lbl or "").strip().strip("\"'")
            edges.append(
                {
                    "from_id": f_id,
                    "to_id": t_id,
                    "label": lbl,
                    "dashed": (".-" in op or "-." in op),
                }
            )
            continue

        node_m = re.match(r'^["\']?([^"\'\[\]]+?)["\']?\s*\[([^\]]+)\]$', line)
        if node_m:
            alias, attrs = node_m.group(1).strip(), node_m.group(2)
            if ":" in attrs:
                ic_m = re.search(r'icon\s*:\s*["\']?([^,"\']+)["\']?', attrs, re.I)
                lb_m = re.search(r'label\s*:\s*["\']?([^,"\']+)["\']?', attrs, re.I)
                sb_m = re.search(r'(?:sub|sublabel|desc)\s*:\s*["\']?([^,"\']+)["\']?', attrs, re.I)
                ensure_node(
                    alias,
                    lb_m.group(1).strip() if lb_m else alias,
                    ic_m.group(1).strip() if ic_m else "",
                    sb_m.group(1).strip() if sb_m else "",
                )
            else:
                ensure_node(alias, attrs.strip())
            continue

        if re.match(r"^[A-Za-z0-9 _-]+$", line):
            ensure_node(line, line)

    return _layout_architecture_spec(
        {
            "title": "Architecture Diagram",
            "direction": direction,
            "groups": groups,
            "nodes": ordered_nodes,
            "edges": edges,
        },
        direction,
    )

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
        frame_title = str(grp.get("title") or "Tier")[:80]
        frames.append(
            {
                "id": f"frame-{uuid.uuid4().hex[:8]}",
                "type": "frame",
                "x": min_x - 36,
                "y": min_y - 48,
                "width": (max_x - min_x) + 72,
                "height": (max_y - min_y) + 84,
                "title": frame_title,
                "badge": _infer_zone_badge(frame_title),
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
