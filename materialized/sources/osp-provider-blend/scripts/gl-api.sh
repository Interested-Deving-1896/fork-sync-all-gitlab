#!/usr/bin/env bash
#
# gl-api.sh — shared GitLab API helper library
#
# Source this file from other scripts:
#   source "$(dirname "$0")/gl-api.sh"
#
# Required env (set before sourcing):
#   GITLAB_TOKEN    GitLab PAT with api scope
#
# Optional env (defaults shown):
#   GITLAB_URL      https://gitlab.com
#   GITLAB_NAMESPACE  openos-project
#   GITLAB_OWNER    (GitLab username/group that owns the forks)
#
# Provides:
#   gl_api METHOD PATH [curl-args...]  — authenticated GitLab REST call
#   gl_api_paginate PATH [curl-args...]  — auto-paginate, returns all pages
#   gl_rate_wait RESPONSE_HEADERS      — sleep until RateLimit-Reset if needed
#   gl_project_id NAMESPACE/PATH       — resolve project ID from path
#   gl_log / gl_warn / gl_die          — logging helpers

: "${GITLAB_TOKEN:?GITLAB_TOKEN is required}"

GITLAB_URL="${GITLAB_URL:-https://gitlab.com}"
GITLAB_NAMESPACE="${GITLAB_NAMESPACE:-openos-project}"
GITLAB_API="${GITLAB_URL}/api/v4"
GL_PER_PAGE=100
GL_MAX_RETRIES=3

_GL_HEADER_FILE=$(mktemp)
trap 'rm -f "$_GL_HEADER_FILE"' EXIT

gl_log()  { echo "  [gl] $*"; }
gl_warn() { echo "  [gl] WARN: $*" >&2; }
gl_die()  { echo "  [gl] ERROR: $*" >&2; exit 1; }

# ── Core API call with retry + rate-limit handling ────────────────────────────

gl_api() {
  local method="$1" path="$2"
  shift 2

  # Strip leading slash from path
  path="${path#/}"

  local attempt=0
  while true; do
    local response http_code body

    response=$(curl -s -w "\n%{http_code}" \
      -X "$method" \
      -H "PRIVATE-TOKEN: ${GITLAB_TOKEN}" \
      -H "Content-Type: application/json" \
      -D "$_GL_HEADER_FILE" \
      "$@" \
      "${GITLAB_API}/${path}" 2>/dev/null) || true

    http_code=$(echo "$response" | tail -1)
    body=$(echo "$response" | sed '$d')

    # Rate limit (429) or auth issue (403)
    if [[ "$http_code" == "429" || "$http_code" == "403" ]]; then
      (( attempt++ ))
      if (( attempt > GL_MAX_RETRIES )); then
        echo "$body"
        return 1
      fi
      local reset
      reset=$(grep -i "ratelimit-reset:" "$_GL_HEADER_FILE" 2>/dev/null \
        | tr -d '\r' | awk '{print $2}')
      if [[ -n "$reset" && "$reset" =~ ^[0-9]+$ ]]; then
        local now wait_s
        now=$(date +%s)
        wait_s=$(( reset - now + 2 ))
        if (( wait_s > 0 && wait_s < 3700 )); then
          gl_warn "Rate limited — waiting ${wait_s}s..."
          sleep "$wait_s"
          continue
        fi
      fi
      gl_warn "Rate limited — backing off 30s..."
      sleep 30
      continue

    elif [[ "$http_code" -ge 500 ]]; then
      (( attempt++ ))
      if (( attempt > GL_MAX_RETRIES )); then
        echo "$body"
        return 1
      fi
      gl_warn "Server error (${http_code}) — retrying in 10s..."
      sleep 10
      continue

    elif [[ "$http_code" == "404" ]]; then
      echo "$body"
      return 1
    fi

    echo "$body"
    return 0
  done
}

# ── Paginated GET — returns all items across all pages ────────────────────────

gl_api_paginate() {
  local path="$1"
  shift
  local page=1

  while true; do
    local sep
    [[ "$path" == *"?"* ]] && sep="&" || sep="?"
    local result
    result=$(gl_api GET "${path}${sep}per_page=${GL_PER_PAGE}&page=${page}" "$@") || break

    local count
    count=$(echo "$result" | python3 -c "import sys,json; print(len(json.load(sys.stdin)))" 2>/dev/null || echo 0)
    [[ "$count" == "0" ]] && break

    echo "$result" | python3 -c "
import sys, json
for item in json.load(sys.stdin):
    print(json.dumps(item))
" 2>/dev/null

    (( page++ ))
  done
}

# ── Resolve project ID from namespace/path ────────────────────────────────────

gl_project_id() {
  local project_path="$1"
  # URL-encode the path
  local encoded
  encoded=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$project_path" 2>/dev/null \
    || echo "$project_path" | sed 's|/|%2F|g')

  gl_api GET "projects/${encoded}" \
    | python3 -c "import sys,json; print(json.load(sys.stdin).get('id',''))" 2>/dev/null
}

# ── Check if a project exists ─────────────────────────────────────────────────

gl_project_exists() {
  local project_path="$1"
  local id
  id=$(gl_project_id "$project_path")
  [[ -n "$id" && "$id" != "null" ]]
}
