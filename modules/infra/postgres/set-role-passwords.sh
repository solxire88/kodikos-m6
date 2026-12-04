#!/usr/bin/env bash
# Give the barn_* roles LOGIN and passwords from env (after `make -C modules/db migrate`).
# Usage: BARN_API_DB_PASSWORD=... scripts run via: docker compose exec -T postgres bash < this file
set -euo pipefail
psql=(psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER}" -d "${POSTGRES_DB}")
for role in api ingest detection vision orchestrator agent_ro docs_worker; do
  var="BARN_${role^^}_DB_PASSWORD"
  pw="${!var:-}"
  if [[ -z "$pw" ]]; then echo "skip barn_${role} ($var not set)"; continue; fi
  "${psql[@]}" -c "ALTER ROLE barn_${role} LOGIN PASSWORD '${pw//\'/\'\'}'" >/dev/null
  echo "barn_${role}: login enabled"
done
