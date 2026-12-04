#!/usr/bin/env bash
# infra smoke tests: compose validates for every profile, broker auth is on, no secrets committed.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
root="$(cd "$here/../.." && pwd)"
fail=0
ok()   { echo "  ok   $*"; }
bad()  { echo "  FAIL $*"; fail=1; }

echo "compose"
for profile in "" simulator ingest detection api web vision orchestrator agents docs-worker edge-devices video ollama s3 edge demo; do
  args=(--env-file "$root/.env.example" -f "$root/docker-compose.yml")
  [[ -n "$profile" ]] && args+=(--profile "$profile")
  if docker compose "${args[@]}" config -q 2>/dev/null; then ok "config ${profile:-default}"; else bad "config ${profile:-default}"; fi
done
if docker compose -f "$root/docker-compose.yml" --env-file /dev/null config -q 2>/dev/null; then
  bad "compose must refuse to start without credentials"
else
  ok "compose requires credentials from env"
fi

echo "mosquitto"
conf="$here/mosquitto/mosquitto.conf"
grep -qx 'allow_anonymous false' "$conf" && ok "anonymous disabled" || bad "allow_anonymous false missing"
grep -q '^password_file ' "$conf" && ok "password_file set" || bad "password_file missing"
[[ ! -e "$here/mosquitto/passwd" ]] && ok "no committed password file" || bad "mosquitto/passwd must not be committed"
grep -q 'MQTT_PASSWORD' "$here/mosquitto/docker-entrypoint.sh" && ok "password from env" || bad "entrypoint must read MQTT_PASSWORD"

echo "secrets"
if grep -rInE '(password|passwd|secret)\s*[:=]\s*["'"'"']?[A-Za-z0-9!@#$%^&*]{6,}' "$here" \
     --exclude-dir=tests --exclude='*.md' --exclude='.env.example' | grep -vE 'change-me|\$\{|\$[A-Z_]+|:\?' ; then
  bad "possible hard-coded secret above"
else
  ok "no hard-coded secrets in modules/infra"
fi

echo "scripts"
for s in "$here"/backup/*.sh "$here"/postgres/*.sh "$here"/mosquitto/*.sh; do
  bash -n "$s" && ok "syntax $(basename "$s")" || bad "syntax $(basename "$s")"
done

exit $fail
