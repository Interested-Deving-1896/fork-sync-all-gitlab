# GitHub OSP/OOC unified integration branch

This branch is the dedicated blended integration workspace for the two source repositories:

- OSP: [OpenOS-Project-OSP/fork-sync-all](https://github.com/OpenOS-Project-OSP/fork-sync-all), staged in `github/osp-ops-root`.
- OOC: [OpenOS-Project-Ecosystem-OOC/fork-sync-all](https://github.com/OpenOS-Project-Ecosystem-OOC/fork-sync-all), staged in `github/ooc-ops-root`.

## Reconciliation contract

- Preserve source provenance for every imported path.
- Retain identical content once only after verifying blob content and file mode.
- Preserve both OSP and OOC variants for divergent paths; do not silently select a winner.
- Preserve symlinks, executable modes, and Git LFS pointers.
- Record path collisions and any intentional canonical mapping explicitly.

## Current status

The branch and its integration manifest are created. **This is not yet a complete blended source snapshot.** The two source-specific branches currently contain provenance/status manifests, not the source repositories' complete Git trees or file contents. The unified manifest therefore marks source commit capture, recursive tree inventory, content transfer, and object verification as pending.

No source repository was modified. No source branch was merged. No default branch was changed. No live sync, deployment, or release was performed.

## Completion gates

1. Capture immutable OSP and OOC source commit SHAs and recursive tree inventories.
2. Transfer source blobs and preserve modes, symlinks, and LFS pointers.
3. Verify path counts, object types, blob hashes, and modes against both source commits.
4. Retain both versions for all divergent paths and document reconciliation.
5. Run CI and obtain independent review before proposing any merge.
