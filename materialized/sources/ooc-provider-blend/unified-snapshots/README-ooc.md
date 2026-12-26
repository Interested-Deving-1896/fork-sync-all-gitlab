# OOC GitHub + GitLab unified workspace

This branch pairs the GitHub source `OpenOS-Project-Ecosystem-OOC/fork-sync-all` with the GitLab source `openos-project-ooc-ecosystem/ops/fork-sync-all`.

## Verified source comparison

- Both providers expose **1,641 file paths** (1,990 total recursive tree entries including 349 directories).
- No provider-only file paths were found.
- 1,639 file paths have matching Git object IDs and file modes.
- **2 paths diverge** by blob object ID or mode; both provider versions must be retained pending review.
- The GitHub source `main` head and recursive tree were verified. The GitLab `main` head and recursive tree were verified.
- The OSP and OOC GitHub recursive trees currently share the same tree object SHA: `08852594df9b4dc1cf49d19041dc0218451257b9`.

### Divergent paths

- `DOCS/generated/eco-audit.md`
- `README.md`

## Current status

This is a **verified inventory and reconciliation workspace**, not yet a materialized source-code blend. Tree object IDs and modes were compared across all file paths; file bytes have not yet all been imported into this repository and independently re-hashed.

Next work is to import the common files, preserve both provider variants for divergent paths, handle symlinks/submodules/LFS explicitly, verify imported bytes and modes, run offline validation and CI, and obtain independent review.

No source repository was modified. No merge, default-branch change, live sync, deployment, or release was performed.
