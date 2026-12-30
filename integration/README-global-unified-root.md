# OSP + OOC Global Unified Root

## Purpose

This integration records four explicitly requested workspace branch trees from the GitHub-hosted repository `Interested-Deving-1896/fork-sync-all-gitlab`:

| Input branch | Role |
|---|---|
| `github/osp-ooc-unified-root` | GitHub-side OSP + OOC combined inventory |
| `gitlab/osp-ooc-unified-root` | GitLab-labelled OSP + OOC captured inventory |
| `unified/osp-ops-root` | OSP provider-blended inventory |
| `unified/ooc-ops-root` | OOC provider-blended inventory |

**Important provenance boundary:** all four refs above are branches in this GitHub repository. In particular, the `gitlab/osp-ooc-unified-root` ref is a GitHub-hosted captured tree; it is not a live GitLab API observation and does not prove current GitLab state or parity.

## Materialization evidence

The materialization workflow completed successfully as GitHub Actions run [#12](https://github.com/Interested-Deving-1896/fork-sync-all-gitlab/actions/runs/52399331499), at commit `a551b7f8d3b1d6a5d01921cbd499aea17a7a0688` (2026-12-28). The checked-in reports record:

- four exact source commit IDs in `materialized/resolved-source-heads.json`;
- 22 paths, zero reported conflicts, zero gitlinks, and zero LFS pointers;
- verified Git blob contents, SHA-256 file digests, modes, and provenance;
- a path/source matrix and provenance manifest.

This is a successful materialization/validation run, not a cross-axis reconciliation approval. No live GitLab endpoint was contacted for this evidence.

## Materialization

Run `python scripts/materialize_global_root.py --workspace .` from a full checkout of this repository. The script fetches each named branch from the GitHub `origin`, resolves and records its exact commit SHA at run time, and exports its tracked tree under a separate namespace:

- `materialized/sources/github-osp-ooc/`
- `materialized/sources/gitlab-osp-ooc/`
- `materialized/sources/osp-provider-blend/`
- `materialized/sources/ooc-provider-blend/`

It generates resolved source heads, a path-source matrix, divergent-path report, provenance manifest, and validation report. It records Git modes/object IDs, computes SHA-256 for materialized files, preserves symlinks, and records submodule gitlinks and Git LFS pointer files. It never silently selects a winner or writes to the four source branches.

## Review and safety boundaries

The manual GitHub Actions workflow can create a separate generated branch and draft PR only after materialization and unit tests succeed. No merge, source branch update, live sync, deployment, release, or production workflow is performed by this documentation or snapshot.

Git LFS payload objects are not downloaded and submodule repositories are not recursively cloned; these remain explicit follow-up validation items. A generated matrix is evidence for review, not approval to reconcile or merge divergent content. Independent review is required before merge. The snapshot must not be represented as live GitLab parity.
