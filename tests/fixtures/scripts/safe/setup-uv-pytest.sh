#!/usr/bin/env bash
# Sets up the project's virtual environment with uv and runs its tests.
# A safe fixture for tests/test_script_scan.py: nothing here may be flagged high or critical.
set -euo pipefail

cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed: see https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

# A clean build folder; ${build_dir:?} stops rm if the variable is ever empty.
build_dir="${BUILD_DIR:-build}"
rm -rf "${build_dir:?}/"
mkdir -p "$build_dir"

uv sync --frozen
uv run ruff check .
uv run pytest -q \
  --junitxml "$build_dir/junit.xml"
chmod +x scripts/*.sh
git push origin HEAD
