#!/usr/bin/env bash
# Build the CI sample connectors on a slim agent base image and check the outcome:
#   sample_ok       builds, and runs through the agent's own BI client (setup_connection,
#                   fetch_metadata, close_connection) with its requirement from the agent's virtualenv
#   missing_module  fails: imports a driver the slim base doesn't ship (import check)
#   pin_conflict    fails: pins a package the agent ships to another version (constrained install)
#
# Usage: ci/slim_base/run.sh <base-image>
# The base must include the snowflake integration and not databricks, e.g. a slim Generic
# agent image built with hermes-agent's scripts/build_slim_generic.sh --integrations snowflake,postgres.
set -euo pipefail

BASE_IMAGE="${1:?usage: $0 <base-image>}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CASES_DIR="$REPO_ROOT/ci/slim_base"
LOG_DIR="$(mktemp -d)"
copied=()
echo "Build logs: $LOG_DIR"

cleanup() {
  for dir in ${copied[@]+"${copied[@]}"}; do rm -rf "$dir"; done
}
trap cleanup EXIT

# Copies a case into bi_connectors/ (where the generator looks), builds it on
# BASE_IMAGE, and leaves the build log in $LOG_DIR/<case>.log. Returns the build's exit code.
build_case() {
  local name="$1" dest="$REPO_ROOT/bi_connectors/ci_$1"
  rm -rf "$dest"
  cp -R "$CASES_DIR/$name" "$dest"
  copied+=("$dest")
  python3 "$REPO_ROOT/scripts/generate_agent_image.py" "ci_$name" \
    --base-image "$BASE_IMAGE" --tag "ci-slim-$name:latest" >"$LOG_DIR/$name.log" 2>&1
}

fail() {
  echo "FAIL: $1" >&2
  [ -n "${2:-}" ] && tail -40 "$LOG_DIR/$2.log" >&2
  exit 1
}

echo "== sample_ok: must build"
build_case sample_ok || fail "sample_ok did not build" sample_ok
echo "ok"

echo "== sample_ok: must run through the agent's own BI client"
# The agent's CustomBiProxyClient, with the agent's interpreter: loads connector.py, constructs
# it, calls setup_connection(), then fetch_metadata(). close_connection() is called directly
# because the client's close() logs and swallows a failure there.
read -r -d '' lifecycle_check <<'PY' || true
from apollo.integrations.custom_bi.custom_bi_proxy_client import CustomBiProxyClient

client = CustomBiProxyClient(
    credentials={"connect_args": {"api_key": "fake-token"}},
    connector_dir="/opt/custom-bi-connectors/ci_sample_ok",
)
assets = client.fetch_bi_metadata(limit=1)["all_results"]
assert assets, "fetch_bi_metadata returned no assets"
client.wrapped_client.close_connection()
print("lifecycle ok:", assets)
PY
docker run --rm --platform linux/amd64 --entrypoint sh ci-slim-sample_ok:latest \
  -c '"$APP_HOME/$VENV_DIR/bin/python" -c "$1"' sh "$lifecycle_check" \
  || fail "sample_ok does not run through the agent's CustomBiProxyClient"
echo "ok"

echo "== missing_module: must fail on the import check"
if build_case missing_module; then fail "missing_module built, expected a failure" missing_module; fi
grep -q "No module named 'databricks'" "$LOG_DIR/missing_module.log" \
  || fail "missing_module failed, but not on the missing databricks module" missing_module
echo "ok"

echo "== pin_conflict: must fail on the constrained install"
if build_case pin_conflict; then fail "pin_conflict built, expected a failure" pin_conflict; fi
grep -q "The user requested (constraint) sortedcontainers==" "$LOG_DIR/pin_conflict.log" \
  || fail "pin_conflict failed, but not on the sortedcontainers constraint" pin_conflict
echo "ok"

echo "All slim-base connector checks passed."
