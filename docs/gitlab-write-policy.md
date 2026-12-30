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
