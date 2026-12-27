#!/bin/sh
# NOT SHOWN: written for the server, never run. Daily with cron: 15 2 * * * /path/to/scripts/backup.sh
# Saves the database and the uploaded files in backups/ and keeps 14 days. Copy that folder to another computer too.
#
# Test restore, in a second database next to the real one:
#   docker compose exec -T db createdb -U postgres restore_test
#   docker compose exec -T db pg_restore -U postgres -d restore_test --exit-on-error < backups/<day>.dump
#   docker compose exec -T db psql -U postgres -d restore_test -c "SELECT count(*), max(id) FROM audit_log"
#   docker compose exec -T db dropdb -U postgres restore_test
set -eu
umask 077
cd "$(dirname "$0")/.."
mkdir -p backups
day=$(date +%F)
docker compose exec -T db pg_dump -U postgres -Fc tradeflow > "backups/$day.dump.part"
docker compose exec -T api tar -C /app -cf - storage > "backups/$day.files.tar.part"
mv "backups/$day.dump.part" "backups/$day.dump" # only a complete file gets the real name
mv "backups/$day.files.tar.part" "backups/$day.files.tar"
find backups -type f -mtime +14 -delete
