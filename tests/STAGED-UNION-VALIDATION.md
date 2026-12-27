# Staged union validation contract

The five-test suite in `test_staged_union.py` verifies:

1. The four source branch refs and pinned commit IDs in the integration manifest.
2. The noncanonical status, 22 imported payload paths, and absence of detected conflicts, gitlinks, and LFS pointers.
3. The imported `osp-ooc-root/.gitlab-ci.yml` is nested and byte-identical to the repository's existing root `.gitlab-ci.yml`.
4. The root GitLab pipeline has scheduled/manual triggers and `DRY_RUN=false` defaults for mutation-capable scripts, and is therefore not safe to activate or mirror without separate hardening.
5. All 22 imported payload paths remain below `osp-ooc-root/`.

The root pipeline is part of the existing repository, not newly activated by the nested import. Its actual execution status in any external GitLab project is unverified. No GitLab activation, provider write, live sync, or OTA delivery is performed by these tests.
