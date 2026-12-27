#!/usr/bin/env bash
# Installs or updates RecallX on an Ubuntu or Debian server, with HTTPS.
#   ./deploy.sh                     no domain: uses https://<your-ip>.sslip.io
#   ./deploy.sh recall.example.com  your own domain (its A record must point to this server)
# Safe to run again: it keeps .env and all data. To update: git pull && ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
stop() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }

say "1/5 Checking the server"
memory=$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)
disk=$(df -Pm . | awk 'NR==2 {print $4}')
echo "Memory: ${memory} MB, free disk: ${disk} MB"
[ "$memory" -ge 3500 ] || stop "this server has ${memory} MB of memory. RecallX needs 4 GB, better 8 GB."
if [ ! -f .env ] && [ "$disk" -lt 15000 ]; then stop "15 GB of free disk space is needed for the first build."; fi

say "2/5 Docker"
if ! command -v docker >/dev/null; then curl -fsSL https://get.docker.com | sudo sh; fi
docker="docker"
$docker info >/dev/null 2>&1 || docker="sudo docker"
$docker info >/dev/null 2>&1 || stop "Docker is installed but does not run. Try: sudo systemctl start docker"
$docker compose version

say "3/5 Settings"
value() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
put() {  # replace the line, or add it
  if grep -qE "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi
}
secret() { od -An -tx1 -N32 /dev/urandom | tr -d ' \n'; }
if [ ! -f .env ]; then (umask 077; cp .env.example .env); chmod 600 .env; echo "Created .env"; fi
[ -n "$(value SECRET_KEY)" ] || put SECRET_KEY "$(secret)"
[ -n "$(value POSTGRES_PASSWORD)" ] || put POSTGRES_PASSWORD "$(secret)"
site="${1:-}"
if [ -z "$site" ]; then
  site=$(value SITE_ADDRESS)
  if [ -z "$site" ] || [ "$site" = ":80" ]; then
    ip=$(curl -4fsS --max-time 10 https://checkip.amazonaws.com || curl -4fsS --max-time 10 https://api.ipify.org) || stop "could not find the public IP address. Run: ./deploy.sh your.domain"
    ip=$(echo "$ip" | tr -d '[:space:]')
    [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || stop "the public IP address looks wrong: $ip"
    site="${ip//./-}.sslip.io"
  fi
fi
[[ "$site" =~ ^[A-Za-z0-9.-]+$ ]] || stop "give only the domain, without https:// or a path"
put ENVIRONMENT production
put SITE_ADDRESS "$site"
put PUBLIC_URL "https://$site"
put HTTP_PORT 80
put HTTPS_PORT 443
echo "Address: https://$site"

# Another web server on this machine would block the start. Our own container may hold the ports: that is an update.
if [ -z "$($docker compose ps -q --status running web 2>/dev/null)" ]; then
  for port in 80 443; do
    for try in 1 2 3; do
      busy=$(sudo ss -Hltnp "sport = :$port" 2>/dev/null || true)
      [ -n "$busy" ] || break
      [ "$try" = 3 ] || sleep 5
    done
    [ -z "$busy" ] || stop "port $port is already used by another program (often apache2 or nginx). Stop it, for example with: sudo systemctl disable --now apache2 nginx
$busy"
  done
fi

say "4/5 Building and starting (the first time takes 10 to 20 minutes)"
$docker compose build
up() { $docker compose up -d --remove-orphans --wait --wait-timeout 300; }
up || { echo "Trying once more"; sleep 10; up; } || {
  $docker compose ps; $docker compose logs --tail 40; stop "a service did not start. The log is above."; }
$docker image prune -f >/dev/null

say "5/5 Checking the address"
for _ in $(seq 1 24); do
  if curl -fsS --max-time 10 ${DEPLOY_CURL_OPTIONS:-} "https://$site/api/health" 2>/dev/null; then
    say "Ready: https://$site"
    echo "Create your account now. To close sign-up afterwards: set ALLOW_REGISTRATION=false in .env, then run ./deploy.sh again."
    exit 0
  fi
  sleep 5
done
$docker compose logs --tail 15 web
stop "the app runs, but https://$site does not answer yet. Open ports 80 and 443 in the firewall or security group, check the domain's A record, then run ./deploy.sh again."
