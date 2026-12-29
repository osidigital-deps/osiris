# AWS Lambda container image for David (Teams bot for the DE Growth Roadmap)
# Build from repo root:
#   docker build --platform linux/amd64 -f apps/david-bot/Dockerfile -t osiris-david-bot:latest .
FROM public.ecr.aws/docker/library/debian:stable-slim AS fonts
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core

FROM public.ecr.aws/lambda/python:3.12

# For PDFs: the built-in PDF fonts only cover Western European letters.
COPY --from=fonts /usr/share/fonts/truetype/dejavu/ ${LAMBDA_TASK_ROOT}/fonts/

COPY apps/david-bot/requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

# Shared with Max: Teams sign-in, chat memory, Plane sign-in and the Claude call.
# mcp_agent imports m365_connector, but David never uses it.
COPY apps/max-bot/teams_auth.py apps/max-bot/context_store.py apps/max-bot/preferences.py apps/max-bot/mcp_agent.py apps/max-bot/m365_connector.py ${LAMBDA_TASK_ROOT}/

COPY apps/david-bot/*.py ${LAMBDA_TASK_ROOT}/

CMD ["lambda_handler.handler"]
