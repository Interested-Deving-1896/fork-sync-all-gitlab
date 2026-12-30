import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORT = ROOT / "osp-ooc-root"
MANIFEST = IMPORT / "INTEGRATION-MANIFEST.json"


class StagedUnionContractTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    def test_manifest_pins_exact_four_sources(self):
        expected = {
            "github/osp-ooc-unified-root",
            "gitlab/osp-ooc-unified-root",
            "unified/osp-ops-root",
            "unified/ooc-ops-root",
        }
        self.assertEqual({source["ref"] for source in self.manifest["sources"]}, expected)
        self.assertTrue(all(len(source["commit"]) == 40 for source in self.manifest["sources"]))

    def test_manifest_records_hardened_root_and_historical_import(self):
        safety = self.manifest["safety"]
        self.assertEqual(self.manifest["status"], "staged_noncanonical_inert_import")
        self.assertEqual(self.manifest["result"]["imported_path_count"], 22)
        self.assertEqual(self.manifest["result"]["conflicting_paths"], 0)
        self.assertEqual(self.manifest["result"]["gitlinks"], 0)
        self.assertEqual(self.manifest["result"]["lfs_pointer_files"], 0)
        self.assertTrue(safety["imported_copy_is_nested"])
        self.assertFalse(safety["root_gitlab_ci_matches_imported_snapshot"])
        self.assertTrue(safety["root_gitlab_ci_default_deny_hardened"])
        self.assertTrue(safety["nested_import_remains_historical_snapshot"])
        self.assertFalse(safety["gitlab_pipeline_activation_on_external_projects_verified"])
        self.assertTrue(safety["no_provider_writes_performed"])
        self.assertTrue(safety["no_live_sync_or_ota_delivery_performed"])

    def test_root_pipeline_is_default_deny_and_nested_snapshot_is_unchanged(self):
        imported_pipeline = IMPORT / ".gitlab-ci.yml"
        repository_pipeline = ROOT / ".gitlab-ci.yml"
        self.assertTrue(imported_pipeline.is_file())
        self.assertTrue(repository_pipeline.is_file())
        self.assertNotEqual(imported_pipeline.read_bytes(), repository_pipeline.read_bytes())
        pipeline = repository_pipeline.read_text(encoding="utf-8")
        self.assertIn('CI_PIPELINE_SOURCE == "schedule"', pipeline)
        self.assertIn('CI_PIPELINE_SOURCE == "web"', pipeline)
        self.assertIn("scripts/ota-deliver-gitlab.sh", pipeline)
        self.assertNotIn('DRY_RUN: "${DRY_RUN:-false}"', pipeline)
        self.assertGreaterEqual(pipeline.count('DRY_RUN: "true"'), 6)
        self.assertIn('GITLAB_NAMESPACE: ""', pipeline)
        self.assertIn('GITLAB_OWNER: ""', pipeline)
        self.assertIn('GITLAB_PROJECT: ""', pipeline)
        self.assertTrue((IMPORT / "scripts").is_dir())
        self.assertTrue((ROOT / "scripts").is_dir())

    def test_all_imported_payload_paths_are_nested(self):
        excluded = {IMPORT / "README.md", MANIFEST}
        payload_files = [path for path in IMPORT.rglob("*") if path.is_file() and path not in excluded]
        self.assertEqual(len(payload_files), 22)
        self.assertTrue(all(path.is_relative_to(IMPORT) for path in payload_files))


if __name__ == "__main__":
    unittest.main()
