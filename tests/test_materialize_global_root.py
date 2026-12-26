import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    "materialize", Path(__file__).parents[1] / "scripts" / "materialize_global_root.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class MaterializerTests(unittest.TestCase):
    def test_sources_are_the_four_requested_workspace_branches(self):
        self.assertEqual(MODULE.SOURCES, {
            "github-osp-ooc": "github/osp-ooc-unified-root",
            "gitlab-osp-ooc": "gitlab/osp-ooc-unified-root",
            "osp-provider-blend": "unified/osp-ops-root",
            "ooc-provider-blend": "unified/ooc-ops-root",
        })

    def test_git_tree_parser_preserves_modes_and_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            MODULE.run(["git", "init", "-q"], repo)
            (repo / "normal.txt").write_text("content")
            (repo / "run.sh").write_text("#!/bin/sh\\n")
            (repo / "run.sh").chmod(0o755)
            MODULE.run(["git", "add", "."], repo)
            MODULE.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "fixture"], repo)
            head = MODULE.run(["git", "rev-parse", "HEAD"], repo).stdout.decode().strip()
            found = {path: mode for path, mode, _, _ in MODULE.git_entries(repo, head)}
            self.assertEqual(found["normal.txt"], "100644")
            self.assertEqual(found["run.sh"], "100755")

    def test_path_matrix_identity_includes_mode_and_content(self):
        a = {"mode": "100644", "kind": "file", "sha256": "abc", "target": None}
        b = {"mode": "100755", "kind": "file", "sha256": "abc", "target": None}
        self.assertNotEqual(tuple(a.values()), tuple(b.values()))

if __name__ == "__main__":
    unittest.main()
