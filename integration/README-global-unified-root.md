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

## Materialization implementation

A manual GitHub Actions workflow and a standard-library Python materializer are now committed:

- `scripts/materialize_global_root.py`
- `tests/test_materialize_global_root.py`
- `.github/workflows/materialize-global-unified-root.yml`

The workflow is deliberately manual (`workflow_dispatch`). It checks out the four immutable source commits recorded in the manifest, places each source under its own provenance namespace in `materialized/sources/`, records file modes and Git object IDs, computes SHA-256 hashes, records symlink targets and submodule gitlinks, detects Git LFS pointer files, and generates path, conflict, provenance, and validation reports. It then creates a separate generated branch and draft PR in this integration repository. It does not write to any source GitHub or GitLab project.

The four source pins are recorded in `integration/global-unified-root.json`. They are the verified main-branch commits captured during the prior inventory comparison; the workflow intentionally uses those immutable commit IDs rather than floating branch names.

## Remaining execution and validation gates

- The workflow has been implemented but has not yet been dispatched or run from this environment. GitHub exposes `workflow_dispatch` only after the workflow file is present on the repository's default branch; therefore this draft must pass independent review and be accepted before the manual materialization run can be launched. No merge was performed here.
- Git LFS pointer files are preserved and reported; LFS payload objects are not downloaded.
- Submodule gitlinks are recorded; submodule repositories are not recursively materialized.
- The generated matrix and conflict report must be reviewed, then independent review and CI must pass before merge.

See [the machine-readable integration manifest](integration/global-unified-root.json) for pinned source heads, implementation status, and gates.
