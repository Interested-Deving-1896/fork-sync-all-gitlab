#!/usr/bin/env bash
#
# ota-deliver-gitlab.sh
#
# Delivers OTA updates to opted-in GitLab projects by opening MRs with the
# assembled payload. GitLab equivalent of ota-deliver.sh.
#
# Required env:
#   GITLAB_TOKEN    GitLab PAT with api + write_repository scopes
#   OTA_VERSION     Semver tag being released (e.g. v1.2.3)
#
# Optional env:
#   GITLAB_URL          https://gitlab.com (default)
#   REGISTRY_FILE       config/ota-registry-gitlab.yml (default)
#   BLOCKLIST_FILE      config/ota-blocklist-gitlab.yml (default)
#   MANIFEST_FILE       config/template-manifest.yml (default)
#   DRY_RUN             false
#   REPO_FILTER         substring filter on project name
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gl-api.sh
source "${SCRIPT_DIR}/gl-api.sh"

: "${OTA_VERSION:?OTA_VERSION is required}"

REGISTRY_FILE="${REGISTRY_FILE:-config/ota-registry-gitlab.yml}"
BLOCKLIST_FILE="${BLOCKLIST_FILE:-config/ota-blocklist-gitlab.yml}"
MANIFEST_FILE="${MANIFEST_FILE:-config/template-manifest.yml}"
DRY_RUN="${DRY_RUN:-true}"
REPO_FILTER="${REPO_FILTER:-}"

# Delivery pushes branches and opens merge requests in consumer projects.
# Keep it preview-only unless a separate, explicit delivery authorization exists.
if [[ "$DRY_RUN" != "true" && "${ALLOW_OTA_DELIVERY:-false}" != "true" ]]; then
  gl_warn "Live OTA delivery is disabled; set ALLOW_OTA_DELIVERY=true only after reviewing the target registry and payload."
  exit 2
fi

delivered=0; skipped=0; failed=0

# ── blocklist check ───────────────────────────────────────────────────────────

is_blocklisted() {
  local project_path="$1"
  local ns="${project_path%%/*}"

  mapfile -t blocked_ns < <(python3 -c "
in_ns = False
with open('${BLOCKLIST_FILE}') as f:
    for line in f:
        s = line.strip()
        if s == 'gitlab_namespaces:':
            in_ns = True
        elif s and not s.startswith('- ') and in_ns:
            in_ns = False
        elif in_ns and s.startswith('- '):
            print(s[2:].strip().lower())
" 2>/dev/null || true)

  for blocked in "${blocked_ns[@]}"; do
    [[ "${ns,,}" == "$blocked" ]] && return 0
  done
  return 1
}

check_mirror_chain_opt_in() {
  local project_path="$1"
  local encoded
  encoded=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$project_path" 2>/dev/null || echo "$project_path" | sed 's|/|%2F|g')

  local config
  config=$(gl_api GET "projects/${encoded}/repository/files/.ota%2Fconfig.yml/raw?ref=main" 2>/dev/null || true)
  echo "$config" | grep -q "mirror_chain_opt_in: true"
}

# ── read registry ─────────────────────────────────────────────────────────────

mapfile -t REGISTRY_PROJECTS < <(python3 -c "
in_opted = False
repo = ''
disabled = False
with open('${REGISTRY_FILE}') as f:
    for line in f:
        s = line.strip()
        if s == 'opted_in:':
            in_opted = True
        elif in_opted and s.startswith('- repo:'):
            if repo and not disabled:
                print(repo)
            repo = s.split(':', 1)[1].strip().strip('\"')
            disabled = False
        elif in_opted and s == 'disabled: true':
            disabled = True
if repo and not disabled:
    print(repo)
" 2>/dev/null || true)

gl_log "Registry: ${#REGISTRY_PROJECTS[@]} opted-in GitLab projects"
gl_log "OTA version: ${OTA_VERSION}"
[[ "$DRY_RUN" == "true" ]] && gl_log "Dry run — no MRs will be opened"
echo ""

# ── deliver to each project ───────────────────────────────────────────────────

for project_path in "${REGISTRY_PROJECTS[@]}"; do
  [[ -z "$project_path" ]] && continue

  project_name="${project_path##*/}"
  [[ -n "$REPO_FILTER" && "$project_name" != *"$REPO_FILTER"* ]] && (( skipped++ )) && continue

  gl_log "Processing ${project_path}..."

  # Guard 1: namespace blocklist
  if is_blocklisted "$project_path"; then
    if check_mirror_chain_opt_in "$project_path"; then
      gl_log "  Mirror-chain namespace with explicit opt-in — proceeding"
    else
      gl_log "  Skipped — namespace is blocklisted (mirror chain)"
      (( skipped++ ))
      continue
    fi
  fi

  # Assemble payload
  PAYLOAD_DIR=$(mktemp -d)
  # shellcheck disable=SC2064
  trap "rm -rf '${PAYLOAD_DIR}'" RETURN

  rc=0
  TARGET_REPO="$project_path" \
  PAYLOAD_DIR="$PAYLOAD_DIR" \
  MANIFEST_FILE="$MANIFEST_FILE" \
  GH_TOKEN="${GH_TOKEN:-}" \
  GITLAB_TOKEN="$GITLAB_TOKEN" \
  DRY_RUN="$DRY_RUN" \
  bash "${SCRIPT_DIR}/ota-payload-build-gitlab.sh" --full || rc=$?

  if [[ "$rc" -ne 0 ]]; then
    gl_warn "Payload build failed for ${project_path}"
    (( failed++ ))
    continue
  fi

  if [[ ! -f "${PAYLOAD_DIR}/.ota-changed-files" ]] || \
     [[ ! -s "${PAYLOAD_DIR}/.ota-changed-files" ]]; then
    gl_log "  No changes — already up to date"
    (( skipped++ ))
    continue
  fi

  changed_count=$(wc -l < "${PAYLOAD_DIR}/.ota-changed-files")
  gl_log "  ${changed_count} files to update"

  if [[ "$DRY_RUN" == "true" ]]; then
    gl_log "  DRY: would open MR against ${project_path} for ${OTA_VERSION}"
    (( delivered++ ))
    continue
  fi

  # Get project ID and default branch
  encoded=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$project_path" 2>/dev/null || echo "$project_path" | sed 's|/|%2F|g')
  project_info=$(gl_api GET "projects/${encoded}" 2>/dev/null || echo "{}")
  project_id=$(echo "$project_info" | python3 -c "import sys,json; print(json.load(sys.stdin).get('id',''))" 2>/dev/null || echo "")
  default_branch=$(echo "$project_info" | python3 -c "import sys,json; print(json.load(sys.stdin).get('default_branch','main'))" 2>/dev/null || echo "main")

  if [[ -z "$project_id" ]]; then
    gl_warn "Cannot resolve project ID for ${project_path}"
    (( failed++ ))
    continue
  fi

  # Clone, apply payload, push branch
  CLONE_DIR=$(mktemp -d)
  # shellcheck disable=SC2064
  trap "rm -rf '${CLONE_DIR}'" RETURN

  clone_url="${GITLAB_URL}/${project_path}.git"
  auth_url=$(echo "$clone_url" | sed "s|://|://oauth2:${GITLAB_TOKEN}@|")

  if ! git clone --quiet --depth=1 "$auth_url" "${CLONE_DIR}/repo" 2>/dev/null; then
    gl_warn "Failed to clone ${project_path}"
    (( failed++ ))
    continue
  fi

  pushd "${CLONE_DIR}/repo" >/dev/null

  ota_branch="ota/${OTA_VERSION}"
  git checkout -b "$ota_branch" 2>/dev/null

  while IFS= read -r changed_file; do
    [[ "$changed_file" == ".ota-changed-files" ]] && continue
    mkdir -p "$(dirname "$changed_file")"
    cp "${PAYLOAD_DIR}/${changed_file}" "$changed_file"
    git add "$changed_file"
  done < "${PAYLOAD_DIR}/.ota-changed-files"

  if git diff --cached --quiet; then
    gl_log "  No staged changes — skipping"
    popd >/dev/null
    (( skipped++ ))
    continue
  fi

  git -c user.name="ota-bot" -c user.email="ota@fork-sync-all-gitlab" \
    commit -m "chore: OTA update ${OTA_VERSION}

Automated update from fork-sync-all-gitlab ${OTA_VERSION}.

Co-authored-by: Ona <no-reply@ona.com>" 2>/dev/null

  if ! git push --quiet "$auth_url" "$ota_branch" 2>/dev/null; then
    gl_warn "Failed to push ${ota_branch} to ${project_path}"
    popd >/dev/null
    (( failed++ ))
    continue
  fi

  popd >/dev/null

  # Open MR
  mr_result=$(gl_api POST "projects/${project_id}/merge_requests" \
    -d "$(python3 -c "
import json
print(json.dumps({
  'source_branch': '${ota_branch}',
  'target_branch': '${default_branch}',
  'title': 'chore: OTA update ${OTA_VERSION}',
  'description': 'Automated OTA update from fork-sync-all-gitlab ${OTA_VERSION}.\n\nFiles changed: ${changed_count}\n\nTo opt out: set \`enabled: false\` in \`.ota/config.yml\`.',
  'remove_source_branch': True
}))
")" 2>/dev/null || echo "{}")

  mr_url=$(echo "$mr_result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('web_url',''))" 2>/dev/null || echo "")

  if [[ -n "$mr_url" && "$mr_url" != "null" ]]; then
    gl_log "  MR opened: ${mr_url}"
    (( delivered++ ))
  else
    gl_warn "MR creation failed: $(echo "$mr_result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('message','unknown'))" 2>/dev/null || echo "unknown")"
    (( failed++ ))
  fi
done

echo ""
echo "========================================"
echo "  OTA delivery complete — ${OTA_VERSION}"
echo "  Delivered: ${delivered}"
echo "  Skipped:   ${skipped}"
echo "  Failed:    ${failed}"
echo "========================================"
[[ "$failed" -gt 0 ]] && exit 1
exit 0
