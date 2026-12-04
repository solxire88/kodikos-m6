#!/usr/bin/env bash
# Delete oldest clips when disk usage passes a watermark (brief 4.3). Clips marked retained
# (linked to confirmed alerts) must be skipped: the vision module owns that list (TODO).
set -euo pipefail
: "${CLIP_STORE:?}"
WATERMARK="${CLIP_WATERMARK_PCT:-80}"
usage() { df --output=pcent "$CLIP_STORE" | tail -1 | tr -dc '0-9'; }
while (( $(usage) > WATERMARK )); do
  oldest="$(find "$CLIP_STORE" -type f -name '*.mp4' ! -path '*/retained/*' -printf '%T@ %p\n' | sort -n | head -1 | cut -d' ' -f2-)"
  [[ -n "$oldest" ]] || break
  rm -f -- "$oldest"
done
