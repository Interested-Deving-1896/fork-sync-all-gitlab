#!/usr/bin/env bash
#
# sync-variant-github-to-gitlab.sh
#
# Runs on the GitHub side (fork-sync-all). Pushes shared config files to
# fork-sync-all-gitlab on GitLab, applying union merge for registries and
# GitHub-wins for prose files.
#
# Triggered by:
#   - Push to main when shared files change (.github/workflows/sync-to-gitlab-variant.yml)
#   - Hourly schedule (full reconciliation)
#
# Required env:
#   GH_TOKEN        GitHub PAT with repo read/write scope
#   GITLAB_TOKEN    GitLab PAT with api + write_repository scopes
#
# Optional env:
#   GITHUB_REPO         Interested-Deving-1896/fork-sync-all (default)
#   GITLAB_PROJECT      openos-project/fork-sync-all-gitlab (default)
#   GITLAB_URL          https://gitlab.com (default)
#   DRY_RUN             false
#
set -uo pipefail

: "${GH_TOKEN:?GH_TOKEN is required}"
: "${GITLAB_TOKEN:?GITLAB_TOKEN is required}"

GITHUB_REPO="${GITHUB_REPO:-Interested-Deving-1896/fork-sync-all}"
: "${GITLAB_PROJECT:?GITLAB_PROJECT must identify the explicitly configured GitLab target}"
GITLAB_URL="${GITLAB_URL:-https://gitlab.com}"
DRY_RUN="${DRY_RUN:-true}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Cross-variant sync: GitHub → GitLab"
echo "  Source:  ${GITHUB_REPO}"
echo "  Target:  ${GITLAB_PROJECT}"
[[ "$DRY_RUN" == "true" ]] && echo "  Mode:    dry run"
echo ""

DRY_RUN_ARGS=()
if [[ "$DRY_RUN" == "true" ]]; then
  DRY_RUN_ARGS+=(--dry-run)
elif [[ "${ALLOW_LIVE_WRITES:-false}" == "true" ]]; then
  DRY_RUN_ARGS+=(--allow-live-writes)
else
  echo "ERROR: live provider writes require ALLOW_LIVE_WRITES=true" >&2
  exit 2
fi

python3 "${SCRIPT_DIR}/variant-merge.py" \
  --github-token  "$GH_TOKEN" \
  --gitlab-token  "$GITLAB_TOKEN" \
  --github-repo   "$GITHUB_REPO" \
  --gitlab-project "$GITLAB_PROJECT" \
  --gitlab-url    "$GITLAB_URL" \
  --direction     github-to-gitlab \
  "${DRY_RUN_ARGS[@]}"
