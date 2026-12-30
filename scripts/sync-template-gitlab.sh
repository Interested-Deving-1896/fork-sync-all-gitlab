#!/usr/bin/env bash
#
# sync-template-gitlab.sh
#
# Propagates shared template files from fork-sync-all-gitlab to registered
# GitLab consumer projects. Equivalent of sync-template.sh on the GitHub side.
#
# Uses the GitLab Contents API to read/write files directly — no clone needed.
#
# Required env:
#   GITLAB_TOKEN        GitLab PAT with api + write_repository scopes
#
# Optional env:
#   GITLAB_URL          https://gitlab.com (default)
#   CONSUMERS_FILE      config/template-consumers-gitlab.yml (default)
#   MANIFEST_FILE       config/template-manifest.yml (default)
#   DRY_RUN             true (default); live writes require ALLOW_LIVE_WRITES=true
#   REPO_FILTER         substring filter on project name
#   FORCE               false — overwrite files that already exist
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gl-api.sh
source "${SCRIPT_DIR}/gl-api.sh"

CONSUMERS_FILE="${CONSUMERS_FILE:-config/template-consumers-gitlab.yml}"
MANIFEST_FILE="${MANIFEST_FILE:-config/template-manifest.yml}"
DRY_RUN="${DRY_RUN:-true}"
REPO_FILTER="${REPO_FILTER:-}"
FORCE="${FORCE:-false}"

if [[ "$FORCE" == "true" && "${ALLOW_TEMPLATE_FORCE:-false}" != "true" ]]; then
  gl_die "Overwriting existing consumer files requires ALLOW_TEMPLATE_FORCE=true"
fi
if [[ "$DRY_RUN" != "true" && "${ALLOW_LIVE_WRITES:-false}" != "true" ]]; then
  gl_die "Live template propagation requires ALLOW_LIVE_WRITES=true"
fi

# Paths never written to any consumer regardless of profile
EXCLUDED_PATHS=(
  "README.md"
  "registered-imports.json"
  "dep-graph/"
  ".git/"
  ".ona/"
  "__pycache__/"
  "*.pyc"
  "node_modules/"
  ".pytest_cache/"
  "DOCS/"
  ".gitlab-ci.yml"
  ".devcontainer/"
  "config/workflow-cost-profiles.yml"
  "config/workflow-sync.yml"
  "tests/"
  "scripts/validate-*.py"
  "scripts/validate-workflows.sh"
  "config/template-consumers-gitlab.yml"
  "config/ota-registry-gitlab.yml"
  "config/ota-blocklist-gitlab.yml"
  "scripts/sync-variant-*.sh"
  "scripts/variant-merge.py"
)

synced=0; failed=0; skipped=0

# ── helpers ───────────────────────────────────────────────────────────────────

is_excluded() {
  local path="$1"
  for pattern in "${EXCLUDED_PATHS[@]}"; do
    case "$path" in
      $pattern) return 0 ;;
    esac
  done
  return 1
}

# Read a file from the local working tree as base64
file_to_b64() {
  local path="$1"
  base64 -w0 < "$path" 2>/dev/null || base64 < "$path" 2>/dev/null
}

# Get a file's current SHA from a GitLab project (needed for updates)
gl_file_sha() {
  local project_path="$1" file_path="$2" branch="${3:-main}"
  local encoded_file
  encoded_file=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$file_path" 2>/dev/null || echo "$file_path")
  local encoded_project
  encoded_project=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$project_path" 2>/dev/null || echo "$project_path" | sed 's|/|%2F|g')

  gl_api GET "projects/${encoded_project}/repository/files/${encoded_file}?ref=${branch}" \
    | python3 -c "import sys,json; print(json.load(sys.stdin).get('blob_id',''))" 2>/dev/null || echo ""
}

# Write a file to a GitLab project via the Contents API
gl_write_file() {
  local project_path="$1" file_path="$2" content_b64="$3" message="$4" branch="${5:-main}"
  local encoded_file
  encoded_file=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$file_path" 2>/dev/null || echo "$file_path")
  local encoded_project
  encoded_project=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$project_path" 2>/dev/null || echo "$project_path" | sed 's|/|%2F|g')

  # Check if file exists
  local exists=false
  local existing_sha
  existing_sha=$(gl_api GET "projects/${encoded_project}/repository/files/${encoded_file}?ref=${branch}" \
    | python3 -c "import sys,json; d=json.load(sys.stdin); print('exists')" 2>/dev/null || echo "")
  [[ "$existing_sha" == "exists" ]] && exists=true

  local method="POST"
  $exists && method="PUT"

  if [[ "$DRY_RUN" == "true" ]]; then
    gl_log "DRY: would ${method} ${file_path} in ${project_path}"
    return 0
  fi

  gl_api "$method" "projects/${encoded_project}/repository/files/${encoded_file}" \
    -d "$(python3 -c "
import json, sys
print(json.dumps({
  'branch': '${branch}',
  'content': sys.argv[1],
  'encoding': 'base64',
  'commit_message': sys.argv[2]
}))
" "$content_b64" "$message")" >/dev/null
}

# ── read consumers ────────────────────────────────────────────────────────────

mapfile -t CONSUMERS < <(python3 -c "
import sys
with open('${CONSUMERS_FILE}') as f:
    content = f.read()

current = {}
for line in content.splitlines():
    s = line.strip()
    if s.startswith('- name:'):
        if current: print(current.get('name','') + ' ' + current.get('profile','standalone'))
        current = {'name': s.split(':',1)[1].strip(), 'profile': 'standalone'}
    elif s.startswith('profile:') and current:
        current['profile'] = s.split(':',1)[1].strip()
    elif s.startswith('disabled: true') and current:
        current['disabled'] = True
if current and not current.get('disabled'):
    print(current.get('name','') + ' ' + current.get('profile','standalone'))
" 2>/dev/null)

echo "Template sync: ${#CONSUMERS[@]} GitLab consumers"
[[ "$DRY_RUN" == "true" ]] && echo "Dry run — no changes will be made."
echo ""

# ── collect template files ────────────────────────────────────────────────────

mapfile -t TEMPLATE_FILES < <(
  find . -type f \
    ! -path './.git/*' \
    ! -path './node_modules/*' \
    ! -path './__pycache__/*' \
    | sed 's|^\./||' \
    | sort
)

# ── sync to each consumer ─────────────────────────────────────────────────────

for consumer_line in "${CONSUMERS[@]}"; do
  [[ -z "$consumer_line" ]] && continue

  consumer_path=$(echo "$consumer_line" | awk '{print $1}')
  profile=$(echo "$consumer_line" | awk '{print $2}')
  consumer_name="${consumer_path##*/}"

  [[ -n "$REPO_FILTER" && "$consumer_name" != *"$REPO_FILTER"* ]] && (( skipped++ )) && continue

  echo "Syncing → ${consumer_path} (${profile})..."

  # Get default branch
  local_encoded=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$consumer_path" 2>/dev/null || echo "$consumer_path" | sed 's|/|%2F|g')
  default_branch=$(gl_api GET "projects/${local_encoded}" \
    | python3 -c "import sys,json; print(json.load(sys.stdin).get('default_branch','main'))" 2>/dev/null || echo "main")

  file_count=0
  for file_path in "${TEMPLATE_FILES[@]}"; do
    is_excluded "$file_path" && continue
    [[ ! -f "$file_path" ]] && continue

    content_b64=$(file_to_b64 "$file_path") || continue
    [[ -z "$content_b64" ]] && continue

    rc=0
    gl_write_file "$consumer_path" "$file_path" "$content_b64" \
      "chore: sync template file ${file_path} [skip ci]" \
      "$default_branch" || rc=$?

    if [[ "$rc" -eq 0 ]]; then
      (( file_count++ ))
    else
      gl_warn "  Failed to write ${file_path}"
    fi
  done

  echo "  ${file_count} files synced to ${consumer_path}"
  (( synced++ ))
done

echo ""
echo "========================================"
echo "  Template sync complete"
echo "  Consumers synced:  ${synced}"
echo "  Consumers failed:  ${failed}"
echo "  Consumers skipped: ${skipped}"
echo "========================================"
[[ "$failed" -gt 0 ]] && exit 1
exit 0
