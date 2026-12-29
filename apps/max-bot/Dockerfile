# AWS Lambda container image for Max (Teams Bot + Anthropic Claude + Plane MCP)
# Build from repo root:
#   docker build --platform linux/amd64 -f apps/max-bot/Dockerfile -t osiris-max-bot:latest .
FROM public.ecr.aws/lambda/python:3.12

# Install build tools for cryptography / cffi if needed
RUN dnf install -y gcc libffi-devel && dnf clean all

# Install Plane MCP server (our fork with boards, meetings, timesheets, workitems, etc.)
COPY apps/mcp-server /opt/plane-mcp
RUN pip install --no-cache-dir /opt/plane-mcp

# Install Max Lambda dependencies
COPY apps/max-bot/requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

# Copy Max Lambda handler & modules
COPY apps/max-bot/teams_auth.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/context_store.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/m365_connector.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/preferences.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/mcp_agent.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/daily_digest.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/presales_digest.py ${LAMBDA_TASK_ROOT}/
COPY apps/max-bot/lambda_handler.py ${LAMBDA_TASK_ROOT}/

CMD ["lambda_handler.handler"]
