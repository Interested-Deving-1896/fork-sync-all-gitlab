# GitLab adapter write policy

Mutation-capable adapter scripts and CI jobs are preview-only by default.

- `DRY_RUN` defaults to `true` in fork sync, mirror chain, template propagation, OTA discovery, cross-variant sync, and OTA delivery.
- Live fork synchronization, mirroring, template propagation, and OTA discovery require `ALLOW_LIVE_WRITES=true`.
- Destructive fork force-sync additionally requires `ALLOW_FORCE_SYNC=true`.
- Overwriting existing template-consumer files additionally requires `ALLOW_TEMPLATE_FORCE=true`.
- Cross-variant provider writes require `ALLOW_LIVE_WRITES=true` in their existing wrappers.
- OTA delivery additionally requires `ALLOW_OTA_DELIVERY=true`.
- The manual OTA opt-in job requires `ALLOW_OTA_OPT_IN=true`.
- GitLab namespace, owner, and project identity remain blank until explicitly configured for a deployment.

## Relationship to FSA Global Authorization Gate #1011

These environment-variable checks are adapter-local operational guardrails only. They are **not** an #1011 authorization decision, do not authenticate an issuer, do not bind approval to an immutable operation/plan, and do not prove that every writer, retry, child process, workflow dispatch, or recovery path is intercepted.

Before any provider mutation is considered, the canonical FSA #1011 gate must issue a cryptographically verifiable, operation-bound decision and every mutation-capable path must enforce it immediately before the write. Missing, malformed, stale, expired, replayed, mismatched, revoked, or out-of-scope decisions must deny by default. This repository currently does not claim that such a verifier or complete writer interception is implemented.

CI variables must be scoped and protected by the project administrator. No credentials, project settings, schedules, or live provider state are changed by this policy patch.

## Newly identified source-audit blocker: template propagation

The refreshed source snapshot contains a material template-propagation risk. `scripts/sync-template-gitlab.sh` declares `MANIFEST_FILE` but collects candidate files with a broad `find . -type f` scan rather than enforcing the profile include list in `config/template-manifest.yml`. Its exclusion matcher compares paths against several directory names without recursive globbing, so entries beneath those directories may not be excluded. As a result, operational or repository-specific files can enter a consumer payload if the write path is enabled.

**Disposition:** template propagation is not approved for live use. Before reconsideration, implement a manifest-driven allowlist with normalized relative paths, recursive exclusions, per-consumer profile handling, and tests proving that operational material, secrets, generated snapshots, and unrelated project trees cannot be copied. The existing dry-run and environment gates do not mitigate an incorrect payload selection.

This is a source-review finding, not a claim that the workflow was run or that any consumer repository was changed.

## Additional blockers from the refreshed 15-commit source diff

The following findings were established by read-only inspection at source commit `a551b7f8d3b1d6a5d01921cbd499aea17a7a0688`. They are static findings; no scripts, workflows, pipelines, or provider endpoints were executed.

- **Mirror-chain ref overwrite:** `scripts/mirror-chain-gitlab.sh` uses `git push --force` with wildcard refspecs for both `refs/heads/*` and `refs/tags/*`. The adjacent comment says GitLab-only branches are preserved, but the actual refspecs do not implement that exclusion. A destination ref can therefore be overwritten.
- **Fork fallback overwrite:** `scripts/sync-all-forks-gitlab.sh` contains a fallback that force-pushes `upstream/<branch>` to the fork's `refs/heads/<branch>`. The fallback is guarded by adapter-local `FORCE`, `ALLOW_FORCE_SYNC`, and `ALLOW_LIVE_WRITES` checks, not by the canonical #1011 operation-bound verifier.
- **Cross-provider default-branch writes:** `scripts/variant-merge.py` contains GitHub contents PUT and GitLab file POST/PUT paths. Its local `--allow-live-writes` option can authorize direct writes to provider default branches; this is not a canonical #1011 decision or complete writer interception.
- **OTA consumer mutations:** `scripts/ota-deliver-gitlab.sh` clones consumer repositories, creates `ota/<version>` branches, pushes them, and opens merge requests. `scripts/ota-discover-gitlab.sh` can update the registry, push a discovery branch, and open a merge request. These are mutation-capable workflows, not read-only discovery.
- **Credential-bearing API helper:** `scripts/gl-api.sh` requires `GITLAB_TOKEN` and exposes arbitrary HTTP methods. It is not a suitable read-only MPEF transport boundary.

**Disposition:** all of these writer paths remain blocked for live use. Adapter-local flags, CI variable defaults, manual workflow triggers, or a successful dry-run do not establish #1011 authorization. Reconsideration requires the canonical cryptographic operation-bound decision and enforcement at every provider write, Git ref push, child process, retry, workflow, and recovery path. Mirror operations additionally require exact ref allowlists and non-force update semantics unless a separately scoped operation is explicitly approved. Cross-provider default-branch writes require a separately approved PR-based lifecycle rather than implicit direct writes.
