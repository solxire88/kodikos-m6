#!/bin/sh
# Local demo only: no sign-in screen. Logs in to the API as WEB_DEV_USER (default admin) and
# hands the session token to Caddy, which adds it to every /api request. The token is renewed
# every 5 minutes (and so survives an API restart). Ports bind to 127.0.0.1 in compose.
# Never use this on a network other people can reach.
set -u
AUTH=/run/barn/api-auth.caddy
mkdir -p /run/barn
: > "$AUTH"
USER_NAME="${WEB_DEV_USER:-admin}"
USER_PASS="${WEB_DEV_PASSWORD:-}"

login() {
  [ -n "$USER_PASS" ] || { echo "WEB_DEV_PASSWORD not set: API requests will be unsigned" >&2; return 1; }
  body=$(printf '{"username":"%s","password":"%s"}' "$USER_NAME" "$USER_PASS")
  reply=$(wget -q -O - --header 'Content-Type: application/json' --post-data "$body" \
    http://api:8000/api/v1/auth/login 2>/dev/null) || return 1
  token=$(printf '%s' "$reply" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')
  [ -n "$token" ] || return 1
  printf 'header_up Authorization "Bearer %s"\n' "$token" > "$AUTH.new" && mv "$AUTH.new" "$AUTH"
}

renew() {
  while true; do
    if login; then
      caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1
      sleep 300
    else
      sleep 5
    fi
  done
}

login || true
renew &
exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
