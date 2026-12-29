#!/usr/bin/env bash
# Fills the AWS overlay from `terraform output github_variables`, passed as environment variables.
set -euo pipefail
cd "$(dirname "$0")/overlays/aws"
: "${AWS_REGION:?}" "${UPLOADS_BUCKET:?}" "${JOBS_QUEUE_URL:?}" "${ECR_REGISTRY:?}" "${IMAGE_TAG:?}"
cat > aws.env <<EOF
AWS_REGION=$AWS_REGION
UPLOADS_BUCKET=$UPLOADS_BUCKET
JOBS_QUEUE_URL=$JOBS_QUEUE_URL
COOKIE_SECURE=$([ -n "${CERTIFICATE_ARN:-}" ] && echo true || echo false)
EOF
{
  echo "images:"
  for s in identity gateway review web; do
    echo "  - { name: sanad/$s, newName: $ECR_REGISTRY/sanad/$s, newTag: \"$IMAGE_TAG\" }"
  done
  if [ -n "${CERTIFICATE_ARN:-}" ]; then
    cat <<EOF
patches:
  - patch: |
      apiVersion: networking.k8s.io/v1
      kind: Ingress
      metadata:
        name: sanad
        annotations:
          alb.ingress.kubernetes.io/certificate-arn: $CERTIFICATE_ARN
          alb.ingress.kubernetes.io/listen-ports: '[{"HTTP": 80}, {"HTTPS": 443}]'
          alb.ingress.kubernetes.io/ssl-redirect: "443"
EOF
  fi
} >> kustomization.yaml
[ -n "${CERTIFICATE_ARN:-}" ] || echo "warning: no CERTIFICATE_ARN, so the site uses plain HTTP. Demo data only." >&2
