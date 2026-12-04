#!/usr/bin/env bash
# Nightly logical backup to a mounted disk (brief 2: backup must work offline).
# Usage: BACKUP_DIR=/mnt/usb/barn ./backup.sh [--full]
# --full also archives the document store (weekly). Keeps 14 nightly dumps.
set -euo pipefail
: "${BACKUP_DIR:?BACKUP_DIR must be set (e.g. /mnt/usb/barn)}"
: "${POSTGRES_USER:?}" "${POSTGRES_DB:?}"
COMPOSE="docker compose -f $(dirname "$0")/../../../docker-compose.yml"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/documents"
$COMPOSE exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$BACKUP_DIR/db/barn-$stamp.dump"
sha256sum "$BACKUP_DIR/db/barn-$stamp.dump" > "$BACKUP_DIR/db/barn-$stamp.dump.sha256"
if [[ "${1:-}" == "--full" && -n "${DOCUMENT_STORE:-}" ]]; then
  tar -C "$DOCUMENT_STORE" -czf "$BACKUP_DIR/documents/documents-$stamp.tar.gz" .
fi
ls -1t "$BACKUP_DIR"/db/barn-*.dump | tail -n +15 | xargs -r rm -f
echo "backup ok: $BACKUP_DIR/db/barn-$stamp.dump"
