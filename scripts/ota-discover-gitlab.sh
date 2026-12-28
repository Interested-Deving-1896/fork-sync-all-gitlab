#!/usr/bin/env bash
#
# ota-discover-gitlab.sh
#
# Scans GitLab for forks of fork-sync-all-gitlab that contain
# .ota/config.yml with enabled: true. Adds newly discovered projects to
# config/ota-registry-gitlab.yml and opens an MR with the changes.
#
# GitLab equivalent of ota-discover.sh.
#
# Required env:
#   GITLAB_TOKEN    GitLab PAT with api scope
#
# Optional env:
#   GITLAB_URL          https://gitlab.com (default)
#   GITLAB_NAMESPACE    openos-project (default)
#   REGISTRY_FILE       config/ota-registry-gitlab.yml (default)
#   BLOCKLIST_FILE      config/ota-blocklist-gitlab.yml (default)
#   SOURCE_PROJECT      Namespace/path of fork-sync-all-gitlab (default: auto-detect)
#   DRY_RUN             true (default); registry writes require ALLOW_LIVE_WRITES=true
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gl-api.sh
source "${SCRIPT_DIR}/gl-api.sh"

REGISTRY_FILE="${REGISTRY_FILE:-config/ota-registry-gitlab.yml}"
BLOCKLIST_FILE="${BLOCKLIST_FILE:-config/ota-blocklist-gitlab.yml}"
SOURCE_PROJECT="${SOURCE_PROJECT:-}"
DRY_RUN="${DRY_RUN:-true}"

if [[ "$DRY_RUN" != "true" && "${ALLOW_LIVE_WRITES:-false}" != "true" ]]; then
  gl_die "Live OTA registry discovery writes require ALLOW_LIVE_WRITES=true"
fi

found=0; added=0; skipped=0

# ── resolve source project ────────────────────────────────────────────────────

if [[ -z "$SOURCE_PROJECT" ]]; then
  # Try to detect from git remote
  SOURCE_PROJECT=$(git remote get-url origin 2>/dev/null \
    | sed 's|.*gitlab\.com/||;s|\.git$||' || echo "")
fi

if [[ -z "$SOURCE_PROJECT" ]]; then
  gl_die "Cannot determine SOURCE_PROJECT — set it explicitly"
fi

gl_log "Scanning forks of ${SOURCE_PROJECT} for .ota/config.yml..."

# ── read existing registry ────────────────────────────────────────────────────

mapfile -t EXISTING_PROJECTS < <(python3 -c "
in_opted = False
with open('${REGISTRY_FILE}') as f:
    for line in f:
        s = line.strip()
        if s == 'opted_in:':
            in_opted = True
        elif in_opted and s.startswith('- repo:'):
            print(s.split(':', 1)[1].strip().strip('\"'))
" 2>/dev/null || true)

# ── read blocklist namespaces ───────────────────────────────────────────────────

mapfile -t BLOCKED_NS < <(python3 -c "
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

# ── get source project ID ─────────────────────────────────────────────────────

source_id=$(gl_project_id "$SOURCE_PROJECT") || gl_die "Cannot resolve project ID for ${SOURCE_PROJECT}"

# ── scan forks ────────────────────────────────────────────────────────────────

NEW_PROJECTS=()

while IFS= read -r fork_line; do
  [[ -z "$fork_line" ]] && continue
  (( found++ ))

  fork_path=$(echo "$fork_line" | python3 -c "import sys,json; print(json.loads(sys.stdin.read()).get('path_with_namespace',''))" 2>/dev/null || echo "")
  [[ -z "$fork_path" ]] && continue

  fork_ns="${fork_path%%/*}"

  # Skip blocklisted namespaces
  blocked=false
  for ns in "${BLOCKED_NS[@]}"; do
    [[ "${fork_ns,,}" == "$ns" ]] && blocked=true && break
  done
  $blocked && (( skipped++ )) && continue

  # Skip already registered
  already=false
  for existing in "${EXISTING_PROJECTS[@]}"; do
    [[ "$existing" == "$fork_path" ]] && already=true && break
  done
  $already && (( skipped++ )) && continue

  # Check for .ota/config.yml with enabled: true
  encoded=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$fork_path" 2>/dev/null || echo "$fork_path" | sed 's|/|%2F|g')
  config=$(gl_api GET "projects/${encoded}/repository/files/.ota%2Fconfig.yml/raw?ref=main" 2>/dev/null || true)

  if [[ -z "$config" ]]; then
    (( skipped++ ))
    continue
  fi

  if ! echo "$config" | grep -q "^enabled: true"; then
    gl_log "  ${fork_path}: .ota/config.yml found but enabled: false — skipping"
    (( skipped++ ))
    continue
  fi

  gl_log "  ${fork_path}: opted in — adding to registry"
  NEW_PROJECTS+=("$fork_path")

done < <(gl_api_paginate "projects/${source_id}/forks" 2>/dev/null)

gl_log "Scan complete: ${found} forks, ${#NEW_PROJECTS[@]} new opt-ins, ${skipped} skipped"

if [[ "${#NEW_PROJECTS[@]}" -eq 0 ]]; then
  gl_log "No new opt-ins — registry is up to date"
  exit 0
fi

if [[ "$DRY_RUN" == "true" ]]; then
  gl_log "DRY: would add ${#NEW_PROJECTS[@]} projects:"
  for p in "${NEW_PROJECTS[@]}"; do gl_log "  - ${p}"; done
  exit 0
fi

# ── update registry ───────────────────────────────────────────────────────────

TODAY=$(date -u +%Y-%m-%d)
NEW_ENTRIES=""
for project in "${NEW_PROJECTS[@]}"; do
  NEW_ENTRIES+="  - repo: \"${project}\"
    host: gitlab
    registered_at: \"${TODAY}\"
    pinned_sha: \"\"
    discovery: true
    mirror_chain_opt_in: false
    disabled: false
"
  (( added++ ))
done

python3 - "$REGISTRY_FILE" "$NEW_ENTRIES" <<'PYEOF'
import sys

registry_file = sys.argv[1]
new_entries = sys.argv[2]

with open(registry_file) as f:
    content = f.read()

if 'opted_in: []' in content:
    content = content.replace('opted_in: []', 'opted_in:\n' + new_entries.rstrip())
elif 'opted_in:' in content:
    lines = content.splitlines()
    insert_at = len(lines)
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip().startswith('- repo:') or lines[i].strip() == 'opted_in:':
            insert_at = i + 1
            while insert_at < len(lines) and (lines[insert_at].startswith('  ') or not lines[insert_at].strip()):
                insert_at += 1
            break
    lines.insert(insert_at, new_entries.rstrip())
    content = '\n'.join(lines) + '\n'

with open(registry_file, 'w') as f:
    f.write(content)
PYEOF

gl_log "Registry updated with ${added} new entries"

# ── open MR ───────────────────────────────────────────────────────────────────

BRANCH="ota/discover-$(date -u +%Y%m%d)"
git checkout -b "$BRANCH" 2>/dev/null || git checkout "$BRANCH" 2>/dev/null
git add "$REGISTRY_FILE"

if git diff --cached --quiet; then
  gl_log "No staged changes"
  exit 0
fi

git -c user.name="ota-bot" -c user.email="ota@fork-sync-all-gitlab" \
  commit -m "chore: OTA discovery — add ${added} new GitLab opt-in(s)

Co-authored-by: Ona <no-reply@ona.com>" 2>/dev/null

auth_url=$(git remote get-url origin 2>/dev/null | sed "s|://|://oauth2:${GITLAB_TOKEN}@|")
git push --quiet "$auth_url" "$BRANCH" 2>/dev/null

source_id_self=$(gl_project_id "$SOURCE_PROJECT")
gl_api POST "projects/${source_id_self}/merge_requests" \
  -d "$(python3 -c "
import json
print(json.dumps({
  'source_branch': '${BRANCH}',
  'target_branch': 'main',
  'title': 'chore: OTA discovery — add ${added} new GitLab opt-in(s)',
  'description': 'Discovered via scheduled scan of GitLab forks with .ota/config.yml enabled: true.',
  'remove_source_branch': True
}))
")" >/dev/null

gl_log "Discovery MR opened for ${added} new opt-in(s)"
exit 0
