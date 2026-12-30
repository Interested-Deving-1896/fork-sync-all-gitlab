# Staged union validation contract

The offline suite verifies:

1. The four source branch refs and pinned commit IDs in the integration manifest.
2. The noncanonical status, 22 imported payload paths, and absence of detected conflicts, gitlinks, and LFS pointers.
3. The imported `osp-ooc-root/.gitlab-ci.yml` remains nested and unchanged as historical provenance evidence.
4. The repository-root GitLab pipeline has default-deny settings: all mutation jobs default to `DRY_RUN: "true"`, deployment identity variables are blank, and the underlying scripts enforce explicit live-write gates.
5. All 22 imported payload paths remain below `osp-ooc-root/`.

The root pipeline is hardened but has not been activated or verified in any external GitLab project. The nested imported copy is not an operational configuration. No GitLab activation, provider write, live sync, or OTA delivery is performed by these tests.
