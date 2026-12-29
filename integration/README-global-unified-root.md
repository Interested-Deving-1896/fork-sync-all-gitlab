# OSP + OOC Global Unified Root

## Purpose

This integration branch reconciles the four explicitly requested workspace branches in
`Interested-Deving-1896/fork-sync-all-gitlab`:

| Input branch | Role |
|---|---|
| `github/osp-ooc-unified-root` | GitHub-side OSP + OOC combined inventory |
| `gitlab/osp-ooc-unified-root` | GitLab-side OSP + OOC combined inventory |
| `unified/osp-ops-root` | OSP provider-blended inventory |
| `unified/ooc-ops-root` | OOC provider-blended inventory |

These are the actual inputs. The four underlying provider repositories' `main` branches are
not substitutes for these integration branches.

## Materialization

Run `python scripts/materialize_global_root.py --workspace .` from a full checkout of this
repository. The script fetches each named branch from `origin`, resolves and records its
exact commit SHA at run time, and exports its tracked tree under a separate namespace:

- `materialized/sources/github-osp-ooc/`
- `materialized/sources/gitlab-osp-ooc/`
- `materialized/sources/osp-provider-blend/`
- `materialized/sources/ooc-provider-blend/`

It generates resolved source heads, a path-source matrix, divergent-path report,
provenance manifest, and validation report. It records Git modes/object IDs, computes
SHA-256 for materialized files, preserves symlinks, and records submodule gitlinks and
Git LFS pointer files. It never silently selects a winner or writes to the four source
branches.

## Review and safety boundaries

The manual GitHub Actions workflow creates a separate generated branch and draft PR only
after materialization and unit tests succeed. It requires the workflow to be available on
the repository default branch before it can be manually dispatched. No merge, source
branch update, live sync, deployment, release, or production workflow is performed.

Git LFS payload objects are not downloaded and submodule repositories are not recursively
cloned; these remain explicit follow-up validation items. A generated matrix is evidence
for review, not approval to reconcile or merge divergent content. Independent review is
required before merge.
