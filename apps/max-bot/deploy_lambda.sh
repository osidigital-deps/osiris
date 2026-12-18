#!/usr/bin/env bash
# Deploy Max (Teams Bot -> AWS Lambda LLM with Anthropic API + Plane MCP) to AWS.
#
# Creates/updates:
#   1. ECR repository `osiris-max-bot` and pushes linux/amd64 container image
#   2. DynamoDB table `osiris-max-chat-context` (on-demand, 7-day TTL)
#   3. IAM role `osiris-max-bot-lambda-role` (CloudWatch logs, DynamoDB, self-invoke)
#   4. Lambda function `osiris-max-bot` (1024 MB, 120s timeout) with public HTTPS Function URL
#   5. Syncs MAX_BOT_SERVICE_TOKEN into PSR EC2 /opt/plane/.env (optional --sync-psr)
#
# Usage:
#   AWS_PROFILE=psr-osidigital-mfa bash apps/max-bot/deploy_lambda.sh --env-file /path/to/max_bot_env.txt [--sync-psr]
set -Eeuo pipefail

REGION="${AWS_REGION:-ap-south-1}"
FUNC_NAME="${MAX_LAMBDA_NAME:-osiris-max-bot}"
ECR_REPO="${MAX_ECR_REPO:-osiris-max-bot}"
ROLE_NAME="${MAX_ROLE_NAME:-osiris-max-bot-lambda-role}"
TABLE_NAME="${MAX_CONTEXT_TABLE:-osiris-max-chat-context}"
PSR_INSTANCE_ID="${PSR_INSTANCE_ID:-i-026cd310551c8f711}"
ENV_FILE=""
SYNC_PSR=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file) ENV_FILE="$2"; shift 2 ;;
    --sync-psr) SYNC_PSR=1; shift ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [[ -n "$ENV_FILE" && -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

: "${TEAMS_BOT_APP_ID:?TEAMS_BOT_APP_ID is required}"
: "${TEAMS_BOT_APP_PASSWORD:?TEAMS_BOT_APP_PASSWORD is required}"
: "${TEAMS_BOT_TENANT_ID:?TEAMS_BOT_TENANT_ID is required}"
: "${MAX_LAMBDA_AUTH_TOKEN:?MAX_LAMBDA_AUTH_TOKEN is required}"
: "${MAX_BOT_SERVICE_TOKEN:?MAX_BOT_SERVICE_TOKEN is required}"

PLANE_BASE_URL="${PLANE_BASE_URL:-https://d3go7t1io89c7p.cloudfront.net}"
PLANE_WORKSPACE_SLUG="${PLANE_WORKSPACE_SLUG:-de-presales}"

# Read ANTHROPIC_API_KEY from SSM (/plane/anthropic-api-key) if not already in env
if [[ -z "${ANTHROPIC_API_KEY:-}" ]]; then
  ANTHROPIC_API_KEY=$(aws ssm get-parameter --region "$REGION" --name "/plane/anthropic-api-key" --with-decryption --query 'Parameter.Value' --output text 2>/dev/null || true)
fi
: "${ANTHROPIC_API_KEY:?ANTHROPIC_API_KEY must be set in env or SSM /plane/anthropic-api-key}"

ACCOUNT_ID=$(aws sts get-caller-identity --query 'Account' --output text)
ECR_URI="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${ECR_REPO}"
REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
IMAGE_TAG="max-$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)"

echo "[1/6] Ensuring ECR repo $ECR_REPO exists..."
aws ecr describe-repositories --region "$REGION" --repository-names "$ECR_REPO" >/dev/null 2>&1 || \
  aws ecr create-repository --region "$REGION" --repository-name "$ECR_REPO" --image-scanning-configuration scanOnPush=true >/dev/null

echo "[2/6] Building and pushing linux/amd64 Lambda container image ${ECR_URI}:${IMAGE_TAG}..."
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"
docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
  -f "$REPO_ROOT/apps/max-bot/Dockerfile" \
  -t "${ECR_URI}:${IMAGE_TAG}" \
  -t "${ECR_URI}:latest" \
  --push "$REPO_ROOT"

echo "[3/6] Ensuring DynamoDB context table $TABLE_NAME exists..."
if ! aws dynamodb describe-table --region "$REGION" --table-name "$TABLE_NAME" >/dev/null 2>&1; then
  aws dynamodb create-table \
    --region "$REGION" \
    --table-name "$TABLE_NAME" \
    --attribute-definitions AttributeName=conversation_id,AttributeType=S AttributeName=ts_id,AttributeType=S \
    --key-schema AttributeName=conversation_id,KeyType=HASH AttributeName=ts_id,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST >/dev/null
  aws dynamodb wait table-exists --region "$REGION" --table-name "$TABLE_NAME"
  aws dynamodb update-time-to-live --region "$REGION" --table-name "$TABLE_NAME" \
    --time-to-live-specification "Enabled=true,AttributeName=ttl" >/dev/null
fi

echo "[4/6] Ensuring IAM execution role $ROLE_NAME exists..."
TRUST_DOC='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
if ! aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document "$TRUST_DOC" >/dev/null
  aws iam attach-role-policy --role-name "$ROLE_NAME" --policy-arn "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
  sleep 8
fi
POLICY_DOC=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["dynamodb:PutItem", "dynamodb:Query", "dynamodb:GetItem", "dynamodb:DeleteItem", "dynamodb:UpdateItem"],
      "Resource": "arn:aws:dynamodb:${REGION}:${ACCOUNT_ID}:table/${TABLE_NAME}"
    },
    {
      "Effect": "Allow",
      "Action": ["lambda:InvokeFunction"],
      "Resource": "arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:${FUNC_NAME}"
    }
  ]
}
EOF
)
aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name "osiris-max-bot-inline" --policy-document "$POLICY_DOC"
ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}"

ENV_JSON=$(python3 -c '
import json, os
vars_map = {
    "TEAMS_BOT_APP_ID": os.environ["TEAMS_BOT_APP_ID"],
    "TEAMS_BOT_APP_PASSWORD": os.environ["TEAMS_BOT_APP_PASSWORD"],
    "TEAMS_BOT_TENANT_ID": os.environ["TEAMS_BOT_TENANT_ID"],
    "MAX_LAMBDA_AUTH_TOKEN": os.environ["MAX_LAMBDA_AUTH_TOKEN"],
    "MAX_BOT_SERVICE_TOKEN": os.environ["MAX_BOT_SERVICE_TOKEN"],
    "ANTHROPIC_API_KEY": os.environ["ANTHROPIC_API_KEY"],
    "PLANE_BASE_URL": os.environ.get("PLANE_BASE_URL", "https://d3go7t1io89c7p.cloudfront.net"),
    "PLANE_WORKSPACE_SLUG": os.environ.get("PLANE_WORKSPACE_SLUG", "de-presales"),
    "CONTEXT_TABLE_NAME": os.environ.get("MAX_CONTEXT_TABLE", "osiris-max-chat-context"),
    "MAX_CLAUDE_MODEL": os.environ.get("MAX_CLAUDE_MODEL", "claude-sonnet-5-5"),
    "MAX_CLAUDE_EFFORT": os.environ.get("MAX_CLAUDE_EFFORT", "medium"),
    "MAX_DIGEST_TIMEZONE": os.environ.get("MAX_DIGEST_TIMEZONE", "Asia/Kolkata"),
    "MAX_DIGEST_OWNER_EMAIL": os.environ.get("MAX_DIGEST_OWNER_EMAIL", "sdoddi@osius.com"),
    "MAX_BOT_EMAIL_DOMAIN_ALIASES": os.environ.get("MAX_BOT_EMAIL_DOMAIN_ALIASES", "osius.com=osidigital.com"),
}
if os.environ.get("MAX_BOT_EMAIL_MAP"):
    vars_map["MAX_BOT_EMAIL_MAP"] = os.environ["MAX_BOT_EMAIL_MAP"]
if os.environ.get("PLANE_MCP_URL"):
    vars_map["PLANE_MCP_URL"] = os.environ["PLANE_MCP_URL"]
if os.environ.get("M365_MCP_URL"):
    vars_map["M365_MCP_URL"] = os.environ["M365_MCP_URL"]
if os.environ.get("M365_MCP_API_KEY"):
    vars_map["M365_MCP_API_KEY"] = os.environ["M365_MCP_API_KEY"]
if os.environ.get("MAX_M365_OWNER_EMAILS"):
    vars_map["MAX_M365_OWNER_EMAILS"] = os.environ["MAX_M365_OWNER_EMAILS"]
print(json.dumps({"Variables": vars_map}))
')

echo "[5/6] Deploying Lambda function $FUNC_NAME..."
if aws lambda get-function --region "$REGION" --function-name "$FUNC_NAME" >/dev/null 2>&1; then
  aws lambda update-function-code --region "$REGION" --function-name "$FUNC_NAME" --image-uri "${ECR_URI}:${IMAGE_TAG}" >/dev/null
  aws lambda wait function-updated --region "$REGION" --function-name "$FUNC_NAME"
  aws lambda update-function-configuration \
    --region "$REGION" \
    --function-name "$FUNC_NAME" \
    --timeout 120 \
    --memory-size 1024 \
    --environment "$ENV_JSON" >/dev/null
  aws lambda wait function-updated --region "$REGION" --function-name "$FUNC_NAME"
else
  aws lambda create-function \
    --region "$REGION" \
    --function-name "$FUNC_NAME" \
    --package-type Image \
    --code "ImageUri=${ECR_URI}:${IMAGE_TAG}" \
    --role "$ROLE_ARN" \
    --timeout 120 \
    --memory-size 1024 \
    --environment "$ENV_JSON" >/dev/null
  aws lambda wait function-active-v2 --region "$REGION" --function-name "$FUNC_NAME"
fi

echo "[6/7] Ensuring HTTPS Lambda Function URL exists..."
FUNC_URL=$(aws lambda get-function-url-config --region "$REGION" --function-name "$FUNC_NAME" --query 'FunctionUrl' --output text 2>/dev/null || true)
if [[ -z "$FUNC_URL" || "$FUNC_URL" == "None" ]]; then
  FUNC_URL=$(aws lambda create-function-url-config --region "$REGION" --function-name "$FUNC_NAME" --auth-type NONE --query 'FunctionUrl' --output text)
  aws lambda add-permission \
    --region "$REGION" \
    --function-name "$FUNC_NAME" \
    --statement-id "FunctionURLAllowPublicAccess" \
    --action "lambda:InvokeFunctionUrl" \
    --principal "*" \
    --function-url-auth-type NONE >/dev/null 2>&1 || true
fi

echo "[7/7] Configuring EventBridge daily (9AM/4PM IST) & weekly Thursday (6PM IST) schedules..."
FUNC_ARN="arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:${FUNC_NAME}"
for RULE_DEF in "osiris-max-digest-9am-ist|cron(30 3 * * ? *)|morning" "osiris-max-digest-4pm-ist|cron(30 10 * * ? *)|afternoon"; do
  IFS='|' read -r RULE_NAME CRON_EXPR SLOT_NAME <<< "$RULE_DEF"
  RULE_ARN=$(aws events put-rule \
    --region "$REGION" \
    --name "$RULE_NAME" \
    --schedule-expression "$CRON_EXPR" \
    --state ENABLED \
    --description "Max Osiris Teams deadline digest (${SLOT_NAME} IST)" \
    --query 'RuleArn' --output text)
  aws lambda add-permission \
    --region "$REGION" \
    --function-name "$FUNC_NAME" \
    --statement-id "AllowEventBridge-${RULE_NAME}" \
    --action "lambda:InvokeFunction" \
    --principal "events.amazonaws.com" \
    --source-arn "$RULE_ARN" >/dev/null 2>&1 || true
  aws events put-targets \
    --region "$REGION" \
    --rule "$RULE_NAME" \
    --targets "[{\"Id\":\"max-digest-${SLOT_NAME}\",\"Arn\":\"${FUNC_ARN}\",\"Input\":\"{\\\"_max_digest_slot\\\":\\\"${SLOT_NAME}\\\"}\"}]" >/dev/null
done

WEEKLY_RULE_NAME="osiris-max-presales-weekly-thu-ist"
WEEKLY_RULE_ARN=$(aws events put-rule \
  --region "$REGION" \
  --name "$WEEKLY_RULE_NAME" \
  --schedule-expression "cron(30 12 ? * THU *)" \
  --state ENABLED \
  --description "Max Osiris Presales Weekly Digest (Thursday 6:00 PM IST)" \
  --query 'RuleArn' --output text)
aws lambda add-permission \
  --region "$REGION" \
  --function-name "$FUNC_NAME" \
  --statement-id "AllowEventBridge-${WEEKLY_RULE_NAME}" \
  --action "lambda:InvokeFunction" \
  --principal "events.amazonaws.com" \
  --source-arn "$WEEKLY_RULE_ARN" >/dev/null 2>&1 || true
aws events put-targets \
  --region "$REGION" \
  --rule "$WEEKLY_RULE_NAME" \
  --targets "[{\"Id\":\"max-presales-weekly\",\"Arn\":\"${FUNC_ARN}\",\"Input\":\"{\\\"_max_weekly_digest\\\":true,\\\"days\\\":7}\"}]" >/dev/null

if [[ "$SYNC_PSR" == "1" ]]; then
  echo "[PSR] Syncing MAX_BOT_SERVICE_TOKEN to PSR EC2 /opt/plane/.env and recreating api..."
  B64_TOKEN=$(printf '%s' "$MAX_BOT_SERVICE_TOKEN" | base64)
  CMD_ID=$(aws ssm send-command \
    --region "$REGION" \
    --instance-ids "$PSR_INSTANCE_ID" \
    --document-name "AWS-RunShellScript" \
    --parameters "{\"commands\":[\"TOK=\$(echo ${B64_TOKEN} | base64 -d)\",\"if grep -q '^MAX_BOT_SERVICE_TOKEN=' /opt/plane/.env; then sed -i -E \\\"s|^MAX_BOT_SERVICE_TOKEN=.*|MAX_BOT_SERVICE_TOKEN=\${TOK}|\\\" /opt/plane/.env; else printf 'MAX_BOT_SERVICE_TOKEN=%s\\\\n' \\\"\${TOK}\\\" >> /opt/plane/.env; fi\",\"cd /opt/plane && docker compose up -d --no-deps --pull never api\"]}" \
    --query 'Command.CommandId' --output text)
  echo "PSR SSM Command ID: $CMD_ID"
fi

echo "============================================================"
echo "Max Lambda Function URL : ${FUNC_URL}"
echo "Teams Bot Endpoint      : ${FUNC_URL%/}/teams/bot"
echo "Direct Agent Endpoint   : ${FUNC_URL%/}/agent"
echo "Health Endpoint         : ${FUNC_URL%/}/health"
echo "============================================================"
