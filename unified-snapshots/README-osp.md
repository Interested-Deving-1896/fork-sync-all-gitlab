# OSP GitHub + GitLab unified workspace

This branch is the dedicated integration workspace for the matching GitHub and GitLab source repositories.

## Sources

- GitHub workspace: `github/osp-ops-root`
- GitLab workspace: `gitlab/osp-ops-root`
- Machine-readable status: `unified-snapshots/osp-unified-root.json`

## Reconciliation contract

- Preserve source-provider and commit provenance for every imported path.
- Retain one copy only after blob content and file mode are proven identical.
- Preserve both provider variants for divergent paths; do not silently select a winner.
- Preserve executable modes, symlinks, submodules and Git LFS pointers.
- Keep this branch unmerged pending complete materialization, verification, CI and independent review.

## Current limitation

The GitLab side has a recursive tree inventory, but not blob contents in this integration workspace. The GitHub side currently has source-reference manifests only. Therefore this branch is an integration workspace and provenance contract, **not yet a complete blended source tree**. See the JSON manifest for exact source refs, counts, safety status and remaining steps.

No source repository was modified. No merge, default-branch change, live sync, deployment or release was performed.
