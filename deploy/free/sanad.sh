#!/usr/bin/env bash
# Sanad on the AWS Free plan. Run it in AWS CloudShell, which is already signed in:
#   deploy/free/sanad.sh check | up | down
set -euo pipefail
cd "$(dirname "$0")/../.."
stack=sanad-free
export AWS_REGION=${AWS_REGION:-us-east-1} AWS_PAGER=""
export AWS_DEFAULT_REGION=$AWS_REGION

check() {
  local plan
  plan=$(aws freetier get-account-plan-state --region us-east-1 --output text \
    --query '[accountPlanType,accountPlanStatus,accountPlanRemainingCredits.amount,accountPlanExpirationDate]') || {
    echo "Could not read this account's plan, so nothing was created."; exit 1; }
  read -r type status credits ends <<<"$plan"
  echo "Plan: $type ($status). Credits left: \$$credits. Ends: $ends"
  if [ "$type" != FREE ] || [ "$status" != ACTIVE ]; then
    echo "This account is not on an active Free plan, so it could be charged. Nothing was created."
    exit 1
  fi
}

output() {
  aws cloudformation describe-stacks --stack-name $stack --output text \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue"
}

up() {
  check
  if aws cloudformation describe-stacks --stack-name $stack >/dev/null 2>&1; then
    echo "Already created. Run 'down' first to start again."; exit 1
  fi
  local commit repository list
  commit=$(git rev-parse HEAD)
  repository=$(git remote get-url origin | sed -E 's#^.*github\.com[:/]##; s#\.git$##')
  list=$(aws ec2 describe-managed-prefix-lists --output text --query 'PrefixLists[0].PrefixListId' \
    --filters Name=prefix-list-name,Values=com.amazonaws.global.cloudfront.origin-facing)
  template=$(mktemp); trap 'rm -f "$template"' EXIT
  python3 - > "$template" <<'PY'
import json, pathlib
code = json.dumps(pathlib.Path("lambdas/ingest/handler.py").read_text())
print(pathlib.Path("deploy/free/template.yaml").read_text().replace('"@@INGEST@@"', code))
PY
  echo "Creating the AWS resources (about 5 minutes)..."
  aws cloudformation deploy --stack-name $stack --template-file "$template" --capabilities CAPABILITY_IAM \
    --parameter-overrides "Commit=$commit" "Repository=$repository" "CloudFrontPrefixList=$list" || {
    echo "AWS could not create everything. The reason:"
    aws cloudformation describe-stack-events --stack-name $stack --output text \
      --query "StackEvents[?ResourceStatus=='CREATE_FAILED'].[LogicalResourceId,ResourceStatusReason]" || true
    echo "Run '$0 down' to clean up before trying again."
    exit 1
  }
  local url; url=$(output Url)
  echo "Waiting for the server to build and start the app (usually 5 to 15 minutes)..."
  for _ in $(seq 120); do
    if curl -fsS -m 10 "$url/healthz" >/dev/null 2>&1; then
      echo "Ready: $url"; return
    fi
    sleep 15
  done
  echo "Not ready after 30 minutes: $url"
  echo "Last lines of the server's log:"
  aws ec2 get-console-output --latest --instance-id "$(output Server)" --output text --query Output | tail -40
  exit 1
}

down() {
  local bucket; bucket=$(output Bucket)
  echo "Deleting every Sanad resource, with its uploads and database..."
  # A start that failed has no outputs, which the CLI prints as "None", and no uploads either.
  [ -z "$bucket" ] || [ "$bucket" = None ] || aws s3 rm "s3://$bucket" --recursive --only-show-errors
  aws cloudformation delete-stack --stack-name $stack
  aws cloudformation wait stack-delete-complete --stack-name $stack
  echo "Deleted. Nothing from Sanad is left running."
}

case "${1:-}" in check|up|down) "$1" ;; *) echo "usage: $0 check|up|down"; exit 1 ;; esac
