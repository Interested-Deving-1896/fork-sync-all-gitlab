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
            (repo / "run.sh").write_text("#!/bin/sh\n")
            (repo / "run.sh").chmod(0o755)
            MODULE.run(["git", "add", "."], repo)
            MODULE.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "fixture"], repo)
            head = MODULE.run(["git", "rev-parse", "HEAD"], repo).stdout.decode().strip()
            found = {path: mode for path, mode, _, _ in MODULE.git_entries(repo, head)}
            self.assertEqual(found["normal.txt"], "100644")
            self.assertEqual(found["run.sh"], "100755")

    def test_git_blob_content_verification_accepts_exact_bytes_and_rejects_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            MODULE.run(["git", "init", "-q"], repo)
            source = repo / "source.txt"
            source.write_bytes(b"original bytes\\n")
            MODULE.run(["git", "add", "source.txt"], repo)
            MODULE.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "fixture"], repo)
            oid = MODULE.run(["git", "rev-parse", "HEAD:source.txt"], repo).stdout.decode().strip()
            MODULE.verify_blob_content(repo, oid, b"original bytes\\n")
            with self.assertRaises(RuntimeError):
                MODULE.verify_blob_content(repo, oid, b"tampered bytes\\n")

    def test_path_matrix_compares_file_bytes_and_modes_not_blob_ids(self):
        sources = [
            {"source_id": "a", "branch": "a", "entries": [
                {"path": "tool.sh", "mode": "100644", "kind": "file",
                 "git_object_id": "blob-a", "sha256": "same-bytes"}]},
            {"source_id": "b", "branch": "b", "entries": [
                {"path": "tool.sh", "mode": "100755", "kind": "file",
                 "git_object_id": "blob-b", "sha256": "same-bytes"}]},
        ]
        matrix, conflicts = MODULE.build_path_matrix(sources)
        self.assertEqual(len(matrix), 1)
        self.assertEqual(matrix[0]["classification"], "divergent")
        self.assertEqual(len(conflicts), 1)

    def test_path_matrix_detects_gitlink_commit_divergence(self):
        sources = [
            {"source_id": "a", "branch": "a", "entries": [
                {"path": "vendor/lib", "mode": "160000", "kind": "gitlink",
                 "git_object_id": "commit-a"}]},
            {"source_id": "b", "branch": "b", "entries": [
                {"path": "vendor/lib", "mode": "160000", "kind": "gitlink",
                 "git_object_id": "commit-b"}]},
        ]
        matrix, conflicts = MODULE.build_path_matrix(sources)
        self.assertEqual(matrix[0]["classification"], "divergent")
        self.assertEqual(matrix[0]["variants"][0]["kind"], "gitlink")
        self.assertEqual(len(conflicts), 1)

    def test_identical_gitlink_commits_are_not_reported_as_conflicts(self):
        sources = [
            {"source_id": "a", "branch": "a", "entries": [
                {"path": "vendor/lib", "mode": "160000", "kind": "gitlink",
                 "git_object_id": "same-commit"}]},
            {"source_id": "b", "branch": "b", "entries": [
                {"path": "vendor/lib", "mode": "160000", "kind": "gitlink",
                 "git_object_id": "same-commit"}]},
        ]
        matrix, conflicts = MODULE.build_path_matrix(sources)
        self.assertEqual(matrix[0]["classification"], "identical-by-bytes-and-mode")
        self.assertEqual(conflicts, [])

if __name__ == "__main__":
    unittest.main()
