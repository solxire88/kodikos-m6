#!/usr/bin/env bash
# Restore a dump made by backup.sh into the running postgres container. DESTRUCTIVE: replaces the DB.
# Usage: ./restore.sh /mnt/usb/barn/db/barn-<stamp>.dump
set -euo pipefail
dump="${1:?usage: restore.sh <dump file>}"
: "${POSTGRES_USER:?}" "${POSTGRES_DB:?}"
sha256sum -c "$dump.sha256"
read -r -p "This replaces database '$POSTGRES_DB'. Type the database name to continue: " ok
[[ "$ok" == "$POSTGRES_DB" ]] || { echo "aborted"; exit 1; }
COMPOSE="docker compose -f $(dirname "$0")/../../../docker-compose.yml"
$COMPOSE exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT timescaledb_pre_restore();"
$COMPOSE exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists < "$dump"
$COMPOSE exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT timescaledb_post_restore();"
echo "restore ok"
