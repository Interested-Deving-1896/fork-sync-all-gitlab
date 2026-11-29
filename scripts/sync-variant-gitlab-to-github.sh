#!/usr/bin/env bash
#
# sync-variant-gitlab-to-github.sh
#
# Runs on the GitLab side (fork-sync-all-gitlab). Stages union-merged registry
# and blocklist files as a candidate branch plus draft PR on GitHub. Prose files (AGENTS.md,
# schema.yml, etc.) are NOT pushed back — GitHub is source of truth for those.
#
# Triggered by:
#   - GitLab CI push pipeline when shared files change
#   - Hourly GitLab CI schedule (full reconciliation)
#
# Required env:
#   GH_TOKEN        GitHub PAT with repo read/write scope for candidate branch and draft PR
#   GITLAB_TOKEN    GitLab PAT with api scope (read is sufficient for this direction)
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
GITLAB_PROJECT="${GITLAB_PROJECT:-openos-project/fork-sync-all-gitlab}"
GITLAB_URL="${GITLAB_URL:-https://gitlab.com}"
DRY_RUN="${DRY_RUN:-true}"
APPLY_CHANGES="${APPLY_CHANGES:-false}"
if [[ "$DRY_RUN" == "true" ]]; then
  DRY_RUN_ARGS=(--dry-run)
elif [[ "$DRY_RUN" == "false" && "$APPLY_CHANGES" == "true" ]]; then
  DRY_RUN_ARGS=(--apply --allow-github-writes)
else
  echo "Refusing to apply: require DRY_RUN=false and APPLY_CHANGES=true." >&2
  exit 2
fi
GITHUB_WRITE_ENABLED="${GITHUB_WRITE_ENABLED:-false}"
if [[ "$DRY_RUN" == "false" && "$GITHUB_WRITE_ENABLED" != "true" ]]; then
  echo "Refusing GitHub writes: require GITHUB_WRITE_ENABLED=true." >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Cross-variant sync: GitLab → GitHub (union-merge only)"
echo "  Source:  ${GITLAB_PROJECT}"
echo "  Target:  ${GITHUB_REPO}"
[[ "$DRY_RUN" == "true" ]] && echo "  Mode:    dry run"
echo ""

python3 "${SCRIPT_DIR}/variant-merge.py" \
  --github-token   "$GH_TOKEN" \
  --gitlab-token   "$GITLAB_TOKEN" \
  --github-repo    "$GITHUB_REPO" \
  --gitlab-project "$GITLAB_PROJECT" \
  --gitlab-url     "$GITLAB_URL" \
  --direction      gitlab-to-github \
  "${DRY_RUN_ARGS[@]}"
