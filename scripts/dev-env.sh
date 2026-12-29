#!/usr/bin/env bash
# Writes .env with fresh local secrets. Set ANTHROPIC_API_KEY in it to use a real model.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { echo ".env already exists"; exit 0; }
umask 077
key=$(openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 2>/dev/null)
agent=$(openssl rand -hex 32)
oneline() { awk '{printf "%s\\n", $0}'; }
cat > .env <<EOF
DB_PASSWORD=$(openssl rand -hex 16)
JWT_PRIVATE_KEY="$(oneline <<<"$key")"
JWT_PUBLIC_KEY="$(openssl pkey -pubout <<<"$key" | oneline)"
AGENT_KEY=$agent
AGENT_KEY_SHA256=$(printf %s "$agent" | openssl dgst -sha256 -r | cut -d' ' -f1)

# "scripted" is an offline stand-in that only understands the sample documents.
# For any other document, use "anthropic" and add a key.
MODEL_PROVIDER=scripted
ANTHROPIC_API_KEY=
EOF
echo "Wrote .env"
