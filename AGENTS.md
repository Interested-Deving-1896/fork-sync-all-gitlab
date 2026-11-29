# AGENTS.md — fork-sync-all-gitlab

Agent guidance for this repository.

## What this repo is

`fork-sync-all-gitlab` is the GitLab variant of
[fork-sync-all](https://github.com/Interested-Deving-1896/fork-sync-all).
It provides the same infrastructure capabilities — fork sync, mirror chain
management, template propagation, and OTA updates — but targeting GitLab
namespaces and projects via the GitLab REST API.

The two variants stay in sync on shared config files via bidirectional
cross-variant sync (see **Cross-variant sync** below).

## Architecture

```
fork-sync-all (GitHub)                fork-sync-all-gitlab (GitLab)
  GitHub Actions workflows               GitLab CI jobs (.gitlab-ci.yml)
  scripts/sync-all-forks.sh             scripts/sync-all-forks-gitlab.sh
  scripts/mirror-*.sh                   scripts/mirror-chain-gitlab.sh
  scripts/sync-template.sh              scripts/sync-template-gitlab.sh
  scripts/ota-deliver.sh                scripts/ota-deliver-gitlab.sh
  scripts/ota-discover.sh               scripts/ota-discover-gitlab.sh
  config/ota-registry.yml  ◄──────────► config/ota-registry-gitlab.yml
  config/ota-blocklist.yml ◄──────────► config/ota-blocklist-gitlab.yml
  .ota/schema.yml          ──────────►  .ota/schema.yml  (GitHub wins)
  AGENTS.md                ──────────►  AGENTS.md        (GitHub wins)
  CHANGELOG.md             ──────────►  CHANGELOG.md     (GitHub wins)
  config/template-manifest.yml ──────►  config/template-manifest.yml
```

## Key files

| Path | Purpose |
|---|---|
| `scripts/gl-api.sh` | Shared GitLab API helper (rate-limit retry, pagination, project ID resolution) |
| `scripts/sync-all-forks-gitlab.sh` | Sync all GitLab forks to their upstreams; git fallback on API failure |
| `scripts/mirror-chain-gitlab.sh` | Push projects from source namespace to downstream namespaces |
| `scripts/sync-template-gitlab.sh` | Propagate template files to registered GitLab consumers |
| `scripts/ota-deliver-gitlab.sh` | Open MRs against opted-in GitLab projects on each OTA release |
| `scripts/ota-discover-gitlab.sh` | Scan GitLab forks for `.ota/config.yml`; add new opt-ins to registry |
| `scripts/variant-merge.py` | Union merge (registries/blocklists) + GitHub-wins (prose) between variants |
| `scripts/sync-variant-gitlab-to-github.sh` | Push union-merged config back to GitHub variant |
| `scripts/sync-variant-github-to-gitlab.sh` | Pull shared config from GitHub variant (run on GitHub side) |
| `config/ota-blocklist-gitlab.yml` | GitLab namespace blocklist + profile exclusions |
| `config/ota-registry-gitlab.yml` | Opted-in GitLab project registry |
| `config/template-consumers-gitlab.yml` | GitLab consumer registry for template sync |
| `.gitlab-ci.yml` | All CI jobs: sync-forks, mirror-chain, sync-template, ota-*, sync-to-github |

## Required secrets (GitLab CI variables)

| Variable | Scope | Purpose |
|---|---|---|
| `GITLAB_TOKEN` | All jobs | GitLab PAT with `api` + `write_repository` scopes |
| `GH_TOKEN` | `sync-to-github` only | GitHub PAT with `repo` read/write scope |

## Environment variables

All scripts are plug-and-play via env vars — no hardcoded namespaces:

| Variable | Default | Purpose |
|---|---|---|
| `GITLAB_TOKEN` | — | GitLab PAT (required) |
| `GITLAB_URL` | `https://gitlab.com` | GitLab instance URL |
| `GITLAB_NAMESPACE` | `openos-project` | Primary namespace |
| `GITLAB_OWNER` | — | Namespace/group owning the forks to sync |
| `GITLAB_SOURCE_NS` | — | Source namespace for mirror chain |
| `GITLAB_DOWNSTREAM` | — | Space-separated downstream namespaces |
| `GH_TOKEN` | — | GitHub PAT (cross-variant sync only) |
| `GITHUB_REPO` | `Interested-Deving-1896/fork-sync-all` | GitHub variant repo |
| `GITLAB_PROJECT` | `openos-project/fork-sync-all-gitlab` | This repo's path |

## Cross-variant sync

Shared files are kept in sync between the two variants automatically:

### What syncs

| File | Strategy |
|---|---|
| `config/ota-registry.yml` / `config/ota-registry-gitlab.yml` | Union merge — entries from both sides combined, deduped by `repo` field |
| `config/ota-blocklist.yml` / `config/ota-blocklist-gitlab.yml` | Union merge — org/namespace lists combined, deduped |
| `.ota/schema.yml` | GitHub wins — GitLab copy overwritten from GitHub |
| `AGENTS.md` | GitHub wins |
| `CHANGELOG.md` | GitHub wins |
| `config/template-manifest.yml` | GitHub wins |

### What never syncs (host-specific)

- `scripts/` — GitHub API scripts stay on GitHub; GitLab API scripts stay on GitLab
- `.github/workflows/` — GitHub Actions stay on GitHub
- `.gitlab-ci.yml` — GitLab CI stays on GitLab
- `config/template-consumers.yml` / `config/template-consumers-gitlab.yml` — each side has its own consumer list
- `registered-imports.json` — GitHub-specific

### Trigger cadence

| Trigger | Direction | What |
|---|---|---|
| Push to main (shared file changed) | GitHub → GitLab | `sync-to-gitlab-variant.yml` |
| Push to main (shared file changed) | GitLab → GitHub | `sync-to-github` CI job |
| Hourly schedule | Both | Full reconciliation via `variant-merge.py` |

### Conflict resolution

Union-merge files: entries from both sides are combined. No entry is ever
deleted by a sync — only additions. To remove an entry, delete it explicitly
on both sides.

GitHub-wins files: the GitLab copy is always overwritten from GitHub. Do not
edit these files on the GitLab side — changes will be overwritten on the next
sync.


## Mutation safety contract

All mutation-capable scripts default to report-only/dry-run behavior. In CI, the
project-level YAML default is `DRY_RUN=true`; pipeline variables may override it
only for a deliberately authorized run. Cross-variant sync additionally requires
`APPLY_CHANGES=true`. GitLab-to-GitHub writes additionally require
`GITHUB_WRITE_ENABLED=true`. The Python reconciler defaults to dry-run and
requires `--apply`; GitHub writes also require `--allow-github-writes`.

Mirror-chain pushes are fast-forward-only and do not overwrite divergent target
refs. Fork-sync fallback pushes are fast-forward-only unless `FORCE=true`, which
uses `--force-with-lease`. A failed authoritative-source or target-state read
stops reconciliation rather than substituting empty content. New downstream
projects are created private by default until visibility inheritance is
implemented and verified.

GitHub `Interested-Deving-1896/fork-sync-all` remains the authoritative FSA
source. This GitLab variant is an execution adapter and recovery surface; its
GitHub-bound configuration changes are controlled candidate updates, not an
independent source of FSA implementation truth.

## gitlab-enhanced integration

`fork-sync-all-gitlab` is the script layer that `gitlab-enhanced` (Go CLI)
wraps and will eventually absorb. The migration path:

### Stage A — current (scripts as subprocesses)
`gitlab-enhanced` calls `fork-sync-all-gitlab` scripts via `exec.Command`.
Each subcommand maps to a script:

| `gitlab-enhanced` command | Script |
|---|---|
| `gitlab-enhanced fork sync` | `scripts/sync-all-forks-gitlab.sh` |
| `gitlab-enhanced mirror status` | `scripts/mirror-chain-gitlab.sh --dry-run` |
| `gitlab-enhanced mirror push` | `scripts/mirror-chain-gitlab.sh` |
| `gitlab-enhanced ota deliver` | `scripts/ota-deliver-gitlab.sh` |
| `gitlab-enhanced ota discover` | `scripts/ota-discover-gitlab.sh` |
| `gitlab-enhanced template sync` | `scripts/sync-template-gitlab.sh` |
| `gitlab-enhanced variant sync` | `scripts/sync-variant-gitlab-to-github.sh` |

### Stage B — native Go (future)
Shell scripts are rewritten as Go packages inside `gitlab-enhanced`:
- `internal/forksync/` — fork sync logic
- `internal/mirror/` — mirror chain management
- `internal/ota/` — OTA delivery + discovery
- `internal/template/` — template propagation
- `internal/variant/` — cross-variant sync (calls `variant-merge.py` or reimplements in Go)

### Stage C — Go module (end state)
`fork-sync-all-gitlab` ships as a Go module (`go.mod`) that `gitlab-enhanced`
imports as a library. The shell scripts are retired.

## OTA system

Identical to the GitHub variant — see `.ota/schema.yml` for config field
reference. The only differences:

- Opt-in: run the `ota-opt-in` CI job manually (not a workflow_dispatch)
- Delivery: MRs (not PRs) are opened against opted-in projects
- Registry: `config/ota-registry-gitlab.yml` (union-merged with GitHub side)

## Adding a new GitLab consumer

1. Add an entry to `config/template-consumers-gitlab.yml`
2. Run `sync-template` CI job manually or wait for the next push trigger
3. If the consumer should receive OTA updates, they run the `ota-opt-in` job

## Running scripts locally

```bash
export GITLAB_TOKEN=glpat-...
export GITLAB_OWNER=openos-project

# Sync all forks
bash scripts/sync-all-forks-gitlab.sh

# Dry-run mirror chain
DRY_RUN=true GITLAB_SOURCE_NS=openos-project bash scripts/mirror-chain-gitlab.sh

# Cross-variant sync (requires both tokens)
export GH_TOKEN=ghp_...
bash scripts/sync-variant-gitlab-to-github.sh
```
