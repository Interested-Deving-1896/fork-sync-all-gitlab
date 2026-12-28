import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class GitLabWritePolicyTests(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_mutation_scripts_default_to_dry_run_and_require_apply_gate(self):
        cases = [
            "scripts/sync-all-forks-gitlab.sh",
            "scripts/mirror-chain-gitlab.sh",
            "scripts/sync-template-gitlab.sh",
            "scripts/ota-discover-gitlab.sh",
        ]
        for path in cases:
            with self.subTest(path=path):
                content = self.read(path)
                self.assertIn('DRY_RUN="${DRY_RUN:-true}"', content)
                self.assertIn("ALLOW_LIVE_WRITES", content)

    def test_ota_discovery_initializes_default_before_authorization_check(self):
        content = self.read("scripts/ota-discover-gitlab.sh")
        initialize = content.index('DRY_RUN="${DRY_RUN:-true}"')
        authorize = content.index('if [[ "$DRY_RUN" != "true"')
        self.assertLess(initialize, authorize)

    def test_force_sync_has_separate_destructive_gate(self):
        content = self.read("scripts/sync-all-forks-gitlab.sh")
        self.assertIn('ALLOW_FORCE_SYNC:-false', content)

    def test_existing_variant_and_ota_delivery_gates_remain_default_deny(self):
        for path in [
            "scripts/sync-variant-github-to-gitlab.sh",
            "scripts/sync-variant-gitlab-to-github.sh",
        ]:
            with self.subTest(path=path):
                content = self.read(path)
                self.assertIn('DRY_RUN="${DRY_RUN:-true}"', content)
                self.assertIn("ALLOW_LIVE_WRITES", content)
        ota = self.read("scripts/ota-deliver-gitlab.sh")
        self.assertIn('DRY_RUN="${DRY_RUN:-true}"', ota)
        self.assertIn("ALLOW_OTA_DELIVERY", ota)

    def test_gitlab_ci_jobs_default_to_dry_run(self):
        ci = self.read(".gitlab-ci.yml")
        self.assertNotIn('DRY_RUN: "${DRY_RUN:-false}"', ci)
        self.assertGreaterEqual(ci.count('DRY_RUN: "true"'), 6)
        self.assertIn("ALLOW_OTA_OPT_IN", ci)

    def test_no_target_namespace_is_assumed(self):
        ci = self.read(".gitlab-ci.yml")
        self.assertIn('GITLAB_NAMESPACE: ""', ci)
        self.assertIn('GITLAB_OWNER: ""', ci)
        self.assertIn('GITLAB_PROJECT: ""', ci)


if __name__ == "__main__":
    unittest.main()
