#!/usr/bin/env bash
# Migrate, then roll out:  deploy/k8s/apply.sh local|aws
# A failed migration stops here, with the previous version still serving. Because old pods run
# during the rollout, every migration must work with the version before it.
set -euo pipefail
cd "$(dirname "$0")"
manifests=$(mktemp); trap 'rm -f "$manifests"' EXIT
kubectl kustomize "overlays/$1" > "$manifests"
k() { kubectl -n sanad "$@"; }

k delete job migrate --ignore-not-found
kubectl apply -f "$manifests" -l sanad/phase=setup
if [ "$1" = aws ]; then
  k wait externalsecret --all --for=condition=Ready --timeout=120s
fi
if ! k wait job/migrate --for=condition=Complete --timeout=600s; then
  k logs job/migrate --all-containers --tail=50
  exit 1
fi
kubectl apply -f "$manifests" -l sanad/phase=app
for d in $(k get deploy -l sanad/phase=app -o name); do k rollout status "$d" --timeout=300s; done
