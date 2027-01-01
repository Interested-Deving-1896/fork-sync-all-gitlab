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

## Additional blockers from the refreshed 15-commit source diff

The following findings were established by read-only inspection at source commit `a551b7f8d3b1d6a5d01921cbd499aea17a7a0688`. They are static findings; no scripts, workflows, pipelines, or provider endpoints were executed.

- **Mirror-chain ref overwrite:** `scripts/mirror-chain-gitlab.sh` uses `git push --force` with wildcard refspecs for both `refs/heads/*` and `refs/tags/*`. The adjacent comment says GitLab-only branches are preserved, but the actual refspecs do not implement that exclusion. A destination ref can therefore be overwritten.
- **Fork fallback overwrite:** `scripts/sync-all-forks-gitlab.sh` contains a fallback that force-pushes `upstream/<branch>` to the fork's `refs/heads/<branch>`. The fallback is guarded by adapter-local `FORCE`, `ALLOW_FORCE_SYNC`, and `ALLOW_LIVE_WRITES` checks, not by the canonical #1011 operation-bound verifier.
- **Cross-provider default-branch writes:** `scripts/variant-merge.py` contains GitHub contents PUT and GitLab file POST/PUT paths. Its local `--allow-live-writes` option can authorize direct writes to provider default branches; this is not a canonical #1011 decision or complete writer interception.
- **OTA consumer mutations:** `scripts/ota-deliver-gitlab.sh` clones consumer repositories, creates `ota/<version>` branches, pushes them, and opens merge requests. `scripts/ota-discover-gitlab.sh` can update the registry, push a discovery branch, and open a merge request. These are mutation-capable workflows, not read-only discovery.
- **Credential-bearing API helper:** `scripts/gl-api.sh` requires `GITLAB_TOKEN` and exposes arbitrary HTTP methods. It is not a suitable read-only MPEF transport boundary.

**Disposition:** all of these writer paths remain blocked for live use. Adapter-local flags, CI variable defaults, manual workflow triggers, or a successful dry-run do not establish #1011 authorization. Reconsideration requires the canonical cryptographic operation-bound decision and enforcement at every provider write, Git ref push, child process, retry, workflow, and recovery path. Mirror operations additionally require exact ref allowlists and non-force update semantics unless a separately scoped operation is explicitly approved. Cross-provider default-branch writes require a separately approved PR-based lifecycle rather than implicit direct writes.


## CI and workflow execution-path findings at the refreshed pin

Further read-only inspection of `a551b7f8d3b1d6a5d01921cbd499aea17a7a0688` identified these additional blockers:

- **Write-enabled GitHub materialization workflow:** `.github/workflows/materialize-global-unified-root.yml` is triggered by pushes to `unified/osp-ooc-global-root` and by `workflow_dispatch`. It grants `contents: write` and `pull-requests: write`, then pushes a generated branch and opens a draft PR using `github.token`. It is not an offline/read-only validation workflow. Do not dispatch or activate it under the offline-only MPEF scope.
- **GitLab CI job-variable override risk:** `.gitlab-ci.yml` assigns `DRY_RUN: "true"` to mutation-capable jobs, but the scripts also accept `DRY_RUN=false` plus adapter-local allow flags. Pipeline, project, group, or instance variable precedence can override job defaults. A YAML default is not a non-bypassable authorization boundary.
- **Manual OTA opt-in writer:** the web-triggered `ota-opt-in` job can commit `.ota/config.yml` and push it using `GITLAB_TOKEN` when `ALLOW_OTA_OPT_IN=true`. This is a provider write path, not a read-only opt-in preview.
- **OTA target-host credential binding:** `scripts/ota-payload-build-gitlab.py` attaches the GitLab token to the origin parsed from `target_url`, but does not verify that this origin matches an explicit trusted GitLab host allowlist before cloning. An untrusted or misconfigured target URL could therefore receive the credential. Require strict scheme/host/port validation against configured trusted origins before constructing auth headers, and test redirects and credential non-forwarding.
- **Materializer trigger and side effects:** `scripts/materialize_global_root.py` fetches named branches into local remote-tracking refs and deletes/recreates the local `materialized/` output directory. The enclosing workflow additionally publishes a branch and PR. This is reproducible snapshot generation, but it is not a no-side-effect CI job.

**Disposition:** keep all such jobs disabled from MPEF and treat workflow dispatch, pipeline variable changes, protected-variable access, and token-bearing operations as separately gated. Before activation, bind each job to the canonical #1011 operation decision, remove variable-override bypasses, narrow token permissions, validate trusted origins, and intercept every write immediately before execution. No workflow or pipeline was dispatched in this audit.


## Cross-variant GitLab-to-GitHub writer path

A further read-only inspection of the pinned `.gitlab-ci.yml` and `scripts/sync-variant-gitlab-to-github.sh` identified a concrete scheduled/push-triggered provider-write chain:

- The `sync-to-github` job is eligible on default-branch changes to the shared OTA registry/blocklist, on its schedule, and on a manual web pipeline.
- The job invokes `scripts/sync-variant-gitlab-to-github.sh`, which requires both `GH_TOKEN` and `GITLAB_TOKEN`, defaults `DRY_RUN` to true, and passes `--allow-live-writes` when `DRY_RUN=false` and `ALLOW_LIVE_WRITES=true`.
- The wrapper invokes `scripts/variant-merge.py`. In the GitLab-to-GitHub direction, that script can use the GitHub Contents API PUT to update shared registry/blocklist files on the GitHub repository's default branch. Its authorization remains the local CLI flag, not a canonical #1011 decision.
- The job-level `DRY_RUN: "true"` remains overridable by higher-precedence CI variables. The script's token requirements and API write implementation are not intercepted by a shared operation-bound authorization verifier.

**Disposition:** treat this as an additional cross-provider writer and credential-bearing execution path. Do not schedule, manually run, or activate it as an MPEF collection action. Before any future use, require canonical #1011 authorization bound to the exact repository, refs, files, direction, plan digest, and head; verify the decision immediately before the GitHub write; use a narrowly scoped token; and remove CI variable override as an authorization mechanism. No job, token, pipeline, or provider endpoint was executed during this inspection.


## Offline CI workflow hardening observations

Read-only inspection of `.github/workflows/adapter-policy-tests.yml` on `main` found a pull-request workflow with `contents: read` and an offline unittest command. This is materially safer than the provider-writer workflows above, and its permissions should remain read-only. Two reproducibility/supply-chain improvements remain:

- `actions/checkout@v4` and `actions/setup-python@v5` are floating major-version tags rather than immutable action commit pins.
- The job does not set an explicit `timeout-minutes`, so a stuck test job is bounded only by the platform default.

Pin third-party actions to reviewed full commit SHAs (with version comments), set a bounded job timeout, and keep `pull_request` rather than `pull_request_target`. This is a hardening recommendation, not evidence that the current workflow has write access. The workflow was inspected but not dispatched; no CI result is inferred.


## Staged-union validation workflow

The pinned source also adds `.github/workflows/staged-union-validation.yml`. It runs on pull requests targeting `unified/osp-ooc-global-root` when staged import paths or its test/workflow change, and on two named validation/reconciliation branches. It declares `contents: read` and runs only `tests/test_staged_union.py`; no provider-write permission or `pull_request_target` trigger is present in the inspected file.

Like the adapter policy-test workflow, it uses floating `actions/checkout@v4` and `actions/setup-python@v5` references and has no explicit `timeout-minutes`. Pin action SHAs and bound execution time. This is a CI supply-chain/reliability hardening item, not a writer-path finding. The workflow was not dispatched.


## Template propagation and API-origin findings at the pinned source

A further read-only inspection of `scripts/sync-template-gitlab.sh`, `scripts/gl-api.sh`, and `config/template-manifest.yml` at `a551b7f8d3b1d6a5d01921cbd499aea17a7a0688` found additional live-propagation and credential-boundary blockers:

- **Manifest is descriptive, not enforced:** the GitLab template script reads `CONSUMERS_FILE` to select projects but does not parse or apply `MANIFEST_FILE` or profile include/exclude rules. Instead, it builds candidates with `find . -type f`. The manifest's declared allowlist/profile semantics therefore do not constrain the payload.
- **Recursive exclusions do not work as written:** `is_excluded` uses shell case matching against patterns such as `DOCS/`, `tests/`, and `node_modules/`. Those directory-name patterns do not match descendants such as `DOCS/guide.md` or `tests/test_x.py`; only exact strings match. The collection command can therefore include operational docs, tests, and other files that the comments say should never propagate.
- **Payload scope is broader than the stated policy:** because the candidate list is every regular file below the working tree except a few direct exclusions, files such as nested operational/configuration material can be sent to consumers. This is especially consequential because the writer can create or replace files on each consumer's default branch.
- **API token destination is configurable:** `gl-api.sh` constructs the API base from `GITLAB_URL` and sends `PRIVATE-TOKEN: ${GITLAB_TOKEN}` to that origin. There is no explicit HTTPS origin allowlist in the helper. A compromised or mistaken `GITLAB_URL` can direct the credential-bearing request to an unintended host. Validate scheme, host, and port before any authenticated request and reject redirects or destination changes unless explicitly allowlisted.
- **Failure accounting is misleading:** the template loop logs individual file-write failures but does not increment the declared `failed` counter for those failures; the consumer can still be counted as synced and the script can exit successfully. A successful exit therefore does not prove complete propagation.

**Disposition:** do not activate template propagation. Replace the broad filesystem walk with a validated manifest-derived allowlist; use a real YAML parser and implement recursive path exclusions with normalized POSIX paths; reject absolute paths, traversal, symlink escapes, and special files; validate the GitLab API origin before attaching credentials; and make any per-file failure fail the consumer/job closed. Add fixture tests for nested excluded paths, unlisted files, malformed manifests, symlink/path traversal, non-HTTPS or untrusted API origins, and partial-write failures. No template sync or API request was executed during this audit.
