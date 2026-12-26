#!/usr/bin/env bash
# Nightly backup of a Docker Compose installation: scripts/backup.sh [folder]. Keeps 14 days.
# Vectors are not included: `python -m app.cli reindex` rebuilds them from PostgreSQL and the files.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
target="${1:-backups}/$(date +%Y-%m-%d_%H%M%S)"
mkdir -p "$target"
docker compose exec -T postgres pg_dump -U recallx --format=custom recallx > "$target/postgres.dump"
docker compose exec -T api tar -C /data -cf - uploads > "$target/uploads.tar"
(cd "$target" && sha256sum postgres.dump uploads.tar > SHA256SUMS)
find "${1:-backups}" -mindepth 1 -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +
echo "Backup written to $target"
