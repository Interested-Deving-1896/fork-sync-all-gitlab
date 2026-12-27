#!/usr/bin/env bash
#
# mirror-chain-gitlab.sh
#
# Manages the GitLab mirror chain: pushes repos from a source GitLab namespace
# to one or more downstream namespaces, creating projects if they don't exist.
#
# Equivalent of mirror-osp-to-gitlab.yml / mirror-to-osp.yml on the GitHub side.
#
# Required env:
#   GITLAB_TOKEN        GitLab PAT with api + write_repository scopes
#   GITLAB_SOURCE_NS    Source namespace (e.g. openos-project)
#
# Optional env:
#   GITLAB_URL          https://gitlab.com (default)
#   GITLAB_DOWNSTREAM   Space-separated downstream namespaces to mirror into
#                       Default: empty (no downstream push)
#   REPO_FILTER         Substring filter on project name
#   DRY_RUN             true (default); live writes require ALLOW_LIVE_WRITES=true
#   SUBGROUP_MAP        Path to subgroup map YAML (default: config/gitlab-subgroups.yml)
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gl-api.sh
source "${SCRIPT_DIR}/gl-api.sh"

: "${GITLAB_SOURCE_NS:?GITLAB_SOURCE_NS is required}"

DRY_RUN="${DRY_RUN:-true}"
REPO_FILTER="${REPO_FILTER:-}"
GITLAB_DOWNSTREAM="${GITLAB_DOWNSTREAM:-}"
SUBGROUP_MAP="${SUBGROUP_MAP:-config/gitlab-subgroups.yml}"

if [[ "$DRY_RUN" != "true" && "${ALLOW_LIVE_WRITES:-false}" != "true" ]]; then
  gl_die "Live mirror writes require ALLOW_LIVE_WRITES=true"
fi

pushed=0; failed=0; skipped=0

# ── helpers ───────────────────────────────────────────────────────────────────

# Resolve target subgroup for a repo name from the subgroup map
resolve_subgroup() {
  local repo_name="$1"
  if [[ ! -f "$SUBGROUP_MAP" ]]; then
    echo "${GITLAB_SOURCE_NS}"
    return
  fi
  python3 - "$repo_name" "$SUBGROUP_MAP" <<'PYEOF'
import sys, re

repo = sys.argv[1]
mapfile = sys.argv[2]

with open(mapfile) as f:
    content = f.read()

current_subgroup = None
current_path = None
in_repos = False

for line in content.splitlines():
    s = line.strip()
    # Top-level subgroup key
    if re.match(r'^[a-z_-]+:$', s) and not s.startswith('-'):
        current_subgroup = s.rstrip(':')
        current_path = None
        in_repos = False
    elif s.startswith('path:') and current_subgroup:
        current_path = s.split(':', 1)[1].strip()
    elif s == 'repos:':
        in_repos = True
    elif in_repos and s.startswith('- '):
        if s[2:].strip() == repo:
            print(current_path or current_subgroup)
            sys.exit(0)
    elif s and not s.startswith('-') and not s.startswith('#') and in_repos:
        in_repos = False

# Default subgroup
for line in content.splitlines():
    if line.strip().startswith('default_subgroup:'):
        print(line.split(':', 1)[1].strip())
        sys.exit(0)

print(sys.argv[1].split('/')[0])  # fallback: source namespace
PYEOF
}

# Push a single project to a downstream namespace
push_to_downstream() {
  local source_path="$1" downstream_ns="$2"
  local repo_name="${source_path##*/}"

  local target_path="${downstream_ns}/${repo_name}"
  local source_url="${GITLAB_URL}/${source_path}.git"
  local target_url="${GITLAB_URL}/${target_path}.git"

  # Ensure target project exists
  if ! gl_project_exists "$target_path"; then
    if [[ "$DRY_RUN" == "true" ]]; then
      gl_log "DRY: would create ${target_path}"
    else
      gl_log "  Creating ${target_path}..."
      local ns_id
      ns_id=$(gl_api GET "namespaces?search=${downstream_ns}" \
        | python3 -c "
import sys, json
items = json.load(sys.stdin)
for item in items:
    if item.get('full_path') == '${downstream_ns}':
        print(item['id'])
        break
" 2>/dev/null || echo "")

      if [[ -z "$ns_id" ]]; then
        gl_warn "  Cannot resolve namespace ID for ${downstream_ns} — skipping"
        return 1
      fi

      gl_api POST "projects" \
        -d "{\"name\":\"${repo_name}\",\"path\":\"${repo_name}\",\"namespace_id\":${ns_id},\"visibility\":\"public\"}" \
        >/dev/null || { gl_warn "  Failed to create ${target_path}"; return 1; }
    fi
  fi

  if [[ "$DRY_RUN" == "true" ]]; then
    gl_log "DRY: would push ${source_path} → ${target_path}"
    return 0
  fi

  # Clone source and push to target
  local tmpdir
  tmpdir=$(mktemp -d)
  # shellcheck disable=SC2064
  trap "rm -rf '${tmpdir}'" RETURN

  local auth_source auth_target
  auth_source=$(echo "$source_url" | sed "s|://|://oauth2:${GITLAB_TOKEN}@|")
  auth_target=$(echo "$target_url" | sed "s|://|://oauth2:${GITLAB_TOKEN}@|")

  if ! git clone --quiet --mirror "$auth_source" "${tmpdir}/repo.git" 2>/dev/null; then
    gl_warn "  Clone failed for ${source_path}"
    return 1
  fi

  pushd "${tmpdir}/repo.git" >/dev/null
  # Push all refs except GitLab-only branches we want to preserve
  local push_rc=0
  git push --quiet --force "$auth_target" \
    'refs/heads/*:refs/heads/*' \
    'refs/tags/*:refs/tags/*' 2>/dev/null || push_rc=$?
  popd >/dev/null

  return $push_rc
}

# ── main ──────────────────────────────────────────────────────────────────────

echo "Mirror chain: ${GITLAB_SOURCE_NS} → ${GITLAB_DOWNSTREAM:-<none>}"
[[ "$DRY_RUN" == "true" ]] && echo "Dry run — no changes will be made."
echo ""

if [[ -z "$GITLAB_DOWNSTREAM" ]]; then
  echo "No GITLAB_DOWNSTREAM set — nothing to mirror."
  exit 0
fi

# Fetch all projects in source namespace
mapfile -t PROJECTS < <(
  gl_api_paginate "groups/${GITLAB_SOURCE_NS}/projects?include_subgroups=true" 2>/dev/null \
  | python3 -c "
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        p = json.loads(line)
        print(p['path_with_namespace'])
    except: pass
" 2>/dev/null
)

echo "Found ${#PROJECTS[@]} projects in ${GITLAB_SOURCE_NS}"
echo ""

total=${#PROJECTS[@]}
current=0

for project_path in "${PROJECTS[@]}"; do
  [[ -z "$project_path" ]] && continue
  (( current++ ))

  repo_name="${project_path##*/}"
  [[ -n "$REPO_FILTER" && "$repo_name" != *"$REPO_FILTER"* ]] && (( skipped++ )) && continue

  echo "[${current}/${total}] ${project_path}"

  for downstream_ns in $GITLAB_DOWNSTREAM; do
    rc=0
    push_to_downstream "$project_path" "$downstream_ns" || rc=$?
    if [[ "$rc" -eq 0 ]]; then
      gl_log "  → ${downstream_ns}/${repo_name} done."
      (( pushed++ ))
    else
      gl_warn "  → ${downstream_ns}/${repo_name} failed."
      (( failed++ ))
    fi
  done
done

echo ""
echo "========================================"
echo "  Mirror chain complete"
echo "  Projects: ${current}/${total}"
echo "  Pushed:   ${pushed}"
echo "  Failed:   ${failed}"
echo "  Skipped:  ${skipped}"
echo "========================================"
[[ "$failed" -gt 0 ]] && exit 1
exit 0
