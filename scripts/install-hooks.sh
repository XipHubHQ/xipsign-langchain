#!/bin/sh
# Puts the scan before each push in place: git runs .githooks/pre-push once core.hooksPath names its
# folder, and scripts/gates.sh runs this, so a clone that has run the gate has it. Outside a git work
# tree, as in a folder unpacked from an archive, there is no push to scan, and it sets nothing.
set -eu
cd "$(dirname "$0")/.."

if [ "$(git rev-parse --is-inside-work-tree 2>/dev/null || true)" = "true" ]; then
  git config core.hooksPath .githooks
fi
