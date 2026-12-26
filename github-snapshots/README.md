# GitHub OSP/OOC source snapshots

These branches are reserved integration workspaces for source-specific GitHub repository snapshots.

- `github/osp-ops-root` tracks the OSP OPS source reference.
- `github/ooc-ops-root` tracks the OOC OPS source reference.

The initial manifests record repository identity and explicitly mark source-tree materialization as pending. Branch creation alone does not copy source Git objects or file contents. Do not treat either branch as a complete snapshot until a recursive tree/blob transfer and hash/mode verification have been completed.

Preserve source provenance, symlinks, executable modes, LFS pointers, and all divergent variants. Do not silently choose a winner when reconciling OSP and OOC.
