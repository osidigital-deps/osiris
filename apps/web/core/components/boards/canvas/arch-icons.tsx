/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import {
  Activity,
  BarChart3,
  Bot,
  Box,
  Boxes,
  BrainCircuit,
  Briefcase,
  Building2,
  Cloud,
  Code2,
  Container,
  Cpu,
  CreditCard,
  Database,
  FileCode2,
  Flame,
  FolderArchive,
  GitBranch,
  Globe,
  HardDrive,
  KeyRound,
  Layers,
  Mail,
  MessageSquare,
  Monitor,
  Network,
  Package,
  Radio,
  Router,
  Search,
  Server,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Ticket,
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
  category: "network" | "cloud" | "containers" | "enterprise";
  fill: string;
  stroke: string;
  strokeStyle: "solid" | "dashed";
  width: number;
  height: number;
  badge: string;
}

export const ARCH_CATALOG: IArchIconSpec[] = [
  // ======================== AWS (24) ========================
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
    key: "aws-route53",
    label: "Route 53",
    sublabel: "Managed DNS",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["route53", "dns", "domain", "routing", "aws"],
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
    label: "AWS ALB / NLB",
    sublabel: "Load Balancer",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["alb", "elb", "nlb", "load balancer", "ingress", "aws"],
  },
  {
    key: "aws-vpc-gw",
    label: "Transit / NAT GW",
    sublabel: "VPC Networking",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["vpc", "nat", "igw", "transit gateway", "privatelink", "network", "aws"],
  },
  {
    key: "aws-waf",
    label: "AWS WAF / Shield",
    sublabel: "Edge Firewall",
    provider: "aws",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["waf", "firewall", "shield", "ddos", "security", "aws"],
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
    sublabel: "Serverless Containers",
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
    keywords: ["s3", "bucket", "storage", "blob", "datalake", "files", "aws"],
  },
  {
    key: "aws-rds",
    label: "RDS / Aurora",
    sublabel: "Managed SQL",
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
    key: "aws-elasticache",
    label: "ElastiCache",
    sublabel: "Valkey / Redis",
    provider: "aws",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["elasticache", "redis", "valkey", "memcached", "cache", "aws"],
  },
  {
    key: "aws-redshift",
    label: "Amazon Redshift",
    sublabel: "Cloud DWH",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["redshift", "warehouse", "olap", "analytics", "aws"],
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
    key: "aws-kinesis",
    label: "Kinesis / Firehose",
    sublabel: "Data Streaming",
    provider: "aws",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["kinesis", "firehose", "streaming", "msk", "ingestion", "aws"],
  },
  {
    key: "aws-stepfunctions",
    label: "Step Functions",
    sublabel: "Orchestration",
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
    key: "aws-kms",
    label: "KMS / Secrets",
    sublabel: "Encryption & Vault",
    provider: "aws",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["kms", "secrets manager", "encryption", "vault", "keys", "aws"],
  },
  {
    key: "aws-cloudwatch",
    label: "CloudWatch",
    sublabel: "Logs & Telemetry",
    provider: "aws",
    accent: "#DB2777",
    bg: "#FDF2F8",
    keywords: ["cloudwatch", "monitoring", "logs", "metrics", "observability", "aws"],
  },
  {
    key: "aws-sagemaker",
    label: "SageMaker",
    sublabel: "ML Training & Ops",
    provider: "aws",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["sagemaker", "ml", "mlops", "training", "endpoint", "aws"],
  },

  // ======================== AZURE (13) ========================
  {
    key: "azure-aks",
    label: "Azure AKS",
    sublabel: "Kubernetes Service",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "aks", "kubernetes", "k8s", "microsoft"],
  },
  {
    key: "azure-functions",
    label: "Azure Functions",
    sublabel: "Serverless Compute",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "functions", "serverless", "faas", "microsoft"],
  },
  {
    key: "azure-appservice",
    label: "App Service",
    sublabel: "Web / API Host",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "app service", "webapp", "paas", "microsoft"],
  },
  {
    key: "azure-containerapps",
    label: "Container Apps",
    sublabel: "Serverless Containers",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "container apps", "aca", "docker", "containers"],
  },
  {
    key: "azure-apim",
    label: "Azure APIM",
    sublabel: "API Management",
    provider: "azure",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["azure", "apim", "api management", "gateway"],
  },
  {
    key: "azure-frontdoor",
    label: "Front Door / WAF",
    sublabel: "Global Edge & LB",
    provider: "azure",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["azure", "front door", "app gateway", "cdn", "waf", "load balancer"],
  },
  {
    key: "azure-cosmos",
    label: "Cosmos DB",
    sublabel: "Global NoSQL",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "cosmos", "cosmosdb", "nosql", "database"],
  },
  {
    key: "azure-sql",
    label: "Azure SQL",
    sublabel: "Managed RDBMS",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "sql", "database", "mssql", "postgres"],
  },
  {
    key: "azure-blob",
    label: "Blob / ADLS Gen2",
    sublabel: "Data Lake Storage",
    provider: "azure",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["azure", "blob", "adls", "storage", "datalake"],
  },
  {
    key: "azure-servicebus",
    label: "Service Bus",
    sublabel: "Queue / Event Hubs",
    provider: "azure",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["azure", "service bus", "event hubs", "event grid", "queue", "messaging"],
  },
  {
    key: "azure-entra",
    label: "Entra ID (AD)",
    sublabel: "Identity & SSO",
    provider: "azure",
    accent: "#0369A1",
    bg: "#F0F9FF",
    keywords: ["azure", "entra", "active directory", "aad", "sso", "auth", "identity"],
  },
  {
    key: "azure-openai",
    label: "Azure OpenAI",
    sublabel: "AI Foundry / GPT",
    provider: "azure",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["azure", "openai", "ai foundry", "llm", "gpt", "genai"],
  },
  {
    key: "azure-synapse",
    label: "Microsoft Fabric",
    sublabel: "Synapse / Data Factory",
    provider: "azure",
    accent: "#0F766E",
    bg: "#F0FDFA",
    keywords: ["azure", "fabric", "synapse", "adf", "data factory", "analytics"],
  },

  // ======================== GCP (9) ========================
  {
    key: "gcp-gke",
    label: "Google GKE",
    sublabel: "Managed Kubernetes",
    provider: "gcp",
    accent: "#4285F4",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "gke", "kubernetes", "k8s"],
  },
  {
    key: "gcp-cloudrun",
    label: "Cloud Run",
    sublabel: "GCP Serverless",
    provider: "gcp",
    accent: "#4285F4",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "cloud run", "serverless", "container"],
  },
  {
    key: "gcp-functions",
    label: "Cloud Functions",
    sublabel: "Event Functions",
    provider: "gcp",
    accent: "#4285F4",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "cloud functions", "serverless"],
  },
  {
    key: "gcp-bigquery",
    label: "BigQuery",
    sublabel: "Serverless DWH",
    provider: "gcp",
    accent: "#1A73E8",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "bigquery", "warehouse", "analytics", "sql"],
  },
  {
    key: "gcp-gcs",
    label: "Cloud Storage",
    sublabel: "GCS Buckets",
    provider: "gcp",
    accent: "#1E8E3E",
    bg: "#F0FDF4",
    keywords: ["gcp", "google", "gcs", "storage", "bucket"],
  },
  {
    key: "gcp-pubsub",
    label: "Cloud Pub/Sub",
    sublabel: "Event Messaging",
    provider: "gcp",
    accent: "#4285F4",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "pubsub", "messaging", "queue"],
  },
  {
    key: "gcp-cloudsql",
    label: "Cloud SQL / Spanner",
    sublabel: "Managed Relational",
    provider: "gcp",
    accent: "#1A73E8",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "cloudsql", "spanner", "firestore", "database"],
  },
  {
    key: "gcp-apigee",
    label: "Apigee / Armor",
    sublabel: "API Mgmt & WAF",
    provider: "gcp",
    accent: "#EA4335",
    bg: "#FEF2F2",
    keywords: ["gcp", "google", "apigee", "cloud armor", "api", "gateway"],
  },
  {
    key: "gcp-vertex",
    label: "Vertex AI",
    sublabel: "Gemini & MLOps",
    provider: "gcp",
    accent: "#4285F4",
    bg: "#EFF6FF",
    keywords: ["gcp", "google", "vertex", "gemini", "ai", "ml"],
  },

  // ======================== ORACLE & OCI (6) ========================
  {
    key: "oracle-db",
    label: "Oracle Database",
    sublabel: "Autonomous / Exadata",
    provider: "oracle",
    accent: "#C74634",
    bg: "#FEF2F2",
    keywords: ["oracle", "autonomous", "exadata", "rdbms", "sql", "db", "database"],
  },
  {
    key: "oracle-oci",
    label: "OCI Compute",
    sublabel: "Oracle Cloud Infra",
    provider: "oracle",
    accent: "#C74634",
    bg: "#FEF2F2",
    keywords: ["oracle", "oci", "compute", "vm", "cloud"],
  },
  {
    key: "oracle-oke",
    label: "OCI OKE",
    sublabel: "Oracle Kubernetes",
    provider: "oracle",
    accent: "#C74634",
    bg: "#FEF2F2",
    keywords: ["oracle", "oci", "oke", "kubernetes", "k8s", "containers"],
  },
  {
    key: "oracle-erp",
    label: "Oracle Fusion ERP",
    sublabel: "Finance / SCM / HCM",
    provider: "oracle",
    accent: "#C74634",
    bg: "#FEF2F2",
    keywords: ["oracle", "fusion", "erp", "ebs", "finance", "scm", "hcm"],
  },
  {
    key: "oracle-oic",
    label: "Oracle Integration",
    sublabel: "OIC / SOA Suite",
    provider: "oracle",
    accent: "#B91C1C",
    bg: "#FEF2F2",
    keywords: ["oracle", "oic", "integration", "soa", "esb", "ipaas"],
  },
  {
    key: "oracle-netsuite",
    label: "Oracle NetSuite",
    sublabel: "Cloud ERP / CRM",
    provider: "oracle",
    accent: "#C74634",
    bg: "#FEF2F2",
    keywords: ["oracle", "netsuite", "erp", "accounting", "finance"],
  },

  // ======================== ENTERPRISE SAAS (12) ========================
  {
    key: "salesforce",
    label: "Salesforce",
    sublabel: "CRM / Sales & Service",
    provider: "enterprise",
    accent: "#00A1E0",
    bg: "#F0F9FF",
    keywords: ["salesforce", "sfdc", "crm", "sales cloud", "service cloud", "apex"],
  },
  {
    key: "salesforce-mulesoft",
    label: "MuleSoft",
    sublabel: "Anypoint iPaaS / API",
    provider: "enterprise",
    accent: "#00A1E0",
    bg: "#F0F9FF",
    keywords: ["mulesoft", "salesforce", "anypoint", "esb", "ipaas", "integration"],
  },
  {
    key: "salesforce-data",
    label: "SF Data Cloud",
    sublabel: "Customer 360 / Agentforce",
    provider: "enterprise",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["salesforce", "data cloud", "agentforce", "cdp", "customer 360"],
  },
  {
    key: "sap",
    label: "SAP S/4HANA",
    sublabel: "ERP / SAP BTP",
    provider: "enterprise",
    accent: "#0FAAFF",
    bg: "#F0F9FF",
    keywords: ["sap", "s4hana", "hana", "btp", "erp", "ecc"],
  },
  {
    key: "servicenow",
    label: "ServiceNow",
    sublabel: "ITSM / Workflows",
    provider: "enterprise",
    accent: "#293E40",
    bg: "#F0FDF4",
    keywords: ["servicenow", "snow", "itsm", "cmdb", "ticketing"],
  },
  {
    key: "workday",
    label: "Workday",
    sublabel: "HCM & Financials",
    provider: "enterprise",
    accent: "#005CB9",
    bg: "#EFF6FF",
    keywords: ["workday", "hcm", "hr", "payroll", "finance", "erp"],
  },
  {
    key: "dynamics365",
    label: "Dynamics 365",
    sublabel: "Microsoft CRM / ERP",
    provider: "enterprise",
    accent: "#0078D4",
    bg: "#EFF6FF",
    keywords: ["dynamics", "dynamics365", "microsoft", "crm", "erp", "power platform"],
  },
  {
    key: "powerbi",
    label: "Power BI / Tableau",
    sublabel: "BI & Dashboards",
    provider: "enterprise",
    accent: "#CA8A04",
    bg: "#FEFCE8",
    keywords: ["powerbi", "tableau", "looker", "bi", "analytics", "dashboard", "reporting"],
  },
  {
    key: "m365-teams",
    label: "M365 / Teams",
    sublabel: "SharePoint & Outlook",
    provider: "enterprise",
    accent: "#4F46E5",
    bg: "#EEF2FF",
    keywords: ["teams", "m365", "sharepoint", "outlook", "microsoft", "graph"],
  },
  {
    key: "slack",
    label: "Slack",
    sublabel: "ChatOps & Alerts",
    provider: "enterprise",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["slack", "chatops", "notifications", "alerts", "bot"],
  },
  {
    key: "stripe",
    label: "Stripe / Billing",
    sublabel: "Payments Gateway",
    provider: "enterprise",
    accent: "#635BFF",
    bg: "#EEF2FF",
    keywords: ["stripe", "payments", "billing", "checkout", "fintech"],
  },
  {
    key: "jira-plane",
    label: "Plane / Jira",
    sublabel: "Work Item Tracker",
    provider: "enterprise",
    accent: "#3F76FF",
    bg: "#EFF6FF",
    keywords: ["plane", "jira", "linear", "issues", "tickets", "agile"],
  },

  // ======================== DATA, SNOWFLAKE & STREAMING (12) ========================
  {
    key: "snowflake",
    label: "Snowflake",
    sublabel: "AI Data Cloud",
    provider: "data",
    accent: "#29B5E8",
    bg: "#F0F9FF",
    keywords: ["snowflake", "warehouse", "dwh", "cortex", "snowpark", "data cloud"],
  },
  {
    key: "databricks",
    label: "Databricks",
    sublabel: "Delta Lakehouse",
    provider: "data",
    accent: "#FF3621",
    bg: "#FEF2F2",
    keywords: ["databricks", "spark", "delta", "lakehouse", "unity catalog", "ml"],
  },
  {
    key: "postgres",
    label: "PostgreSQL",
    sublabel: "Primary RDBMS",
    provider: "data",
    accent: "#2563EB",
    bg: "#EFF6FF",
    keywords: ["postgres", "postgresql", "sql", "db", "database", "pgvector"],
  },
  {
    key: "mysql",
    label: "MySQL / MariaDB",
    sublabel: "Relational DB",
    provider: "data",
    accent: "#0369A1",
    bg: "#F0F9FF",
    keywords: ["mysql", "mariadb", "sql", "database"],
  },
  {
    key: "mongodb",
    label: "MongoDB",
    sublabel: "Document Store",
    provider: "data",
    accent: "#16A34A",
    bg: "#F0FDF4",
    keywords: ["mongo", "mongodb", "documentdb", "nosql", "json"],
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
    label: "Apache Kafka",
    sublabel: "Event Streaming",
    provider: "data",
    accent: "#0F172A",
    bg: "#F1F5F9",
    keywords: ["kafka", "confluent", "msk", "stream", "broker", "cdc"],
  },
  {
    key: "airflow",
    label: "Airflow / dbt",
    sublabel: "ETL & Pipelines",
    provider: "data",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["airflow", "dbt", "etl", "elt", "fivetran", "informatica", "pipeline"],
  },
  {
    key: "elasticsearch",
    label: "OpenSearch / ES",
    sublabel: "Full-Text Search",
    provider: "data",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["search", "elastic", "elasticsearch", "opensearch", "index"],
  },
  {
    key: "clickhouse",
    label: "ClickHouse / OLAP",
    sublabel: "Real-Time Analytics",
    provider: "data",
    accent: "#D97706",
    bg: "#FFFBEB",
    keywords: ["clickhouse", "olap", "druid", "pinot", "timeseries", "analytics"],
  },
  {
    key: "vector-db",
    label: "Vector DB",
    sublabel: "pgvector / Pinecone",
    provider: "data",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["vector", "embeddings", "rag", "pinecone", "qdrant", "pgvector", "milvus"],
  },
  {
    key: "data-warehouse",
    label: "Data Lakehouse",
    sublabel: "Bronze / Silver / Gold",
    provider: "data",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["warehouse", "lakehouse", "iceberg", "medallion", "analytics"],
  },

  // ======================== CONTAINERS, K8S & DEVOPS (10) ========================
  {
    key: "docker",
    label: "Docker Container",
    sublabel: "App Image / Runtime",
    provider: "containers",
    accent: "#2496ED",
    bg: "#F0F9FF",
    keywords: ["docker", "container", "dockerfile", "compose", "runtime"],
  },
  {
    key: "kubernetes",
    label: "Kubernetes Pod",
    sublabel: "Deployment / Replica",
    provider: "containers",
    accent: "#326CE5",
    bg: "#EFF6FF",
    keywords: ["kubernetes", "k8s", "pod", "deployment", "container", "cluster"],
  },
  {
    key: "k8s-ingress",
    label: "K8s Ingress / GW",
    sublabel: "NGINX / Envoy",
    provider: "containers",
    accent: "#326CE5",
    bg: "#EFF6FF",
    keywords: ["ingress", "nginx", "traefik", "envoy", "gateway", "k8s"],
  },
  {
    key: "k8s-service",
    label: "Service Mesh",
    sublabel: "Istio / Cilium / mTLS",
    provider: "containers",
    accent: "#4F46E5",
    bg: "#EEF2FF",
    keywords: ["istio", "cilium", "linkerd", "mesh", "mtls", "service", "k8s"],
  },
  {
    key: "container-registry",
    label: "Image Registry",
    sublabel: "ECR / ACR / GHCR",
    provider: "containers",
    accent: "#0284C7",
    bg: "#F0F9FF",
    keywords: ["ecr", "acr", "gcr", "ghcr", "docker hub", "registry", "container"],
  },
  {
    key: "helm",
    label: "Helm / ArgoCD",
    sublabel: "GitOps Delivery",
    provider: "containers",
    accent: "#EA580C",
    bg: "#FFF7ED",
    keywords: ["helm", "argocd", "flux", "gitops", "k8s"],
  },
  {
    key: "terraform",
    label: "Terraform / IaC",
    sublabel: "CDK / CloudFormation",
    provider: "containers",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["terraform", "iac", "cdk", "cloudformation", "pulumi", "infra"],
  },
  {
    key: "cicd",
    label: "CI / CD Pipeline",
    sublabel: "GitHub Actions",
    provider: "containers",
    accent: "#0F172A",
    bg: "#F1F5F9",
    keywords: ["ci", "cd", "github", "gitlab", "jenkins", "deploy", "pipeline"],
  },
  {
    key: "prometheus",
    label: "Prometheus / OTel",
    sublabel: "Grafana & Traces",
    provider: "containers",
    accent: "#E6522C",
    bg: "#FFF7ED",
    keywords: ["prometheus", "grafana", "datadog", "otel", "opentelemetry", "monitoring"],
  },
  {
    key: "vault",
    label: "Secrets Vault",
    sublabel: "HashiCorp / KMS",
    provider: "containers",
    accent: "#475569",
    bg: "#F8FAFC",
    keywords: ["vault", "hashicorp", "secrets", "certs", "tls"],
  },

  // ======================== GENAI & AGENTIC (6) ========================
  {
    key: "aws-bedrock",
    label: "Amazon Bedrock",
    sublabel: "Claude / FM API",
    provider: "ai",
    accent: "#0D9488",
    bg: "#F0FDFA",
    keywords: ["bedrock", "claude", "anthropic", "llm", "genai", "ai", "aws"],
  },
  {
    key: "llm-agent",
    label: "AI Agent / LLM",
    sublabel: "Agentic Orchestrator",
    provider: "ai",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["agent", "llm", "ai", "claude", "langgraph", "copilot"],
  },
  {
    key: "mcp-server",
    label: "MCP Server",
    sublabel: "Model Context Tools",
    provider: "ai",
    accent: "#4F46E5",
    bg: "#EEF2FF",
    keywords: ["mcp", "tools", "protocol", "agent", "connector"],
  },
  {
    key: "openai-model",
    label: "OpenAI / GPT",
    sublabel: "Chat & Embeddings",
    provider: "ai",
    accent: "#10A37F",
    bg: "#F0FDF4",
    keywords: ["openai", "gpt", "whisper", "chatgpt", "llm", "ai"],
  },
  {
    key: "gemini-model",
    label: "Google Gemini",
    sublabel: "Multimodal Model",
    provider: "ai",
    accent: "#4285F4",
    bg: "#EFF6FF",
    keywords: ["gemini", "google", "multimodal", "llm", "ai"],
  },
  {
    key: "guardrails",
    label: "AI Guardrails",
    sublabel: "PII / Safety / Eval",
    provider: "ai",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["guardrails", "safety", "pii", "redaction", "eval", "governance", "ai"],
  },

  // ======================== NETWORKING, SECURITY & CORE INFRA (14) ========================
  {
    key: "users",
    label: "Users / Personas",
    sublabel: "Customers & Staff",
    provider: "infra",
    accent: "#475569",
    bg: "#F8FAFC",
    keywords: ["user", "users", "actor", "customer", "persona", "team"],
  },
  {
    key: "client-web",
    label: "Web App",
    sublabel: "React / Next.js SPA",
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
    key: "dns",
    label: "DNS / Cloudflare",
    sublabel: "Edge Routing",
    provider: "infra",
    accent: "#F97316",
    bg: "#FFF7ED",
    keywords: ["dns", "cloudflare", "domain", "edge", "cdn"],
  },
  {
    key: "load-balancer",
    label: "Load Balancer",
    sublabel: "L4/L7 Reverse Proxy",
    provider: "infra",
    accent: "#7C3AED",
    bg: "#F5F3FF",
    keywords: ["load balancer", "lb", "proxy", "caddy", "nginx", "haproxy", "network"],
  },
  {
    key: "firewall",
    label: "Firewall / WAF",
    sublabel: "Security Group / NACL",
    provider: "infra",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["firewall", "waf", "nacl", "security group", "zero trust", "network"],
  },
  {
    key: "vpn-gateway",
    label: "VPN / Direct Link",
    sublabel: "Direct Connect / MPLS",
    provider: "infra",
    accent: "#0F766E",
    bg: "#F0FDFA",
    keywords: ["vpn", "direct connect", "expressroute", "ipsec", "hybrid", "network", "peering"],
  },
  {
    key: "api-server",
    label: "API Service",
    sublabel: "REST / GraphQL / gRPC",
    provider: "infra",
    accent: "#0F766E",
    bg: "#F0FDFA",
    keywords: ["api", "backend", "service", "server", "django", "node", "fastapi", "grpc"],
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
    sublabel: "Celery / Background",
    provider: "infra",
    accent: "#D97706",
    bg: "#FFFBEB",
    keywords: ["worker", "celery", "cron", "job", "async", "consumer"],
  },
  {
    key: "message-queue",
    label: "Message Broker",
    sublabel: "RabbitMQ / ActiveMQ",
    provider: "infra",
    accent: "#EA580C",
    bg: "#FFF7ED",
    keywords: ["rabbitmq", "activemq", "amqp", "queue", "broker", "messaging"],
  },
  {
    key: "auth-shield",
    label: "SSO / Identity",
    sublabel: "Okta / Auth0 / SAML",
    provider: "infra",
    accent: "#DC2626",
    bg: "#FEF2F2",
    keywords: ["auth", "sso", "oauth", "okta", "auth0", "saml", "rbac", "security"],
  },
  {
    key: "on-prem-server",
    label: "On-Prem Server",
    sublabel: "Legacy / Mainframe",
    provider: "infra",
    accent: "#475569",
    bg: "#F8FAFC",
    keywords: ["onprem", "on-premises", "datacenter", "legacy", "mainframe", "server"],
  },
  {
    key: "webhook",
    label: "External API",
    sublabel: "3rd-Party Webhook",
    provider: "infra",
    accent: "#64748B",
    bg: "#F8FAFC",
    keywords: ["webhook", "external", "saas", "third party", "partner", "integration"],
  },
];

export const ARCH_GROUP_PRESETS: IArchGroupPreset[] = [
  // Network, VPC & Subnet Containers
  {
    key: "vpc",
    title: "VPC (10.0.0.0/16)",
    category: "network",
    fill: "rgba(240, 253, 250, 0.48)",
    stroke: "#0D9488",
    strokeStyle: "dashed",
    width: 760,
    height: 440,
    badge: "VPC",
  },
  {
    key: "public-subnet",
    title: "Public Subnet (10.0.1.0/24)",
    category: "network",
    fill: "rgba(240, 253, 244, 0.55)",
    stroke: "#22C55E",
    strokeStyle: "dashed",
    width: 380,
    height: 300,
    badge: "PUBLIC SUBNET",
  },
  {
    key: "private-subnet",
    title: "Private App Subnet (10.0.10.0/24)",
    category: "network",
    fill: "rgba(239, 246, 255, 0.55)",
    stroke: "#3B82F6",
    strokeStyle: "dashed",
    width: 440,
    height: 300,
    badge: "PRIVATE SUBNET",
  },
  {
    key: "data-subnet",
    title: "Isolated Data Subnet (10.0.20.0/24)",
    category: "network",
    fill: "rgba(238, 242, 255, 0.55)",
    stroke: "#4F46E5",
    strokeStyle: "dashed",
    width: 420,
    height: 280,
    badge: "DATA SUBNET",
  },
  {
    key: "az-zone",
    title: "Availability Zone (AZ-1)",
    category: "network",
    fill: "rgba(248, 250, 252, 0.5)",
    stroke: "#64748B",
    strokeStyle: "dashed",
    width: 340,
    height: 420,
    badge: "AZ",
  },
  {
    key: "dmz-perimeter",
    title: "DMZ / Security Perimeter",
    category: "network",
    fill: "rgba(254, 242, 242, 0.45)",
    stroke: "#EF4444",
    strokeStyle: "dashed",
    width: 340,
    height: 320,
    badge: "DMZ",
  },
  {
    key: "azure-vnet",
    title: "Azure Virtual Network (VNet)",
    category: "network",
    fill: "rgba(240, 249, 255, 0.55)",
    stroke: "#0078D4",
    strokeStyle: "dashed",
    width: 720,
    height: 420,
    badge: "VNET",
  },
  {
    key: "oci-vcn",
    title: "Oracle OCI VCN",
    category: "network",
    fill: "rgba(254, 242, 242, 0.45)",
    stroke: "#C74634",
    strokeStyle: "dashed",
    width: 700,
    height: 400,
    badge: "OCI VCN",
  },

  // Cloud Account / Region Boundaries
  {
    key: "aws-cloud",
    title: "AWS Cloud (Region: ap-south-1)",
    category: "cloud",
    fill: "rgba(255, 247, 237, 0.45)",
    stroke: "#EA580C",
    strokeStyle: "solid",
    width: 880,
    height: 520,
    badge: "AWS CLOUD",
  },
  {
    key: "azure-cloud",
    title: "Microsoft Azure Subscription",
    category: "cloud",
    fill: "rgba(239, 246, 255, 0.45)",
    stroke: "#0078D4",
    strokeStyle: "solid",
    width: 860,
    height: 500,
    badge: "AZURE",
  },
  {
    key: "gcp-cloud",
    title: "Google Cloud Project (GCP)",
    category: "cloud",
    fill: "rgba(239, 246, 255, 0.45)",
    stroke: "#4285F4",
    strokeStyle: "solid",
    width: 860,
    height: 500,
    badge: "GCP",
  },
  {
    key: "on-prem",
    title: "Corporate On-Premises Data Center",
    category: "cloud",
    fill: "rgba(241, 245, 249, 0.65)",
    stroke: "#475569",
    strokeStyle: "solid",
    width: 520,
    height: 360,
    badge: "ON-PREM",
  },

  // Container & K8s Boundaries
  {
    key: "k8s-cluster",
    title: "Kubernetes Cluster (EKS / AKS / GKE)",
    category: "containers",
    fill: "rgba(238, 242, 255, 0.52)",
    stroke: "#326CE5",
    strokeStyle: "solid",
    width: 600,
    height: 360,
    badge: "K8S CLUSTER",
  },
  {
    key: "k8s-namespace",
    title: "K8s Namespace (prod-core)",
    category: "containers",
    fill: "rgba(245, 243, 255, 0.52)",
    stroke: "#6366F1",
    strokeStyle: "dashed",
    width: 440,
    height: 280,
    badge: "NAMESPACE",
  },
  {
    key: "docker-host",
    title: "Docker Compose / Container Host",
    category: "containers",
    fill: "rgba(240, 249, 255, 0.52)",
    stroke: "#2496ED",
    strokeStyle: "dashed",
    width: 480,
    height: 300,
    badge: "DOCKER",
  },

  // Logical & Enterprise Tiers
  {
    key: "ai-layer",
    title: "GenAI & Agentic Layer",
    category: "enterprise",
    fill: "rgba(240, 253, 250, 0.58)",
    stroke: "#0D9488",
    strokeStyle: "dashed",
    width: 520,
    height: 320,
    badge: "GENAI",
  },
  {
    key: "saas-layer",
    title: "Enterprise SaaS & ERP Systems",
    category: "enterprise",
    fill: "rgba(240, 249, 255, 0.55)",
    stroke: "#00A1E0",
    strokeStyle: "dashed",
    width: 540,
    height: 300,
    badge: "ENTERPRISE",
  },
  {
    key: "swimlane",
    title: "Architectural Tier / Swimlane",
    category: "enterprise",
    fill: "rgba(248, 250, 252, 0.72)",
    stroke: "#94A3B8",
    strokeStyle: "solid",
    width: 680,
    height: 220,
    badge: "TIER",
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

/** Distinctive custom SVG brand emblems for flagship cloud, enterprise SaaS, data & container platforms. */
function BrandEmblem({ kind, className, color }: { kind: string; className: string; color?: string }) {
  const c = color || "currentColor";
  switch (kind) {
    case "snowflake":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="2" strokeLinecap="round" className={className}>
          <path d="M12 2v20M2 12h20M4.93 4.93l14.14 14.14M19.07 4.93L4.93 19.07" />
          <path d="M9.5 4.5L12 7l2.5-2.5M9.5 19.5L12 17l2.5 2.5M4.5 9.5L7 12l-2.5 2.5M19.5 9.5L17 12l2.5 2.5" />
        </svg>
      );
    case "salesforce":
      return (
        <svg viewBox="0 0 24 24" fill={c} className={className}>
          <path d="M9.8 6.4a4.4 4.4 0 0 1 7.3 1.4 3.6 3.6 0 0 1 1.1 7 3.4 3.4 0 0 1-3.1 2.2H7.2a3.8 3.8 0 0 1-1.4-7.3 4.3 4.3 0 0 1 4-3.3Z" />
        </svg>
      );
    case "oracle":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="2.6" className={className}>
          <rect x="2.5" y="7" width="19" height="10" rx="5" />
        </svg>
      );
    case "azure":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="2" strokeLinejoin="round" className={className}>
          <path d="M13.5 3.5L6.5 19h4l1.8-4.5h4.8L18.5 19H21L13.5 3.5Z" />
          <path d="M3 16.5L8.2 7.5 10.5 12 6.8 18.5H3Z" fill={c} fillOpacity="0.22" />
        </svg>
      );
    case "databricks":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="2" strokeLinejoin="round" className={className}>
          <path d="M12 3L3 8l9 5 9-5-9-5Z" fill={c} fillOpacity="0.18" />
          <path d="M3 12.5l9 5 9-5" />
          <path d="M3 16.5l9 5 9-5" />
        </svg>
      );
    case "kubernetes":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="1.9" strokeLinecap="round" className={className}>
          <polygon points="12,2.5 20,7.2 20,16.8 12,21.5 4,16.8 4,7.2" fill={c} fillOpacity="0.12" />
          <circle cx="12" cy="12" r="2.6" />
          <path d="M12 5.5v3.9M12 14.6v3.9M6.5 8.8l3.3 1.9M14.2 13.3l3.3 1.9M17.5 8.8l-3.3 1.9M9.8 13.3l-3.3 1.9" />
        </svg>
      );
    case "docker":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="1.8" strokeLinejoin="round" className={className}>
          <rect x="4" y="10" width="3.5" height="3" rx="0.5" fill={c} fillOpacity="0.2" />
          <rect x="8.2" y="10" width="3.5" height="3" rx="0.5" fill={c} fillOpacity="0.2" />
          <rect x="12.4" y="10" width="3.5" height="3" rx="0.5" fill={c} fillOpacity="0.2" />
          <rect x="8.2" y="6.2" width="3.5" height="3" rx="0.5" fill={c} fillOpacity="0.2" />
          <rect x="12.4" y="6.2" width="3.5" height="3" rx="0.5" fill={c} fillOpacity="0.2" />
          <path d="M2.5 14.2h16.5c1.5 0 2.5-.7 2.8-1.7-.9-.3-1.8-.2-2.4.2-.2-1-.9-1.8-1.8-2.2" />
          <path d="M3 14.2c.6 3.5 3.4 5.3 7.8 5.3 4.4 0 7.7-2 8.7-5.3" />
        </svg>
      );
    case "sap":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className}>
          <path
            d="M2 5h20l-6 14H2V5Z"
            fill={c}
            fillOpacity="0.18"
            stroke={c}
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
          <text x="5.2" y="15" fontSize="7.5" fontWeight="800" fill={c} fontFamily="Inter, sans-serif">
            SAP
          </text>
        </svg>
      );
    case "kafka":
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke={c} strokeWidth="2" className={className}>
          <circle cx="8" cy="12" r="2.8" fill={c} fillOpacity="0.18" />
          <circle cx="17" cy="5.5" r="2.2" />
          <circle cx="17" cy="12" r="2.2" />
          <circle cx="17" cy="18.5" r="2.2" />
          <path d="M10.4 10.4L15 6.8M10.8 12H14.8M10.4 13.6L15 17.2" />
        </svg>
      );
    default:
      return <Cloud className={className} style={{ color: c }} />;
  }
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
    // Custom brand emblems
    case "snowflake":
      return <BrandEmblem kind="snowflake" className={className} color={color} />;
    case "salesforce":
    case "salesforce-mulesoft":
    case "salesforce-data":
      return <BrandEmblem kind="salesforce" className={className} color={color} />;
    case "oracle-db":
    case "oracle-oci":
    case "oracle-oke":
    case "oracle-erp":
    case "oracle-oic":
    case "oracle-netsuite":
      return <BrandEmblem kind="oracle" className={className} color={color} />;
    case "databricks":
      return <BrandEmblem kind="databricks" className={className} color={color} />;
    case "docker":
    case "aws-ecs":
    case "azure-containerapps":
      return <BrandEmblem kind="docker" className={className} color={color} />;
    case "kubernetes":
    case "aws-eks":
    case "azure-aks":
    case "gcp-gke":
    case "k8s-ingress":
    case "k8s-service":
      return <BrandEmblem kind="kubernetes" className={className} color={color} />;
    case "sap":
      return <BrandEmblem kind="sap" className={className} color={color} />;
    case "kafka":
      return <BrandEmblem kind="kafka" className={className} color={color} />;
    case "azure-appservice":
    case "azure-apim":
    case "azure-frontdoor":
    case "azure-synapse":
      return <BrandEmblem kind="azure" className={className} color={color} />;

    // Networking & Edge
    case "aws-cloudfront":
    case "aws-route53":
    case "dns":
      return <Globe className={className} style={style} />;
    case "aws-apigw":
    case "gcp-apigee":
      return <Router className={className} style={style} />;
    case "aws-alb":
    case "aws-vpc-gw":
    case "load-balancer":
    case "vpn-gateway":
      return <Network className={className} style={style} />;
    case "aws-waf":
    case "firewall":
      return <Shield className={className} style={style} />;
    case "guardrails":
      return <ShieldAlert className={className} style={style} />;

    // Compute & Serverless
    case "aws-lambda":
    case "azure-functions":
    case "gcp-functions":
      return <Zap className={className} style={style} />;
    case "aws-ec2":
      return <Cpu className={className} style={style} />;
    case "gcp-cloudrun":
      return <Cloud className={className} style={style} />;
    case "container-registry":
      return <Package className={className} style={style} />;
    case "helm":
      return <Boxes className={className} style={style} />;
    case "terraform":
      return <Code2 className={className} style={style} />;

    // Storage & Databases
    case "aws-s3":
    case "azure-blob":
    case "gcp-gcs":
      return <FolderArchive className={className} style={style} />;
    case "aws-rds":
    case "aws-redshift":
    case "azure-sql":
    case "gcp-bigquery":
    case "gcp-cloudsql":
    case "postgres":
    case "mysql":
    case "mongodb":
    case "clickhouse":
    case "data-warehouse":
      return <Database className={className} style={style} />;
    case "aws-dynamodb":
    case "azure-cosmos":
      return <HardDrive className={className} style={style} />;
    case "redis":
    case "aws-elasticache":
      return <Flame className={className} style={style} />;
    case "elasticsearch":
      return <Search className={className} style={style} />;
    case "vector-db":
      return <Layers className={className} style={style} />;

    // Messaging & Orchestration
    case "aws-sqs":
    case "azure-servicebus":
    case "message-queue":
    case "slack":
    case "m365-teams":
      return <MessageSquare className={className} style={style} />;
    case "aws-sns":
      return <Mail className={className} style={style} />;
    case "aws-eventbridge":
    case "aws-kinesis":
    case "gcp-pubsub":
      return <Radio className={className} style={style} />;
    case "aws-stepfunctions":
    case "airflow":
    case "servicenow":
      return <Workflow className={className} style={style} />;

    // Security & Observability
    case "aws-cognito":
    case "aws-kms":
    case "azure-entra":
    case "vault":
      return <KeyRound className={className} style={style} />;
    case "auth-shield":
      return <ShieldCheck className={className} style={style} />;
    case "aws-cloudwatch":
    case "prometheus":
      return <Activity className={className} style={style} />;

    // AI & GenAI
    case "aws-bedrock":
    case "aws-sagemaker":
    case "azure-openai":
    case "gcp-vertex":
    case "openai-model":
    case "gemini-model":
      return <BrainCircuit className={className} style={style} />;
    case "llm-agent":
      return <Bot className={className} style={style} />;
    case "mcp-server":
      return <Sparkles className={className} style={style} />;

    // Enterprise & Core Infra
    case "powerbi":
      return <BarChart3 className={className} style={style} />;
    case "workday":
    case "dynamics365":
      return <Briefcase className={className} style={style} />;
    case "stripe":
      return <CreditCard className={className} style={style} />;
    case "jira-plane":
      return <Ticket className={className} style={style} />;
    case "on-prem-server":
      return <Building2 className={className} style={style} />;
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
    case "webhook":
      return <Webhook className={className} style={style} />;
    case "cicd":
      return <GitBranch className={className} style={style} />;
    default:
      return <Container className={className} style={style} />;
  }
}
