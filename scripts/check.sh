#!/usr/bin/env bash
# Run Atelier's checks. CI runs this same script on every pull request.
#
#   scripts/check.sh                 python, then studio and blender if their tools are installed
#   scripts/check.sh python          ruff, pytest, build the add-on zip
#   scripts/check.sh studio          stylua, selene, rojo build (tools from rokit.toml)
#   scripts/check.sh blender         smoke tests inside real Blender (downloads the mannequins once)
#
# Naming a target makes a missing tool an error; with no target, studio and blender are skipped
# with a warning when their tools aren't found.
#
# Environment:
#   PYTHON   Python with pytest and ruff (default: python3, else python)
#   BLENDER  Blender executable (default: blender on PATH)
#   ATELIER_SMOKE_DIR  scratch folder for the Blender smoke tests (default: .devtest/check)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-$(command -v python3 || command -v python || true)}"

step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'error: %s\n' "$*" >&2; exit 1; }
warn() { printf 'warning: %s\n' "$*" >&2; }

check_python() {
    [ -n "$PYTHON" ] || fail "no python found; set PYTHON"
    step "ruff check"
    "$PYTHON" -m ruff check blender tests scripts
    step "ruff format --check"
    "$PYTHON" -m ruff format --check blender tests scripts
    step "pytest"
    "$PYTHON" -m pytest -q
    step "build add-on zip"
    "$PYTHON" scripts/build.py
}

have_studio_tools() { command -v stylua >/dev/null && command -v selene >/dev/null && command -v rojo >/dev/null; }

check_studio() {
    have_studio_tools || fail "stylua, selene and rojo are needed (run \`rokit install\` in the repo root)"
    (
        cd studio
        step "stylua --check"
        stylua --check src
        step "selene"
        [ -f roblox.yml ] || selene generate-roblox-std
        selene src
        step "rojo build"
        mkdir -p "$ROOT/dist"
        rojo build default.project.json -o "$ROOT/dist/Atelier.rbxm"
    )
}

find_blender() { BLENDER="${BLENDER:-$(command -v blender || true)}"; [ -n "$BLENDER" ] && [ -x "$BLENDER" ]; }

check_blender() {
    find_blender || fail "Blender not found; put it on PATH or set BLENDER"
    [ -n "$PYTHON" ] || fail "no python found; set PYTHON"
    local dir="${ATELIER_SMOKE_DIR:-$ROOT/.devtest/check}"
    rm -rf "$dir/addon" "$dir/exports" "$dir"/*.json
    mkdir -p "$dir/addon"
    cp -R blender/atelier "$dir/addon/atelier"
    "$BLENDER" --version | head -1
    for script in blender_smoke blender_validation_smoke; do
        step "Blender: $script"
        "$BLENDER" --background --factory-startup --python-exit-code 1 --python "tests/$script.py" -- "$dir"
    done
    step "check Blender results"
    "$PYTHON" tests/blender_expect.py "$dir"
}

targets=("$@")
if [ ${#targets[@]} -eq 0 ]; then
    check_python
    if have_studio_tools; then check_studio; else warn "skipping studio checks: stylua, selene or rojo not found (rokit install)"; fi
    if find_blender; then check_blender; else warn "skipping Blender smoke tests: set BLENDER or put blender on PATH"; fi
else
    for t in "${targets[@]}"; do
        case "$t" in
            python) check_python ;;
            studio) check_studio ;;
            blender) check_blender ;;
            all) check_python; check_studio; check_blender ;;
            *) fail "unknown target '$t' (python, studio, blender, all)" ;;
        esac
    done
fi

step "all checks passed"
