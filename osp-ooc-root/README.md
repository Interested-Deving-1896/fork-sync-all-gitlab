# OSP/OOC content union (staged)

This directory contains a deterministic, provenance-preserving union of four pinned integration workspace branches. The imported copy is nested under `osp-ooc-root/`; that nested copy does not itself become repository-root CI configuration.

## Contents

- `github-snapshots/`: GitHub workspace snapshot material.
- `gitlab-snapshots/`: GitLab workspace snapshot material.
- `unified-snapshots/`: separate OSP and OOC provider-blend snapshots.
- `config/`, `scripts/`, `.gitlab-ci.yml`, and `AGENTS.md`: imported source content preserved under this directory.

## Provenance and validation

See [INTEGRATION-MANIFEST.json](INTEGRATION-MANIFEST.json) for the exact four source commit IDs, import counts, validation evidence, and safety limitations. The four pinned snapshots contributed 22 distinct paths; shared paths were byte-identical and the materializer reported zero divergent paths, gitlinks, or LFS pointer files. Six offline materializer tests passed, including Git blob content verification.

## Important GitLab CI boundary

The repository already has a root-level `.gitlab-ci.yml`, and it is byte-for-byte identical to the imported copy in this directory. The root pipeline contains scheduled/manual jobs and sets `DRY_RUN` to `false` by default for several mutation-capable scripts. Therefore, while the imported copy remains nested, **the repository as a whole must not be treated as safe to mirror or activate in GitLab** until the root pipeline and its scripts are separately hardened and validated.

No GitLab project activation or pipeline execution for this central repository was performed or verified here. The staged union is **not** a selected canonical executable root, proof of provider parity, or authorization for live sync, OTA delivery, deployment, release, or credential changes. LFS payloads and recursive submodule contents were not materialized.
