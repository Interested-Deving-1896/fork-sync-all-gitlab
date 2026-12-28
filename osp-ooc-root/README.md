# OSP/OOC content union (staged)

This directory contains a deterministic, provenance-preserving union of four pinned integration workspace branches. The imported copy remains nested under `osp-ooc-root/`; it does not become repository-root CI configuration.

## Contents

- `github-snapshots/`: GitHub workspace snapshot material.
- `gitlab-snapshots/`: GitLab workspace snapshot material.
- `unified-snapshots/`: separate OSP and OOC provider-blend snapshots.
- `config/`, `scripts/`, `.gitlab-ci.yml`, and `AGENTS.md`: imported source content preserved under this directory.

## Provenance and validation

See [INTEGRATION-MANIFEST.json](INTEGRATION-MANIFEST.json) for the exact four source commit IDs, import counts, validation evidence, and safety limitations. The four pinned snapshots contributed 22 distinct paths; shared paths were byte-identical and the materializer reported zero divergent paths, gitlinks, or LFS pointer files. Six offline materializer tests passed, including Git blob content verification.

## Important GitLab CI boundary

The repository-root `.gitlab-ci.yml` and mutation-capable scripts have since been reconciled with the default-deny hardening on `main`: dry-run is the default, live writes require explicit gates, destructive force-sync has a separate gate, and target namespace/project identity remains unset until configured. The nested imported pipeline and scripts remain unchanged historical source evidence. They intentionally differ from the hardened root and must not be copied to the root or activated as an operational pipeline.

No GitLab project activation or pipeline execution for this central repository was performed or verified here. The staged union is **not** a selected canonical executable root, proof of provider parity, or authorization for live sync, OTA delivery, deployment, release, or credential changes. LFS payloads and recursive submodule contents were not materialized.
