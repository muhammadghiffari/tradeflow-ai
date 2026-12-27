#!/bin/bash
# Runs inside the image of Dockerfile.vercel. "prepare" is a step of its build; without it, everything starts.
set -euo pipefail

# PostgreSQL refuses to run as root, and a host may ignore the USER of the image
if [ "$(id -u)" = 0 ]; then
  exec setpriv --reuid app --regid app --clear-groups env HOME=/tmp bash "$0" "$@"
fi

IMAGE_DB=/srv/tradeflow/db
start_db() { # no password: it listens inside the container only
  pg_ctl -D "$1" -w -l /tmp/postgres.log -o "-c listen_addresses=127.0.0.1 -c unix_socket_directories=/tmp \
    -c shared_buffers=32MB -c max_connections=40 -c dynamic_shared_memory_type=mmap" start >/dev/null
}

if [ "${1:-}" = prepare ]; then
  initdb -D "$IMAGE_DB" -U postgres --auth=trust --encoding=UTF8 --locale=C.UTF-8 >/dev/null
  start_db "$IMAGE_DB"
  OWNER_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5432/postgres python -m src.migrate
  pg_ctl -D "$IMAGE_DB" -w stop >/dev/null
  exit
fi

# Only these addresses may change data. Vercel says what the addresses of this deployment are.
for host in "${VERCEL_PROJECT_PRODUCTION_URL:-}" "${VERCEL_BRANCH_URL:-}" "${VERCEL_URL:-}"; do
  [ -n "$host" ] && WEB_ORIGINS="${WEB_ORIGINS:-} https://$host"
done
export WEB_ORIGINS="${WEB_ORIGINS:-http://localhost:3000 http://127.0.0.1:3000}"
echo "addresses: $WEB_ORIGINS"

mkdir -p /tmp/tradeflow # the only place that a host surely lets us write to
rm -rf /tmp/tradeflow/db
cp -a "$IMAGE_DB" /tmp/tradeflow/db
start_db /tmp/tradeflow/db || { cat /tmp/postgres.log; exit 1; }
trap 'kill $(jobs -p) 2>/dev/null || true; pg_ctl -D /tmp/tradeflow/db -m immediate stop >/dev/null 2>&1 || true' EXIT
trap exit TERM INT

(cd /app/apps/simulator && exec uvicorn main:app --host 127.0.0.1 --port 8006) &
uvicorn src.main:app --host 127.0.0.1 --port 8888 &
python -m src.worker &
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8888/health', timeout=2)" 2>/dev/null; do
  sleep 0.2
done
(cd /app/apps/web && exec node node_modules/next/dist/bin/next start -H 0.0.0.0 -p "$PORT") &
echo "ready after $SECONDS s"
wait -n || true # when one program stops, the container stops, and the host starts a new one
echo "a program stopped" >&2
exit 1
