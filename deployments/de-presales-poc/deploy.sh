#!/usr/bin/env bash
# Deploy one commit's plane-backend image to the PSR box (DE-PreSales-POC,
# EC2 i-026cd310551c8f711, account 702024837763, ap-south-1). Runs as root ON
# the box. Started by .github/workflows/deploy-psr-containers.yml over SSM
# Run Command on every push to master; can also be run by hand on the box:
#
#   bash /opt/plane-build/plane/deployments/de-presales-poc/deploy.sh \
#     <full-commit-sha> <ecr-registry-host>
#
# Unlike deployments/hades/deploy.sh, this box never builds an image: the
# GitHub Actions job already built plane-backend:wit-<sha7> on an x86_64
# runner (this box is x86_64 too - no cross-arch step, unlike hades' arm64)
# and pushed it to ECR. This script only:
#   1. pulls that tag from ECR and re-tags it to the bare local name the
#      compose file already expects (deployments/de-presales-poc/docker-
#      compose.yaml's services read plane-backend:${IMAGE_TAG})
#   2. pg_dump's the shared standalone-postgres "plane" database
#   3. backs up .env and docker-compose.yaml, syncs docker-compose.yaml,
#      and writes the new IMAGE_TAG into /opt/plane/.env
#   4. runs the migrator to completion BEFORE recreating api (schema first)
#   5. recreates api, worker, beat-worker; waits for HTTP 200 through the
#      proxy
#   6. on any failure after step 3, restores the previous IMAGE_TAG and
#      docker-compose.yaml and restarts the previous images. Migrations are
#      NOT reversed (same reasoning as hades: ours are additive, the old
#      image runs fine against the migrated schema).
#   7. removes old wit-* images pulled onto this box
#
# What it deliberately never touches: live and space (stock pinned
# makeplane/plane-live and plane-space images - nothing here rebuilds them)
# and proxy (its own rarely-changing custom Caddy build) - same scope as
# hades' own script, which also only ever recreates api/worker/beat-
# worker(/web). proxy's image tag happens to read the same IMAGE_TAG var in
# the compose file, but since this script never names "proxy" in a `compose
# up`, docker never touches the running proxy container over this.
set -Eeuo pipefail

SHA_FULL=${1:?usage: deploy.sh <full commit sha> <ecr registry host>}
ECR_REGISTRY=${2:?usage: deploy.sh <full commit sha> <ecr registry host>}
[[ $SHA_FULL =~ ^[0-9a-f]{40}$ ]] || { echo "not a full commit sha: $SHA_FULL" >&2; exit 2; }
SHA=${SHA_FULL:0:7}
TAG=wit-$SHA
TS=$(date -u +%Y%m%dT%H%M%SZ)
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SRC_COMPOSE=$SCRIPT_DIR/docker-compose.yaml
PLANE_DIR=/opt/plane
DB_DIR=/opt/standalone-db
LOG_DIR=$PLANE_DIR/logs
LOG=$LOG_DIR/deploy-$TAG-$TS.log
ENV_FILE=$PLANE_DIR/.env
ENV_BACKUP=$ENV_FILE.pre-$TAG-$TS
COMPOSE_FILE=$PLANE_DIR/docker-compose.yaml
COMPOSE_BACKUP=$COMPOSE_FILE.pre-$TAG-$TS
KEEP_PULLS=3 # wit-* images kept on this box for rollback, besides the one running

mkdir -p "$LOG_DIR" "$PLANE_DIR/backups"
exec 9>/var/lock/plane-deploy.lock
flock -n 9 || { echo "another deploy is running" >&2; exit 3; }

step() { echo "[$(date -u +%H:%M:%S)] $*"; }
fail_tail() { echo "---- last lines of $LOG ----"; tail -n 60 "$LOG" || true; }
compose() { (cd "$PLANE_DIR" && docker compose "$@"); }

PREV_TAG=$(sed -n 's/^IMAGE_TAG=//p' "$ENV_FILE" | tail -n1)
PREV_TAG=${PREV_TAG:-psr-manual}
step "deploying $TAG (running: $PREV_TAG); log $LOG"

if [[ $PREV_TAG == "$TAG" ]]; then
  step "$TAG is already deployed; nothing to do"
  exit 0
fi

# ---------------------------------------------------------------- 1. pull
step "pulling plane-backend:$TAG from $ECR_REGISTRY"
docker pull "$ECR_REGISTRY/plane-backend:$TAG" >>"$LOG" 2>&1
docker tag "$ECR_REGISTRY/plane-backend:$TAG" "plane-backend:$TAG"

# --------------------------------------------------------------- 2. backup
DUMP=$PLANE_DIR/backups/plane-pre-$TAG-$TS.sql.gz
step "pg_dump to $DUMP"
. "$ENV_FILE" # POSIX ".", needs ./ for the current dir - see the Phase 3/5 gotcha
(cd "$DB_DIR" && docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB") | gzip >"$DUMP"
gzip -t "$DUMP"
(( $(stat -c %s "$DUMP") > 1000 )) || { step "dump is suspiciously small; stopping before any change"; exit 1; }
cp -p "$ENV_FILE" "$ENV_BACKUP"
if [[ -f $COMPOSE_FILE ]]; then
  cp -p "$COMPOSE_FILE" "$COMPOSE_BACKUP"
fi

rollback() {
  step "ROLLING BACK to $PREV_TAG"
  cp -p "$ENV_BACKUP" "$ENV_FILE"
  if [[ -f $COMPOSE_BACKUP ]]; then
    cp -p "$COMPOSE_BACKUP" "$COMPOSE_FILE"
  fi
  compose up -d --no-deps --pull never api worker beat-worker >>"$LOG" 2>&1 || true
  step "rolled back; .env restored from $ENV_BACKUP; database dump $DUMP"
  fail_tail
  exit 1
}
trap rollback ERR

# ------------------------------------------------------- 3. switch the tag
if [[ -f $SRC_COMPOSE && ! $SRC_COMPOSE -ef $COMPOSE_FILE ]]; then
  step "syncing docker-compose.yaml"
  cp "$SRC_COMPOSE" "$COMPOSE_FILE"
  if [[ -f $COMPOSE_BACKUP ]]; then
    diff -u "$COMPOSE_BACKUP" "$COMPOSE_FILE" >>"$LOG" || true
  fi
fi
if grep -q '^IMAGE_TAG=' "$ENV_FILE"; then
  sed -i -E "s/^IMAGE_TAG=.*/IMAGE_TAG=$TAG/" "$ENV_FILE"
else
  printf 'IMAGE_TAG=%s\n' "$TAG" >>"$ENV_FILE"
fi

# ---------------------------------------------------------- 4. migrations
step "running migrator"
compose up -d --no-deps --pull never migrator >>"$LOG" 2>&1
for _ in $(seq 120); do # up to 10 minutes
  read -r STATUS CODE RESTARTS < <(docker inspect -f '{{.State.Status}} {{.State.ExitCode}} {{.RestartCount}}' plane-migrator-1)
  [[ $STATUS == exited || $RESTARTS -gt 0 ]] && break
  sleep 5
done
docker logs plane-migrator-1 2>&1 | grep -E 'Applying|Error|Traceback' | tail -n 40 || true
if [[ $STATUS != exited || $CODE != 0 || $RESTARTS -gt 0 ]]; then
  step "migrator did not finish cleanly (status=$STATUS exit=$CODE restarts=$RESTARTS)"
  docker logs --tail 60 plane-migrator-1 >>"$LOG" 2>&1 || true
  false # -> rollback
fi

# ------------------------------------------------------- 5. app containers
step "recreating api, worker, beat-worker"
compose up -d --no-deps --pull never api worker beat-worker >>"$LOG" 2>&1

healthy=0
for _ in $(seq 36); do # up to 3 minutes; api returns 502 for ~30 s while warming up
  api=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:${PROXY_HOST_PORT:-8096}/api/instances/ || true)
  if [[ $api == 200 ]]; then healthy=1; break; fi
  sleep 5
done
if (( ! healthy )); then
  step "health check failed (api=$api)"
  docker logs --tail 60 plane-api-1 >>"$LOG" 2>&1 || true
  false # -> rollback
fi
for c in plane-api-1 plane-worker-1 plane-beat-worker-1; do
  [[ $(docker inspect -f '{{.State.Status}}' "$c") == running ]] || { step "$c is not running"; false; }
done
trap - ERR
step "deployed $TAG: api=$api"
compose ps --format '{{.Service}}\t{{.Image}}\t{{.Status}}' | grep -E '^(api|worker|beat-worker|migrator)\b' || true

# ---------------------------------------------------------------- 6. tidy up
step "removing old pulled images (keeping $TAG and $KEEP_PULLS before it)"
docker images plane-backend --format '{{.CreatedAt}}\t{{.Repository}}:{{.Tag}}' |
  grep -E $'\tplane-backend:wit-' | sort -r | cut -f2 |
  grep -vx -e "plane-backend:$TAG" -e "plane-backend:$PREV_TAG" |
  tail -n +$((KEEP_PULLS + 1)) |
  xargs -r docker rmi >>"$LOG" 2>&1 || true
docker image prune -f >>"$LOG" 2>&1 || true
find "$LOG_DIR" -name 'deploy-*.log' -mtime +30 -delete || true
step "done"
