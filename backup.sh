#!/bin/sh
# Database backup into ./backups (last 14 kept). Restore steps are in README.md.
set -eu
cd "$(dirname "$0")"
umask 077
mkdir -p backups
f="backups/resume-$(date +%F-%H%M).sql.gz"
docker compose exec -T db pg_dump -U resume --clean --if-exists resume > "${f%.gz}"
gzip "${f%.gz}"
ls -1t backups/*.gz | tail -n +15 | xargs -r rm --
echo "Saved $f"
