# OSP/OOC content union (staged)

This directory contains a deterministic, provenance-preserving union of four pinned integration workspace branches. It is deliberately nested under `osp-ooc-root/` so imported CI configuration and scripts are not activated by this repository.

## Contents

- `github-snapshots/`: GitHub workspace snapshot material.
- `gitlab-snapshots/`: GitLab workspace snapshot material.
- `unified-snapshots/`: separate OSP and OOC provider-blend snapshots.
- `config/`, `scripts/`, `.gitlab-ci.yml`, and `AGENTS.md`: shared working-tree content preserved as inert imported files.

## Provenance and validation

See [INTEGRATION-MANIFEST.json](INTEGRATION-MANIFEST.json) for the exact four source commit IDs, import counts, validation evidence, and safety limitations. The four pinned snapshots contributed 22 distinct paths; shared paths were byte-identical and the materializer reported zero divergent paths, gitlinks, or LFS pointer files. Six offline materializer tests passed, including Git blob content verification.

## Important boundary

This is a staged content union, **not** a selected canonical root, executable integration, or live GitLab/GitHub configuration. Do not move imported CI files to repository root or invoke imported scripts until their behavior, credentials, write gates, and provider-specific contracts have been reviewed and explicitly authorized. No live provider writes, sync, OTA delivery, deployment, release, or merge was performed.
