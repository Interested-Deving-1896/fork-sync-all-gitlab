# OSP + OOC Global Unified Root

## Purpose

This branch is the top-level reconciliation workspace for the four provider/project integration inputs:

| Input | Role |
|---|---|
| `github/osp-ooc-unified-root` | GitHub-side OSP + OOC source inventory |
| `gitlab/osp-ooc-unified-root` | GitLab-side OSP + OOC source inventory |
| `unified/osp-ops-root` | OSP provider-blended inventory and reconciliation record |
| `unified/ooc-ops-root` | OOC provider-blended inventory and reconciliation record |

The goal is a single navigable OSP+OOC integration workspace with provider and organization provenance retained.

## Reconciliation model

1. Resolve and record the exact head commit of each input branch at the start of every materialization run.
2. Build a path-indexed source matrix across all four inputs.
3. Classify each path as identical, provider-divergent, organization-divergent, present in one source only, or metadata-only.
4. Preserve original source variants and provenance. Never silently choose a winner.
5. Materialize identical content once only when object identity and file mode agree. Keep divergent variants in clearly namespaced provenance locations until an explicit reconciliation decision exists.
6. Preserve executable modes and account for symlinks, submodules, Git LFS pointers/objects, and binary files. Do not treat an inventory record as file content.
7. Generate machine-readable conflict and provenance manifests; validate path coverage, object IDs, modes, and content hashes where bytes are available.
8. Open a draft review request only after the source content is materialized and the automated validation is meaningful.

## Important boundaries

- This branch is an integration plan and manifest scaffold, not a materialized merged source tree.
- No source repository or GitLab project is modified by this branch.
- No source branch is merged, no default branch is changed, and no live sync, deployment, release, or production workflow is run.
- Existing provider-specific and OSP/OOC workspaces remain authoritative inputs until a reviewed reconciliation is accepted.
- Independent review is required before any merge.

## Current blockers

- The four source workspaces need their current branch heads and manifests re-resolved together.
- Full source file and Git object materialization is still required; tree inventories alone are insufficient.
- The cross-axis conflict matrix and automated validation suite have not yet been generated from all four inputs.
- LFS, symlink, submodule, executable-mode, and binary handling must be verified during materialization.

See [the machine-readable integration manifest](integration/global-unified-root.json) for the source matrix and status.
