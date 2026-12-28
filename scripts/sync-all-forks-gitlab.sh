#!/usr/bin/env bash
#
# sync-all-forks-gitlab.sh
#
# Syncs all GitLab forks owned by GITLAB_OWNER with their upstream source.
# Uses the GitLab REST API (POST /projects/:id/repository/merge_upstream) as
# the primary path. Falls back to direct git operations (clone → fetch upstream
# → force-push) when the API returns 409/422 or any error — mirroring the
# approach used by github_update-my-forks.
#
# Required env:
#   GITLAB_TOKEN    GitLab PAT with api + write_repository scopes
#   GITLAB_OWNER    GitLab username or group that owns the forks
#
# Optional env:
#   GITLAB_URL        https://gitlab.com (default)
#   DRY_RUN           true (default); live writes require ALLOW_LIVE_WRITES=true
#   ALLOW_FORCE_SYNC   true only after separately reviewing destructive divergence
#   FORCE             false — reset diverged branches to upstream HEAD
#   REPO_FILTER       substring filter on project name
#   BRANCH_FILTER     only sync projects whose default branch matches
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gl-api.sh
source "${SCRIPT_DIR}/gl-api.sh"

: "${GITLAB_OWNER:?GITLAB_OWNER is required}"

DRY_RUN="${DRY_RUN:-true}"
FORCE="${FORCE:-false}"

if [[ "$DRY_RUN" != "true" && "${ALLOW_LIVE_WRITES:-false}" != "true" ]]; then
  echo "ERROR: live fork synchronization requires ALLOW_LIVE_WRITES=true" >&2
  exit 2
fi
if [[ "$FORCE" == "true" && "${ALLOW_FORCE_SYNC:-false}" != "true" ]]; then
  echo "ERROR: destructive force synchronization requires ALLOW_FORCE_SYNC=true" >&2
  exit 2
fi
REPO_FILTER="${REPO_FILTER:-}"
BRANCH_FILTER="${BRANCH_FILTER:-}"

[[ "$DRY_RUN" == "true" ]] && echo "Dry run — no changes will be made."
[[ "$FORCE"   == "true" ]] && echo "Force mode — diverged branches will be reset to upstream."

synced=0; failed=0; skipped=0
START_TIME=$(date +%s)
BUDGET_SECONDS=$(( 335 * 60 ))

# ── helpers ───────────────────────────────────────────────────────────────────

# Sync default branch via GitLab merge_upstream API
sync_default_branch_gl() {
  local project_id="$1" branch="$2"

  local result
  result=$(gl_api POST "projects/${project_id}/repository/merge_upstream" \
    -d "{\"branch\":\"${branch}\"}") || {
    local msg
    msg=$(echo "$result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('message','unknown'))" 2>/dev/null || echo "unknown")
    echo "    failed (api): ${msg}"
    return 1
  }

  local merge_type
  merge_type=$(echo "$result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('merge_type',''))" 2>/dev/null || echo "")
  [[ "$merge_type" == "fast_forward" || "$merge_type" == "already_up_to_date" ]] && return 0

  local message
  message=$(echo "$result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('message',''))" 2>/dev/null || echo "")
  [[ -n "$message" && "$message" != "null" ]] && echo "    failed (api): ${message}" && return 1
  return 0
}

# Git-based fallback: clone fork, fetch upstream, force-push
git_fallback_sync_gl() {
  local clone_url="$1" upstream_url="$2" branch="$3"

  # This fallback performs a force-push. Never allow it after an ordinary
  # API failure; it requires an explicit FORCE=true authorization.
  if [[ "$FORCE" != "true" ]]; then
    echo "    fallback blocked: set FORCE=true only after reviewing divergence"
    return 1
  fi
  if [[ "$DRY_RUN" == "true" ]]; then
    echo "    fallback blocked: dry-run mode"
    return 1
  fi

  if ! command -v git &>/dev/null; then
    echo "    fallback: git not available"
    return 1
  fi

  local tmpdir
  tmpdir=$(mktemp -d)
  # shellcheck disable=SC2064
  trap "rm -rf '${tmpdir}'" RETURN

  # Inject token into URLs
  local auth_clone auth_upstream
  auth_clone=$(echo "$clone_url" | sed "s|://|://oauth2:${GITLAB_TOKEN}@|")
  auth_upstream=$(echo "$upstream_url" | sed "s|://|://oauth2:${GITLAB_TOKEN}@|" 2>/dev/null || echo "$upstream_url")

  echo "    fallback: cloning fork..."
  if ! git clone --quiet --depth=1 --branch "${branch}" "$auth_clone" "${tmpdir}/repo" 2>/dev/null; then
    echo "    fallback: clone failed"
    return 1
  fi

  pushd "${tmpdir}/repo" >/dev/null
  git remote add upstream "$auth_upstream"

  echo "    fallback: fetching upstream ${branch}..."
  if ! git fetch --quiet upstream "${branch}" 2>/dev/null; then
    echo "    fallback: fetch failed"
    popd >/dev/null
    return 1
  fi

  echo "    fallback: force-pushing upstream/${branch} → origin/${branch}..."
  if ! git push --quiet --force origin "upstream/${branch}:refs/heads/${branch}" 2>/dev/null; then
    echo "    fallback: push failed"
    popd >/dev/null
    return 1
  fi

  popd >/dev/null
  return 0
}

# ── fetch all forks ───────────────────────────────────────────────────────────

echo "Fetching all forks for ${GITLAB_OWNER}..."

FORK_RAW="$(
  gl_api_paginate "groups/${GITLAB_OWNER}/projects?with_forks_only=true&include_subgroups=true" 2>/dev/null \
  || gl_api_paginate "users/${GITLAB_OWNER}/projects?with_forks_only=true" 2>/dev/null
)"

mapfile -t FORK_LINES < <(
  printf '%s\\n' "$FORK_RAW" | python3 -c "
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        p = json.loads(line)
        upstream = p.get('forked_from_project') or {}
        if not upstream:
            continue
        print(p['id'], p['path_with_namespace'],
              p.get('default_branch') or 'main',
              upstream.get('http_url_to_repo', ''),
              p.get('http_url_to_repo', ''))
    except (ValueError, KeyError, TypeError):
        continue
" 2>/dev/null
)

echo "Found ${#FORK_LINES[@]} forks."
echo ""

total=${#FORK_LINES[@]}
current=0
timed_out=false

for line in "${FORK_LINES[@]}"; do
  [[ -z "$line" ]] && continue

  elapsed=$(( $(date +%s) - START_TIME ))
  if (( elapsed >= BUDGET_SECONDS )); then
    echo "Time budget reached — stopping early."
    timed_out=true
    break
  fi

  (( current++ ))

  project_id=$(echo "$line" | awk '{print $1}')
  project_path=$(echo "$line" | awk '{print $2}')
  default_branch=$(echo "$line" | awk '{print $3}')
  upstream_url=$(echo "$line" | awk '{print $4}')
  clone_url=$(echo "$line" | awk '{print $5}')
  project_name="${project_path##*/}"

  [[ -n "$REPO_FILTER" && "$project_name" != *"$REPO_FILTER"* ]] && (( skipped++ )) && continue
  [[ -n "$BRANCH_FILTER" && "$default_branch" != "$BRANCH_FILTER" ]] && (( skipped++ )) && continue

  echo "[${current}/${total}] Syncing ${project_path}..."

  if [[ -z "$upstream_url" || "$upstream_url" == "null" ]]; then
    echo "  No upstream — skipping."
    (( skipped++ ))
    continue
  fi

  if [[ "$DRY_RUN" == "true" ]]; then
    echo "  DRY  would sync ${project_path}:${default_branch} from ${upstream_url}"
    (( synced++ ))
    continue
  fi

  rc=0
  sync_default_branch_gl "$project_id" "$default_branch" || rc=$?

  if [[ "$rc" -eq 0 ]]; then
    (( synced++ ))
    echo "  done."
  elif [[ "$FORCE" == "true" ]]; then
    echo "  API sync failed — trying force git fallback..."
    if git_fallback_sync_gl "$clone_url" "$upstream_url" "$default_branch"; then
      echo "  git fallback force-push — done."
      (( synced++ ))
    else
      echo "  Force sync failed."
      (( failed++ ))
    fi
  else
    echo "  API sync failed — refusing destructive fallback because FORCE is not true."
    (( failed++ ))
  fi
done

echo ""
echo "========================================"
echo "  Sync complete"
echo "  Repos processed:  ${current}/${total}"
[[ "$timed_out" == "true" ]] && echo "  Status:           partial (time budget)" || echo "  Status:           complete"
echo "  Synced:           ${synced}"
echo "  Failed:           ${failed}"
echo "  Skipped:          ${skipped}"
echo "========================================"
exit 0
