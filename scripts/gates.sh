#!/bin/sh
# The repository's gate, which its test workflow runs before the specs, on each pull request and each
# push to main: formatted, linted, typechecked and built. Run it with the project's environment on
# the PATH (uv sync --frozen, then .venv/bin).
set -eu
cd "$(dirname "$0")/.."

sh scripts/install-hooks.sh

ruff format --check .
ruff check .
mypy
rm -rf dist
uv build --out-dir dist
echo "Gates: GREEN"
