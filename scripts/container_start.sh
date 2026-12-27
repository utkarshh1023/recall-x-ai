#!/bin/sh
# Entry point of the all-in-one image. Everything that must survive a redeploy is in /data: mount a disk there.
set -eu
run=""
if [ "$(id -u)" = 0 ]; then
  chown recallx /data
  # Files from an earlier version or another user; quick when there is nothing to change.
  find /data ! -user recallx ! -name lost+found -exec chown -h recallx {} + 2>/dev/null || true
  export HOME=/home/recallx
  run="setpriv --reuid=recallx --regid=recallx --init-groups --no-new-privs"
fi
if [ -z "${SECRET_KEY:-}" ]; then
  # Created once and kept with the data, so sessions survive a restart.
  [ -s /data/secret_key ] || $run sh -c 'umask 077; python -c "import secrets; print(secrets.token_urlsafe(48))" > /data/secret_key'
  SECRET_KEY="$(cat /data/secret_key)"
  export SECRET_KEY
fi
# Render and Railway tell the container its public address. It is used in password reset links.
if [ -z "${PUBLIC_URL:-}" ]; then
  if [ -n "${RENDER_EXTERNAL_URL:-}" ]; then export PUBLIC_URL="$RENDER_EXTERNAL_URL"
  elif [ -n "${RAILWAY_PUBLIC_DOMAIN:-}" ]; then export PUBLIC_URL="https://$RAILWAY_PUBLIC_DOMAIN"
  fi
fi
$run python -m app.cli migrate
# One process on purpose: SQLite, the embedded vector store and the worker share it.
exec $run uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips "*"
