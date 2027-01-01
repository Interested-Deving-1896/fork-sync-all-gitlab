import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_HEADS = {
    "github/osp-ooc-unified-root": "e98569971432ae1ca590a5df8487399ccd77b9df",
    "gitlab/osp-ooc-unified-root": "de310d712985445c45d5a093d8ee1262de07830e",
    "unified/osp-ops-root": "ac7b09c8891435879c85fd4d6b756cdc70616cbd",
    "unified/ooc-ops-root": "a1f77e3d16d3df947c57949a7e2d105ad58c8527",
}


class OfflineRemediationContractTests(unittest.TestCase):
    def load(self, path):
        return json.loads((ROOT / path).read_text(encoding="utf-8"))

    def test_integration_manifest_records_exact_materialized_heads(self):
        manifest = self.load("integration/global-unified-root.json")
        self.assertEqual(manifest["status"], "materialized_snapshot_captured_pending_independent_review")
        self.assertEqual({x["branch"]: x["head_commit"] for x in manifest["inputs"]}, EXPECTED_HEADS)
        self.assertTrue(all(x["content_materialized"] for x in manifest["inputs"]))
        self.assertFalse(manifest["gates"]["full_source_materialization"])
        self.assertTrue(manifest["gates"]["automated_validation"])
        self.assertFalse(manifest["gates"]["independent_review"])
        self.assertFalse(manifest["gates"]["merge_authorized"])
        self.assertFalse(manifest["gates"]["live_sync_authorized"])

    def test_materialization_evidence_is_bounded_and_explicit(self):
        report = self.load("materialized/validation-report.json")
        self.assertEqual(report["path_count"], 22)
        self.assertEqual(report["conflict_count"], 0)
        self.assertFalse(report["lfs_objects_downloaded"])
        heads = self.load("materialized/resolved-source-heads.json")
        self.assertEqual(heads["status"], "four_requested_branch_trees_materialized")
        self.assertEqual(len(heads["sources"]), 4)
        manifest = self.load("integration/global-unified-root.json")
        self.assertIn("not a live GitLab", manifest["materialization_status"])

    def test_write_policy_does_not_claim_to_implement_global_authorization(self):
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        self.assertIn("are **not** an #1011 authorization decision", policy)
        self.assertIn("every mutation-capable path", policy)
        self.assertIn("deny by default", policy)

    def test_refreshed_mutation_paths_are_recorded_as_blocked(self):
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        mirror = (ROOT / "scripts/mirror-chain-gitlab.sh").read_text(encoding="utf-8")
        forks = (ROOT / "scripts/sync-all-forks-gitlab.sh").read_text(encoding="utf-8")
        variant = (ROOT / "scripts/variant-merge.py").read_text(encoding="utf-8")
        ota_delivery = (ROOT / "scripts/ota-deliver-gitlab.sh").read_text(encoding="utf-8")
        ota_discovery = (ROOT / "scripts/ota-discover-gitlab.sh").read_text(encoding="utf-8")
        api_helper = (ROOT / "scripts/gl-api.sh").read_text(encoding="utf-8")

        self.assertIn("all of these writer paths remain blocked for live use", policy)
        self.assertIn("git push --quiet --force", mirror)
        self.assertIn("refs/heads/*:refs/heads/*", mirror)
        self.assertIn("upstream/${branch}:refs/heads/${branch}", forks)
        self.assertIn("--allow-live-writes", variant)
        self.assertIn('ota_branch="ota/${OTA_VERSION}"', ota_delivery)
        self.assertIn('gl_api POST "projects/${source_id_self}/merge_requests"', ota_discovery)
        self.assertIn(': "${GITLAB_TOKEN:?GITLAB_TOKEN is required}"', api_helper)


    def test_workflow_and_ci_write_paths_are_explicitly_blocked(self):
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        self.assertIn("contents: write", policy)
        self.assertIn("Pipeline, project, group, or instance variable precedence", policy)
        self.assertIn("does not verify that this origin matches", policy)
        self.assertIn("not a read-only opt-in preview", policy)



    def test_cross_variant_ci_writer_is_explicitly_blocked(self):
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        ci = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        wrapper = (ROOT / "scripts/sync-variant-gitlab-to-github.sh").read_text(encoding="utf-8")
        self.assertIn("sync-to-github", policy)
        self.assertIn("GH_TOKEN", policy)
        self.assertIn("default branch", policy)
        self.assertIn('DRY_RUN: "true"', ci)
        self.assertIn('ALLOW_LIVE_WRITES:-false', wrapper)
        self.assertIn("--allow-live-writes", wrapper)



    def test_policy_workflow_is_read_only_and_action_pins_are_visible(self):
        workflow = (ROOT / ".github/workflows/adapter-policy-tests.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("actions/checkout@v4", workflow)
        self.assertIn("actions/setup-python@v5", workflow)
        self.assertNotIn("pull_request_target:", workflow)
        self.assertNotIn("contents: write", workflow)



    def test_staged_union_workflow_is_read_only_and_boundedness_gap_is_documented(self):
        workflow = (ROOT / ".github/workflows/staged-union-validation.yml").read_text(encoding="utf-8")
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        self.assertIn("pull_request:", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("actions/checkout@v4", workflow)
        self.assertIn("actions/setup-python@v5", workflow)
        self.assertNotIn("pull_request_target:", workflow)
        self.assertIn("Staged-union validation workflow", policy)
        self.assertIn("no explicit", policy)


    def test_template_propagation_uses_manifest_and_recursive_exclusions(self):
        script = (ROOT / "scripts/sync-template-gitlab.sh").read_text(encoding="utf-8")
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        self.assertIn('MANIFEST_FILE="${MANIFEST_FILE:-config/template-manifest.yml}"', script)
        self.assertIn('find . -type f', script)
        self.assertIn('case "$path" in', script)
        self.assertIn('  failed=0;', script)
        self.assertIn("Manifest is descriptive, not enforced", policy)
        self.assertIn("Recursive exclusions do not work as written", policy)
        self.assertIn("Failure accounting is misleading", policy)

    def test_gitlab_api_origin_is_validated_before_token_use(self):
        helper = (ROOT / "scripts/gl-api.sh").read_text(encoding="utf-8")
        policy = (ROOT / "docs/gitlab-write-policy.md").read_text(encoding="utf-8")
        self.assertIn('GITLAB_URL="${GITLAB_URL:-https://gitlab.com}"', helper)
        self.assertIn('"PRIVATE-TOKEN: ${GITLAB_TOKEN}"', helper)
        self.assertIn("API token destination is configurable", policy)
        self.assertIn("HTTPS origin allowlist", policy)
        self.assertIn("No template sync or API request was executed", policy)

if __name__ == "__main__":
    unittest.main()