#!/bin/sh
# Creates .env with fresh random secrets. Never overwrites an existing one.
set -eu
cd "$(dirname "$0")"
[ -e .env ] && { echo ".env already exists; leaving it alone."; exit 0; }
umask 077
cat > .env <<EOF
DB_PASSWORD=$(openssl rand -hex 24)
MASTER_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
EMBEDDINGS=local
DOMAIN=localhost
EOF
echo "Created .env. Keep a copy of MASTER_KEY somewhere safe (a password manager)."
