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

    def test_manifest_declares_noncanonical_inert_import(self):
        self.assertEqual(self.manifest["status"], "staged_noncanonical_inert_import")
        self.assertEqual(self.manifest["result"]["imported_path_count"], 22)
        self.assertEqual(self.manifest["result"]["conflicting_paths"], 0)
        self.assertEqual(self.manifest["result"]["gitlinks"], 0)
        self.assertEqual(self.manifest["result"]["lfs_pointer_files"], 0)
        self.assertTrue(self.manifest["safety"]["provider_workflows_and_scripts_are_nested_and_not_activated"])
        self.assertTrue(self.manifest["safety"]["no_provider_writes_performed"])
        self.assertTrue(self.manifest["safety"]["no_live_sync_or_ota_delivery_performed"])

    def test_provider_automation_remains_outside_repository_root(self):
        self.assertTrue((IMPORT / ".gitlab-ci.yml").is_file())
        self.assertFalse((ROOT / ".gitlab-ci.yml").exists())
        self.assertFalse((ROOT / "scripts").exists())
        self.assertTrue((IMPORT / "scripts").is_dir())

    def test_nested_gitlab_pipeline_is_treated_as_inert_import(self):
        pipeline = (IMPORT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        # The imported file contains schedules/manual jobs and legacy write-capable
        # invocations. Its safety here depends on remaining nested, not on being
        # safe to activate as a root-level GitLab pipeline.
        self.assertIn('CI_PIPELINE_SOURCE == "schedule"', pipeline)
        self.assertIn('CI_PIPELINE_SOURCE == "web"', pipeline)
        self.assertIn("scripts/ota-deliver-gitlab.sh", pipeline)
        self.assertFalse((ROOT / ".gitlab-ci.yml").exists())

    def test_all_imported_payload_paths_are_nested(self):
        payload_files = [
            path for path in IMPORT.rglob("*")
            if path.is_file() and path.name not in {"README.md", "INTEGRATION-MANIFEST.json"}
        ]
        self.assertEqual(len(payload_files), 22)
        self.assertTrue(all(path.is_relative_to(IMPORT) for path in payload_files))


if __name__ == "__main__":
    unittest.main()
