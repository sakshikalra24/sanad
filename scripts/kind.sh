#!/usr/bin/env bash
# Runs the Kubernetes deployment on a local kind cluster. Needs docker, kind, kubectl and built images
# (docker compose build).
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/dev-env.sh
set -a; . ./.env; set +a
o=deploy/k8s/overlays/local
mkdir -p $o/secrets
cp deploy/local/{aws_local.py,api.locations} lambdas/ingest/handler.py $o/
url() { echo "postgresql+psycopg://$1:$DB_PASSWORD@db:5432/sanad"; }
umask 077
# Env files cannot hold line breaks, so the keys are separate files.
printf %b "$JWT_PUBLIC_KEY" > $o/secrets/jwt.pub
printf %b "$JWT_PRIVATE_KEY" > $o/secrets/jwt.key
printf 'POSTGRES_PASSWORD=%s\nADMIN_DATABASE_URL=%s\n' "$DB_PASSWORD" "$(url postgres)" > $o/secrets/admin.env
printf 'DATABASE_URL=%s\n' "$(url identity_app)" > $o/secrets/identity.env
printf 'DATABASE_URL=%s\nAGENT_KEYS={"invoice-reviewer":"%s"}\n' "$(url gateway_app)" "$AGENT_KEY_SHA256" > $o/secrets/gateway.env
printf 'DATABASE_URL=%s\nAGENT_KEY=%s\n' "$(url review_app)" "$AGENT_KEY" > $o/secrets/review.env

grep -qx sanad <<<"$(kind get clusters 2>/dev/null)" || kind create cluster --name sanad --wait 120s
# Only the images built here. The cluster pulls the public ones itself.
kind load docker-image --name sanad sanad/{identity,gateway,review,web}:latest
deploy/k8s/apply.sh local
echo "Open it with: kubectl -n sanad port-forward svc/web 8080"
