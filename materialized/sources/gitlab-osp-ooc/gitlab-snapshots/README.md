# OSP + OOC unified GitLab root snapshot

This branch is the integration workspace for the two GitLab `fork-sync-all` root trees.

## Source snapshots

- OSP OPS: `openos-project/ops/fork-sync-all`, ref `main`, commit `fde9ab930b1bb92d6b8617f72782b52f3a3afc34`.
- OOC OPS: `openos-project-ooc-ecosystem/ops/fork-sync-all`, ref `main`, commit `2a789456d2a59381296b1acab86c0bd8bd52a44a`.

## Comparison

Both snapshots contain 1,990 paths (1,641 files and 349 directories). All 1,990 paths exist in both sources. 1,976 entries match by path, type, mode, and GitLab object ID; 14 entries differ. The JSON inventory records both OSP and OOC object IDs/modes for every differing path. No source has been silently selected as the winner.

See [`gitlab-snapshots/osp-ooc-unified-root-tree.json`](gitlab-snapshots/osp-ooc-unified-root-tree.json) for the complete inventory and per-source variants.

## Materialization status

**Inventory only.** This branch does not yet contain the complete GitLab source file contents as GitHub Git objects. The source root trees have not been copied into separate subdirectories or overlaid at the branch root. The individual source branches remain the authoritative snapshots until full content transfer and verification are completed.

## Reconciliation policy

1. Keep the OSP and OOC source branches separate and immutable during integration.
2. Preserve both variants for every divergent path until reviewed.
3. Do not overwrite a differing file based on source order or branch creation order.
4. Materialize the shared tree and the 14 divergent paths with source provenance, then run content, executable-mode, and path verification.
5. Keep the unified branch unmerged until independent review and CI validation pass.
