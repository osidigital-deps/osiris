#!/usr/bin/env bash
# Deploy David (Teams bot for the DE Growth Roadmap) to AWS Lambda.
#
# Creates or updates: ECR repository, DynamoDB table, IAM role, Lambda function with a public Function URL,
# and the weekday 9:30 AM IST schedule. It touches nothing of Max's or Plane's.
#
# Usage:
#   AWS_PROFILE=psr-osidigital-mfa bash apps/david-bot/deploy_lambda.sh --env-file /path/to/david_bot_env.txt
#
# The env file is sourced by bash, so wrap DAVID_EXECUTIVES in single quotes. See README.md for its contents.
set -Eeuo pipefail

REGION="${AWS_REGION:-ap-south-1}"
NAME="osiris-david-bot"
ROLE_NAME="${NAME}-lambda-role"
TABLE_NAME="osiris-david-chat-context"
RULE_NAME="osiris-david-weekdays-930am-ist"

if [[ "${1:-}" == "--env-file" && -f "${2:-}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$2"
  set +a
elif [[ $# -gt 0 ]]; then
  echo "Usage: $0 [--env-file FILE]  (the file must exist)" >&2
  exit 2
fi

: "${TEAMS_BOT_APP_ID:?TEAMS_BOT_APP_ID is required}"
: "${TEAMS_BOT_APP_PASSWORD:?TEAMS_BOT_APP_PASSWORD is required}"
: "${TEAMS_BOT_TENANT_ID:?TEAMS_BOT_TENANT_ID is required}"
: "${DAVID_LAMBDA_AUTH_TOKEN:?DAVID_LAMBDA_AUTH_TOKEN is required}"
: "${MAX_BOT_SERVICE_TOKEN:?MAX_BOT_SERVICE_TOKEN is required (the same value Max and Plane use)}"
: "${DAVID_EXECUTIVES:?DAVID_EXECUTIVES is required}"
: "${DAVID_OWNER_EMAIL:?DAVID_OWNER_EMAIL is required}"

# Stop before building if the owner isn't one of the executives: the schedule reads Plane as the owner.
python3 - <<'PY'
import json, os, sys

people = json.loads(os.environ["DAVID_EXECUTIVES"])
emails = [p["teams_email"].lower() for p in people if p["name"]]
if os.environ["DAVID_OWNER_EMAIL"].lower() not in emails:
    sys.exit("DAVID_OWNER_EMAIL must be the teams_email of someone in DAVID_EXECUTIVES")
print(f"{len(people)} executives configured")
PY

if [[ -z "${ANTHROPIC_API_KEY:-}" ]]; then
  ANTHROPIC_API_KEY=$(aws ssm get-parameter --region "$REGION" --name "/plane/anthropic-api-key" --with-decryption --query 'Parameter.Value' --output text 2>/dev/null || true)
fi
: "${ANTHROPIC_API_KEY:?ANTHROPIC_API_KEY must be set in env or SSM /plane/anthropic-api-key}"
export ANTHROPIC_API_KEY TABLE_NAME

ACCOUNT_ID=$(aws sts get-caller-identity --query 'Account' --output text)
REGISTRY="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"
FUNC_ARN="arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:${NAME}"
REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
IMAGE="${REGISTRY}/${NAME}:david-$(date +%Y%m%d%H%M%S)"

echo "[1/6] Building and pushing $IMAGE..."
aws ecr describe-repositories --region "$REGION" --repository-names "$NAME" >/dev/null 2>&1 || \
  aws ecr create-repository --region "$REGION" --repository-name "$NAME" --image-scanning-configuration scanOnPush=true >/dev/null
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
  -f "$REPO_ROOT/apps/david-bot/Dockerfile" -t "$IMAGE" --push "$REPO_ROOT"

echo "[2/6] Ensuring DynamoDB table $TABLE_NAME..."
if ! aws dynamodb describe-table --region "$REGION" --table-name "$TABLE_NAME" >/dev/null 2>&1; then
  aws dynamodb create-table --region "$REGION" --table-name "$TABLE_NAME" \
    --attribute-definitions AttributeName=conversation_id,AttributeType=S AttributeName=ts_id,AttributeType=S \
    --key-schema AttributeName=conversation_id,KeyType=HASH AttributeName=ts_id,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST >/dev/null
  aws dynamodb wait table-exists --region "$REGION" --table-name "$TABLE_NAME"
  aws dynamodb update-time-to-live --region "$REGION" --table-name "$TABLE_NAME" \
    --time-to-live-specification "Enabled=true,AttributeName=ttl" >/dev/null
fi

echo "[3/6] Ensuring IAM role $ROLE_NAME..."
if ! aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE_NAME" --policy-arn "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
  sleep 10 # a new role takes a moment to become usable
fi
aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name "${NAME}-inline" --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": [\"dynamodb:PutItem\", \"dynamodb:Query\", \"dynamodb:DeleteItem\"],
     \"Resource\": \"arn:aws:dynamodb:${REGION}:${ACCOUNT_ID}:table/${TABLE_NAME}\"},
    {\"Effect\": \"Allow\", \"Action\": \"lambda:InvokeFunction\", \"Resource\": \"${FUNC_ARN}\"}
  ]
}"

echo "[4/6] Deploying Lambda $NAME..."
# Settings go through a private file, so the secrets don't show up in the process list.
ENV_JSON=$(mktemp)
trap 'rm -f "$ENV_JSON"' EXIT
python3 - > "$ENV_JSON" <<'PY'
import json, os

required = [
    "TEAMS_BOT_APP_ID", "TEAMS_BOT_APP_PASSWORD", "TEAMS_BOT_TENANT_ID", "DAVID_LAMBDA_AUTH_TOKEN",
    "MAX_BOT_SERVICE_TOKEN", "ANTHROPIC_API_KEY", "DAVID_EXECUTIVES", "DAVID_OWNER_EMAIL",
]
optional = ["DAVID_CLAUDE_MODEL", "DAVID_PROJECT", "PLANE_BASE_URL", "PLANE_WORKSPACE_SLUG", "MAX_BOT_EMAIL_MAP",
            "PRISM_API_KEY", "PRISM_MCP_URL"]
settings = {name: os.environ[name] for name in required}
settings.update({name: os.environ[name] for name in optional if os.environ.get(name)})
settings["CONTEXT_TABLE_NAME"] = os.environ["TABLE_NAME"]
settings["MAX_BOT_EMAIL_DOMAIN_ALIASES"] = os.environ.get("MAX_BOT_EMAIL_DOMAIN_ALIASES", "osius.com=osidigital.com")
print(json.dumps({"Variables": settings}))
PY
SETTINGS=(--region "$REGION" --function-name "$NAME" --timeout 300 --memory-size 1024 --environment "file://$ENV_JSON")
if aws lambda get-function --region "$REGION" --function-name "$NAME" >/dev/null 2>&1; then
  aws lambda update-function-configuration "${SETTINGS[@]}" >/dev/null
  aws lambda wait function-updated --region "$REGION" --function-name "$NAME"
  aws lambda update-function-code --region "$REGION" --function-name "$NAME" --image-uri "$IMAGE" >/dev/null
  aws lambda wait function-updated --region "$REGION" --function-name "$NAME"
else
  aws lambda create-function "${SETTINGS[@]}" --package-type Image --code "ImageUri=$IMAGE" \
    --role "arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}" >/dev/null
  aws lambda wait function-active-v2 --region "$REGION" --function-name "$NAME"
fi

echo "[5/6] Ensuring the Function URL..."
# Public because Teams calls it. Every Teams request is checked for a valid Microsoft token.
FUNC_URL=$(aws lambda get-function-url-config --region "$REGION" --function-name "$NAME" --query 'FunctionUrl' --output text 2>/dev/null || true)
if [[ -z "$FUNC_URL" || "$FUNC_URL" == "None" ]]; then
  FUNC_URL=$(aws lambda create-function-url-config --region "$REGION" --function-name "$NAME" --auth-type NONE --query 'FunctionUrl' --output text)
  aws lambda add-permission --region "$REGION" --function-name "$NAME" --statement-id "FunctionURLAllowPublicAccess" \
    --action "lambda:InvokeFunctionUrl" --principal "*" --function-url-auth-type NONE >/dev/null
fi

echo "[6/6] Scheduling weekdays at 9:30 AM IST..."
RULE_ARN=$(aws events put-rule --region "$REGION" --name "$RULE_NAME" --schedule-expression "cron(0 4 ? * MON-FRI *)" \
  --state ENABLED --description "David: Monday roadmap status and weekday reminders" --query 'RuleArn' --output text)
aws lambda add-permission --region "$REGION" --function-name "$NAME" --statement-id "AllowEventBridge" \
  --action "lambda:InvokeFunction" --principal "events.amazonaws.com" --source-arn "$RULE_ARN" >/dev/null 2>&1 || true
aws events put-targets --region "$REGION" --rule "$RULE_NAME" \
  --targets "[{\"Id\":\"david-daily\",\"Arn\":\"${FUNC_ARN}\",\"Input\":\"{\\\"_david_daily\\\":true}\"}]" >/dev/null

# Schedules people set up in a chat: David looks every five minutes for ones that are due.
TICK_ARN=$(aws events put-rule --region "$REGION" --name "osiris-david-schedules" --schedule-expression "cron(0/5 * * * ? *)" \
  --state ENABLED --description "David: schedules set up in chats" --query 'RuleArn' --output text)
aws lambda add-permission --region "$REGION" --function-name "$NAME" --statement-id "AllowEventBridgeSchedules" \
  --action "lambda:InvokeFunction" --principal "events.amazonaws.com" --source-arn "$TICK_ARN" >/dev/null 2>&1 || true
aws events put-targets --region "$REGION" --rule "osiris-david-schedules" \
  --targets "[{\"Id\":\"david-schedules\",\"Arn\":\"${FUNC_ARN}\",\"Input\":\"{\\\"_david_tick\\\":true}\"}]" >/dev/null

echo "Teams messaging endpoint: ${FUNC_URL%/}/teams/bot"
echo "Health:                   ${FUNC_URL%/}/health"
