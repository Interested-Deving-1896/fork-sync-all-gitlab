#!/usr/bin/env bash
# Read-only GitLab OTA payload builder. No provider writes are performed here.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "${SCRIPT_DIR}/ota-payload-build-gitlab.py" "$@"
