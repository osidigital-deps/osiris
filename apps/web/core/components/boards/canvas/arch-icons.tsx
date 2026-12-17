/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import {
  Activity,
  Bot,
  Box,
  Boxes,
  BrainCircuit,
  Cloud,
  Container,
  Cpu,
  Database,
  FileCode2,
  Flame,
  FolderArchive,
  GitBranch,
  Globe,
  HardDrive,
  KeyRound,
  Layers,
  Lock,
  Mail,
  MessageSquare,
  Monitor,
  Network,
  Radio,
  Router,
  Search,
  Server,
  Shield,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Users,
  Webhook,
  Workflow,
  Zap,
} from "lucide-react";
import type { TArchProvider } from "../types";

export interface IArchIconSpec {
  key: string;
  label: string;
  sublabel: string;
  provider: TArchProvider;
  accent: string;
  bg: string;
  keywords: string[];
}

export interface IArchGroupPreset {
  key: string;
  title: string;
  fill: string;
  stroke: string;
  strokeStyle: "solid" | "dashed";
  width: number;
  height: number;
  badge: string;
}

export const ARCH_CATALOG: IArchIconSpec[] = [
  // AWS Core & Compute
  {
    key: "aws-cloudfront",
    label: "CloudFront",
    sublabel: "Global CDN",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["cdn", "edge", "cache", "aws", "cloudfront", "distribution"],
  },
  {
    key: "aws-apigw",
    label: "API Gateway",
    sublabel: "REST / WebSocket",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["api", "gateway", "rest", "http", "aws", "apigw"],
  },
  {
    key: "aws-alb",
    label: "Load Balancer",
    sublabel: "ALB / NLB",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["alb", "elb", "nlb", "load balancer", "ingress", "aws"],
  },
  {
    key: "aws-lambda",
    label: "AWS Lambda",
    sublabel: "Serverless Fn",
    provider: "aws",
    accent: "#EA580C",
    bg: "#FFF7ED",
    keywords: ["lambda", "serverless", "function", "faas", "aws"],
  },
  {
    key: "aws-ecs",
    label: "ECS / Fargate",
    sublabel: "Containers",
    provider: "aws",
    accent: "#EA580C",
    bg: "#FFF7ED",
    keywords: ["ecs", "fargate", "container", "docker", "aws"],
  },
  {
    key: "aws-eks",
    label: "Amazon EKS",
    sublabel: "Managed K8s",
    provider: "aws",
    accent: "#EA580C",
    bg: "#FFF7ED",
    keywords: ["eks", "kubernetes", "k8s", "cluster", "aws"],
  },
  {
    key: "aws-ec2",
    label: "Amazon EC2",
    sublabel: "Compute VM",
    provider: "aws",
    accent: "#EA580C",
    bg: "#FFF7ED",
    keywords: ["ec2", "vm", "instance", "compute", "server", "aws"],
  },
  {
    key: "aws-s3",
    label: "Amazon S3",
    sublabel: "Object Storage",
    provider: "aws",
    accent: "#16A34A",
    bg: "#F0FDF4",
    keywords: ["s3", "bucket", "storage", "blob", "files", "aws"],
  },
  {
    key: "aws-rds",
    label: "RDS / Aurora",
    sublabel: "PostgreSQL",
    provider: "aws",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["rds", "aurora", "postgres", "mysql", "sql", "database", "aws"],
  },
  {
    key: "aws-dynamodb",
    label: "DynamoDB",
    sublabel: "NoSQL Key-Value",
    provider: "aws",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["dynamodb", "nosql", "table", "database", "aws"],
  },
  {
    key: "aws-sqs",
    label: "Amazon SQS",
    sublabel: "Message Queue",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["sqs", "queue", "async", "dlq", "aws"],
  },
  {
    key: "aws-sns",
    label: "Amazon SNS",
    sublabel: "Pub/Sub Topic",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["sns", "pubsub", "notification", "topic", "aws"],
  },
  {
    key: "aws-eventbridge",
    label: "EventBridge",
    sublabel: "Event Bus",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["eventbridge", "events", "bus", "scheduler", "aws"],
  },
  {
    key: "aws-stepfunctions",
    label: "Step Functions",
    sublabel: "Workflows",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["step functions", "workflow", "orchestration", "state machine", "aws"],
  },
  {
    key: "aws-cognito",
    label: "Cognito / IAM",
    sublabel: "Auth & OIDC",
    provider: "aws",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["cognito", "auth", "iam", "jwt", "oidc", "sso", "aws"],
  },
  {
    key: "aws-waf",
    label: "AWS WAF",
    sublabel: "Firewall & DDoS",
    provider: "aws",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["waf", "firewall", "shield", "security", "aws"],
  },
  {
    key: "aws-cloudwatch",
    label: "CloudWatch",
    sublabel: "Logs & Metrics",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["cloudwatch", "monitoring", "logs", "metrics", "observability", "aws"],
  },

  // AI & GenAI
  {
    key: "aws-bedrock",
    label: "Amazon Bedrock",
    sublabel: "Claude / FM API",
    provider: "ai",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["bedrock", "claude", "llm", "genai", "ai", "aws", "model"],
  },
  {
    key: "llm-agent",
    label: "AI Agent / LLM",
    sublabel: "Reasoning Engine",
    provider: "ai",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["agent", "llm", "ai", "claude", "gpt", "gemini", "copilot"],
  },
  {
    key: "mcp-server",
    label: "MCP Server",
    sublabel: "Tool Protocol",
    provider: "ai",
    accent: "#4F46E5",
    bg: "#EEF2FF",
    keywords: ["mcp", "tools", "protocol", "agent", "connector"],
  },
  {
    key: "vector-db",
    label: "Vector DB",
    sublabel: "pgvector / OpenSearch",
    provider: "ai",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["vector", "embeddings", "rag", "opensearch", "pinecone", "pgvector", "qdrant"],
  },

  // Data & Messaging
  {
    key: "postgres",
    label: "PostgreSQL",
    sublabel: "Primary RDBMS",
    provider: "data",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["postgres", "postgresql", "sql", "db", "database", "rds"],
  },
  {
    key: "redis",
    label: "Redis / Valkey",
    sublabel: "In-Memory Cache",
    provider: "data",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["redis", "valkey", "cache", "elasticache", "session"],
  },
  {
    key: "kafka",
    label: "Kafka / Stream",
    sublabel: "Event Streaming",
    provider: "data",
    accent: "#0F172A",
    bg: "#F1F5F9",
    keywords: ["kafka", "msk", "kinesis", "stream", "broker", "queue"],
  },
  {
    key: "elasticsearch",
    label: "Search Index",
    sublabel: "OpenSearch / ES",
    provider: "data",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["search", "elastic", "opensearch", "index"],
  },
  {
    key: "data-warehouse",
    label: "Data Warehouse",
    sublabel: "Snowflake / Redshift",
    provider: "data",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["warehouse", "snowflake", "redshift", "bigquery", "analytics", "olap"],
  },

  // Generic Infra, Clients & Network
  {
    key: "users",
    label: "Users / Team",
    sublabel: "End Users",
    provider: "infra",
    accent: "#475569",
    bg: "#F8FAFC",
    keywords: ["user", "users", "actor", "customer", "client", "person"],
  },
  {
    key: "client-web",
    label: "Web App",
    sublabel: "React / SPA",
    provider: "infra",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["web", "browser", "frontend", "spa", "react", "next", "client"],
  },
  {
    key: "client-mobile",
    label: "Mobile App",
    sublabel: "iOS / Android",
    provider: "infra",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["mobile", "ios", "android", "phone", "app"],
  },
  {
    key: "api-server",
    label: "API Service",
    sublabel: "Backend / REST",
    provider: "infra",
    accent: "#0F766E",
    bg: "#F0FDFA",
    keywords: ["api", "backend", "service", "server", "django", "node", "fastapi"],
  },
  {
    key: "microservice",
    label: "Microservice",
    sublabel: "Domain Service",
    provider: "infra",
    accent: "#4F46E5",
    bg: "#EEF2FF",
    keywords: ["microservice", "service", "domain", "module"],
  },
  {
    key: "worker",
    label: "Async Worker",
    sublabel: "Background Jobs",
    provider: "infra",
    accent: "#D97706",
    bg: "#FFFBEB",
    keywords: ["worker", "celery", "cron", "job", "async", "consumer"],
  },
  {
    key: "kubernetes",
    label: "Kubernetes",
    sublabel: "Pods & Ingress",
    provider: "infra",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["kubernetes", "k8s", "pod", "helm", "cluster"],
  },
  {
    key: "auth-shield",
    label: "Auth / SSO",
    sublabel: "OAuth2 / SAML",
    provider: "infra",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["auth", "sso", "oauth", "security", "okta", "saml", "rbac"],
  },
  {
    key: "webhook",
    label: "External API",
    sublabel: "3rd-Party Webhook",
    provider: "infra",
    accent: "#64748B",
    bg: "#F8FAFC",
    keywords: ["webhook", "external", "saas", "slack", "teams", "stripe", "third party"],
  },
  {
    key: "cicd",
    label: "CI / CD Pipeline",
    sublabel: "GitHub Actions",
    provider: "infra",
    accent: "#0F172A",
    bg: "#F1F5F9",
    keywords: ["ci", "cd", "github", "deploy", "pipeline", "git"],
  },

  // GCP & Azure
  {
    key: "gcp-cloudrun",
    label: "Cloud Run",
    sublabel: "GCP Serverless",
    provider: "gcp",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "cloud run", "serverless", "container"],
  },
  {
    key: "azure-aks",
    label: "Azure AKS",
    sublabel: "Azure Kubernetes",
    provider: "azure",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["azure", "aks", "microsoft", "cloud", "kubernetes"],
  },
];

export const ARCH_GROUP_PRESETS: IArchGroupPreset[] = [
  {
    key: "aws-cloud",
    title: "AWS Cloud (ap-south-1)",
    fill: "rgba(255, 247, 237, 0.55)",
    stroke: "#FB923C",
    strokeStyle: "dashed",
    width: 780,
    height: 460,
    badge: "AWS",
  },
  {
    key: "vpc",
    title: "VPC (10.0.0.0/16)",
    fill: "rgba(239, 246, 255, 0.5)",
    stroke: "#60A5FA",
    strokeStyle: "dashed",
    width: 680,
    height: 380,
    badge: "VPC",
  },
  {
    key: "private-subnet",
    title: "Private Subnet",
    fill: "rgba(240, 253, 244, 0.55)",
    stroke: "#4ADE80",
    strokeStyle: "dashed",
    width: 440,
    height: 300,
    badge: "Private",
  },
  {
    key: "public-subnet",
    title: "Public / Edge Tier",
    fill: "rgba(245, 243, 255, 0.55)",
    stroke: "#A78BFA",
    strokeStyle: "dashed",
    width: 360,
    height: 300,
    badge: "Edge",
  },
  {
    key: "k8s-cluster",
    title: "Kubernetes Cluster",
    fill: "rgba(238, 242, 255, 0.55)",
    stroke: "#6366F1",
    strokeStyle: "solid",
    width: 560,
    height: 340,
    badge: "K8s",
  },
  {
    key: "ai-layer",
    title: "GenAI & Agentic Layer",
    fill: "rgba(240, 253, 250, 0.6)",
    stroke: "#14B8A6",
    strokeStyle: "dashed",
    width: 480,
    height: 300,
    badge: "AI",
  },
  {
    key: "swimlane",
    title: "Service Boundary / Swimlane",
    fill: "rgba(248, 250, 252, 0.72)",
    stroke: "#94A3B8",
    strokeStyle: "solid",
    width: 640,
    height: 220,
    badge: "Tier",
  },
];

const ARCH_BY_KEY = new Map<string, IArchIconSpec>(ARCH_CATALOG.map((spec) => [spec.key, spec]));

export function getArchIconSpec(key: string): IArchIconSpec {
  const direct = ARCH_BY_KEY.get(key);
  if (direct) return direct;
  const lower = (key || "").toLowerCase();
  const fuzzy = ARCH_CATALOG.find(
    (item) =>
      item.key.includes(lower) ||
      item.label.toLowerCase().includes(lower) ||
      item.keywords.some((kw) => lower.includes(kw) || kw.includes(lower))
  );
  return (
    fuzzy || {
      key: "api-server",
      label: "Service",
      sublabel: "Component",
      provider: "infra",
      accent: "#3B82F6",
      bg: "#EFF6FF",
      keywords: [],
    }
  );
}

export function ArchServiceIcon({
  iconKey,
  className = "size-5",
  color,
}: {
  iconKey: string;
  className?: string;
  color?: string;
}) {
  const style = color ? { color } : undefined;
  switch (iconKey) {
    case "aws-cloudfront":
      return <Globe className={className} style={style} />;
    case "aws-apigw":
      return <Router className={className} style={style} />;
    case "aws-alb":
      return <Network className={className} style={style} />;
    case "aws-lambda":
      return <Zap className={className} style={style} />;
    case "aws-ecs":
      return <Container className={className} style={style} />;
    case "aws-eks":
    case "kubernetes":
    case "azure-aks":
      return <Boxes className={className} style={style} />;
    case "aws-ec2":
      return <Cpu className={className} style={style} />;
    case "aws-s3":
      return <FolderArchive className={className} style={style} />;
    case "aws-rds":
    case "postgres":
    case "data-warehouse":
      return <Database className={className} style={style} />;
    case "aws-dynamodb":
      return <HardDrive className={className} style={style} />;
    case "aws-sqs":
      return <MessageSquare className={className} style={style} />;
    case "aws-sns":
      return <Mail className={className} style={style} />;
    case "aws-eventbridge":
    case "kafka":
      return <Radio className={className} style={style} />;
    case "aws-stepfunctions":
      return <Workflow className={className} style={style} />;
    case "aws-cognito":
      return <KeyRound className={className} style={style} />;
    case "aws-waf":
      return <Shield className={className} style={style} />;
    case "aws-cloudwatch":
      return <Activity className={className} style={style} />;
    case "aws-bedrock":
      return <BrainCircuit className={className} style={style} />;
    case "llm-agent":
      return <Bot className={className} style={style} />;
    case "mcp-server":
      return <Sparkles className={className} style={style} />;
    case "vector-db":
      return <Layers className={className} style={style} />;
    case "redis":
      return <Flame className={className} style={style} />;
    case "elasticsearch":
      return <Search className={className} style={style} />;
    case "users":
      return <Users className={className} style={style} />;
    case "client-web":
      return <Monitor className={className} style={style} />;
    case "client-mobile":
      return <Smartphone className={className} style={style} />;
    case "api-server":
      return <Server className={className} style={style} />;
    case "microservice":
      return <Box className={className} style={style} />;
    case "worker":
      return <FileCode2 className={className} style={style} />;
    case "auth-shield":
      return <ShieldCheck className={className} style={style} />;
    case "webhook":
      return <Webhook className={className} style={style} />;
    case "cicd":
      return <GitBranch className={className} style={style} />;
    case "gcp-cloudrun":
      return <Cloud className={className} style={style} />;
    default:
      return <Lock className={className} style={style} />;
  }
}
