#!/usr/bin/env python3
"""Static regression checks for the GitLab adapter's mutation safety contract."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SafetyContractTests(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_mutating_shell_scripts_default_to_dry_run(self):
        for path in (
            "scripts/sync-all-forks-gitlab.sh",
            "scripts/mirror-chain-gitlab.sh",
            "scripts/sync-variant-github-to-gitlab.sh",
            "scripts/sync-variant-gitlab-to-github.sh",
            "scripts/sync-template-gitlab.sh",
            "scripts/ota-deliver-gitlab.sh",
            "scripts/ota-discover-gitlab.sh",
        ):
            with self.subTest(path=path):
                self.assertIn('DRY_RUN="${DRY_RUN:-true}"', self.read(path))

    def test_mirror_push_is_not_force(self):
        script = self.read("scripts/mirror-chain-gitlab.sh")
        self.assertIn('git push --quiet "$auth_target"', script)
        self.assertNotIn('git push --quiet --force "$auth_target"', script)

    def test_fork_fallback_is_guarded_and_lease_protected(self):
        script = self.read("scripts/sync-all-forks-gitlab.sh")
        self.assertIn('fallback: dry-run; no push performed', script)
        self.assertIn('--force-with-lease', script)
        self.assertIn('git push --quiet origin', script)
        self.assertNotIn('git push --quiet --force origin', script)

    def test_cross_variant_wrappers_do_not_use_nonempty_string_test(self):
        for path in (
            "scripts/sync-variant-github-to-gitlab.sh",
            "scripts/sync-variant-gitlab-to-github.sh",
        ):
            with self.subTest(path=path):
                script = self.read(path)
                self.assertNotIn('${DRY_RUN:+--dry-run}', script)
                self.assertIn('APPLY_CHANGES="${APPLY_CHANGES:-false}"', script)
                self.assertNotIn("--github-token", script)
                self.assertNotIn("--gitlab-token", script)
                self.assertNotIn("--github-token", script)
                self.assertNotIn("--gitlab-token", script)

    def test_variant_merge_fails_closed_and_requires_explicit_apply(self):
        script = self.read("scripts/variant-merge.py")
        self.assertIn('args.dry_run = not args.apply', script)
        self.assertIn('Cannot fetch authoritative GitHub source', script)
        self.assertIn('Cannot fetch GitLab target state', script)
        self.assertIn('GitHub candidate PR writes require --allow-github-writes', script)
        self.assertIn('stage_github_candidate', script)
        self.assertIn('"branch": branch', script)
        self.assertNotIn("args.github_token", script)
        self.assertNotIn("args.gitlab_token", script)
        self.assertIn('os.environ.get("GH_TOKEN")', script)
        self.assertIn('os.environ.get("GITLAB_TOKEN")', script)

    def test_ci_sync_jobs_default_to_dry_run(self):
        ci = self.read(".gitlab-ci.yml")
        self.assertIn('  DRY_RUN: "true"', ci)


if __name__ == "__main__":
    unittest.main(verbosity=2)
