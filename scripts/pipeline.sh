#!/usr/bin/env bash
# The quality gate: the same stages run locally and in GitHub Actions.
# Every stage runs; the gate FAILS at the end if any stage failed (Week 8 lab).
#
#   ./scripts/pipeline.sh               all stages
#   ./scripts/pipeline.sh lint test     only some stages
#
# Needs: pip install -r requirements.txt -r requirements-dev.txt
# The "test" stage runs database tests only when DATABASE_URL is set.

set -u
cd "$(dirname "$0")/.." || exit 1

FAILED=()
RESULTS=()

stage() {  # stage NAME COMMAND...
  local name="$1"; shift
  echo
  echo "=== STAGE: $name ==="
  if "$@"; then
    RESULTS+=("PASS  $name")
  else
    RESULTS+=("FAIL  $name")
    FAILED+=("$name")
  fi
}

want() {  # want NAME [STAGES...]: true if no stage list was given, or NAME is in it
  [ "$#" -eq 1 ] && return 0
  local n="$1"; shift
  for s in "$@"; do [ "$s" = "$n" ] && return 0; done
  return 1
}

stage_lint()    { ruff check . && ruff format --check . ; }
stage_test()    { python -m pytest --cov --cov-report=term-missing --cov-fail-under=80 -q ; }
stage_sast()    { bandit -q -r app -ll ; }
stage_secrets() {
  # detect-secrets always exits 0, so read its report and fail if anything was found.
  # .vibehub/ is seeded by the platform (its cache holds content hashes, not secrets).
  local report
  report="$(mktemp)"
  detect-secrets scan --all-files \
    --exclude-files '(^|[/\\])(\.git|\.venv|\.pytest_cache|\.ruff_cache|__pycache__|\.vibehub)[/\\]' > "$report" || return 1
  python - "$report" <<'PY'
import json, sys
found = json.load(open(sys.argv[1]))["results"]
for path, items in found.items():
    for item in items:
        print(f"{path}:{item['line_number']}  {item['type']}")
sys.exit(1 if found else 0)
PY
}
stage_deps()    { pip-audit -r requirements.txt --disable-pip --no-deps ; }
stage_docker()  {
  # Two cheap Dockerfile rules from the course: a pinned base image and a non-root user.
  local ok=0
  if grep -Eq '^FROM +[^ ]+:latest|^FROM +[^: ]+( |$)' Dockerfile; then
    echo "Dockerfile: base image is not pinned to a version tag"; ok=1
  fi
  if ! grep -Eq '^USER +[^ ]+' Dockerfile || grep -Eq '^USER +(root|0)( |$)' Dockerfile; then
    echo "Dockerfile: the container runs as root"; ok=1
  fi
  return $ok
}

ALL=(lint test sast secrets deps docker)
for s in "${ALL[@]}"; do
  if want "$s" "$@"; then stage "$s" "stage_$s"; fi
done

echo
echo "=== SUMMARY ==="
printf '%s\n' "${RESULTS[@]}"
if [ "${#FAILED[@]}" -gt 0 ]; then
  echo
  echo "QUALITY GATE: FAILED (${#FAILED[@]} stage(s): ${FAILED[*]})"
  exit 1
fi
echo
echo "QUALITY GATE: PASSED"
