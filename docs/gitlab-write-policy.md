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

These are explicit runtime gates, not authorization to perform live operations. CI variables must be scoped and protected by the project administrator. No credentials, project settings, schedules, or live provider state are changed by this policy patch.
