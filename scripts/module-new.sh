#!/usr/bin/env bash
# Create modules/<name> from templates/module.
# Usage: scripts/module-new.sh <name> [python_package]
#   name            folder name, lowercase with dashes (e.g. docs-worker)
#   python_package  import name (default: barn_<name with underscores>)
set -euo pipefail

name="${1:-}"
if [[ ! "$name" =~ ^[a-z][a-z0-9-]{1,30}$ ]]; then
  echo "usage: $0 <name> [python_package]   (name: lowercase, digits, dashes)" >&2
  exit 2
fi
pkg="${2:-barn_${name//-/_}}"
root="$(cd "$(dirname "$0")/.." && pwd)"
dest="$root/modules/$name"

if [[ -e "$dest" ]]; then
  echo "modules/$name already exists" >&2
  exit 1
fi

cp -r "$root/templates/module" "$dest"
mv "$dest/src/__PKG__" "$dest/src/$pkg"
# Replace placeholders in every text file.
grep -rlZ -e '__NAME__' -e '__PKG__' "$dest" | xargs -0 sed -i -e "s/__NAME__/$name/g" -e "s/__PKG__/$pkg/g"

echo "created modules/$name (package $pkg)"
echo "next: fill README.md, SPEC.md, AGENTS.md, CONTRACTS.md; add a row to docs/plan/BOARD.md;"
echo "      add the module to .github/workflows/ci.yml and .github/CODEOWNERS"
