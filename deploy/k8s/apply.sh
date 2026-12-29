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
if [ "$1" = local ]; then
  k rollout status deploy/db --timeout=180s
fi
kubectl apply -f "$manifests" -l sanad/phase=migrate
result=
for _ in $(seq 120); do
  result=$(k get job migrate -o jsonpath='{.status.conditions[?(@.status=="True")].type}')
  case "$result" in *Complete*|*Failed*) break ;; esac
  sleep 5
done
case "$result" in
  *Complete*) ;;
  *) echo "The migration did not finish, so nothing was rolled out."
     k get pods; k logs job/migrate --all-containers --tail=50 || true
     exit 1 ;;
esac
kubectl apply -f "$manifests" -l sanad/phase=app
for d in $(k get deploy -l sanad/phase=app -o name); do k rollout status "$d" --timeout=300s; done
