#!/usr/bin/env bash
# Restore a backup into a running installation: scripts/restore.sh backups/2026-01-31_020000
# Replaces the current data.
set -euo pipefail
cd "$(dirname "$0")/.."
source_dir="$(realpath "${1:?Give the backup folder}")"
(cd "$source_dir" && sha256sum --check SHA256SUMS)
read -r -p "This replaces all current data. Type 'restore' to continue: " answer
[ "$answer" = restore ] || exit 1
docker compose stop worker api
docker compose exec -T postgres pg_restore -U recallx --clean --if-exists -d recallx < "$source_dir/postgres.dump"
docker compose run --rm -T --no-deps api tar -C /data -xf - < "$source_dir/uploads.tar"
docker compose up -d
docker compose exec -T api python -m app.cli reindex
