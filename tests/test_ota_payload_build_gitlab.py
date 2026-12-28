#!/usr/bin/env python3
"""Offline integration tests for the GitLab OTA payload builder."""
import base64
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ota-payload-build-gitlab.py"
SPEC = importlib.util.spec_from_file_location("ota_payload_builder", SCRIPT)
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


class GitLabOtaBuilderTests(unittest.TestCase):
    def make_repo(self, root: Path, name: str, files: dict[str, str]) -> Path:
        repo = root / name
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "test@example.invalid")
        git(repo, "config", "user.name", "Offline Test")
        for rel, content in files.items():
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "fixture")
        return repo

    def run_builder(self, target: Path, upstream: Path | None, payload: Path,
                    manifest: Path) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env.pop("GIT_CONFIG_COUNT", None)
        command = [sys.executable, str(SCRIPT), "--full",
                   "--target-url", str(target),
                   "--payload-dir", str(payload), "--manifest-file", str(manifest)]
        if upstream is not None:
            command.extend(["--upstream-url", str(upstream)])
        return subprocess.run(command, env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_payload_contains_differences_and_changed_list_in_preview_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = self.make_repo(root, "target", {
                ".ota/config.yml": "upstream_override: owner/source\nexclude_paths:\n  - local/**\n",
                "README.md": "old\n",
                "local/settings.yml": "consumer-owned\n",
            })
            upstream = self.make_repo(root, "upstream", {
                "README.md": "new\n",
                "local/settings.yml": "upstream-value\n",
                ".ota/version": "private\n",
                "scripts/update.sh": "echo updated\n",
            })
            manifest = root / "manifest.yml"
            manifest.write_text("profiles:\n  default:\n    include:\n      - .github/workflows/managed.yml\n")
            payload = root / "payload"
            result = self.run_builder(target, upstream, payload, manifest)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((payload / "README.md").read_text(), "new\n")
            self.assertEqual((payload / "scripts/update.sh").read_text(), "echo updated\n")
            self.assertFalse((payload / "local/settings.yml").exists())
            self.assertFalse((payload / ".ota/version").exists())
            self.assertEqual((payload / ".ota-changed-files").read_text(),
                             "README.md\nscripts/update.sh\n")

    def test_template_owned_workflow_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = self.make_repo(root, "target", {
                ".ota/config.yml": "upstream_override: owner/source\n",
            })
            upstream = self.make_repo(root, "upstream", {
                ".github/workflows/managed.yml": "name: managed\n",
                ".github/workflows/custom.yml": "name: custom\n",
            })
            manifest = root / "manifest.yml"
            manifest.write_text("include:\n  - .github/workflows/managed.yml\n")
            payload = root / "payload"
            result = self.run_builder(target, upstream, payload, manifest)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((payload / ".github/workflows/managed.yml").exists())
            self.assertTrue((payload / ".github/workflows/custom.yml").exists())

    def test_missing_template_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "template manifest not found"):
                BUILDER.workflow_ownership(Path(tmp) / "missing.yml", "")

    def test_empty_upstream_override_does_not_consume_next_yaml_key(self):
        config = "upstream_override: \"\"\npinned_sha: abc123\n"
        self.assertEqual(BUILDER.scalar(config, "upstream_override"), "")

    def test_credentials_are_scoped_to_their_provider_hosts(self):
        env = BUILDER.configure_git_auth(
            {}, "https://gitlab.example/group/project.git", "gitlab-secret", "github-secret"
        )
        keys = [env[f"GIT_CONFIG_KEY_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))]
        values = [env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))]
        self.assertIn("http.https://gitlab.example/.extraheader", keys)
        self.assertIn("http.https://github.com/.extraheader", keys)
        self.assertNotIn("http.extraheader", keys)
        decoded = [base64.b64decode(v.split("Basic ", 1)[1]).decode() for v in values]
        self.assertIn("oauth2:gitlab-secret", decoded)
        self.assertIn("x-access-token:github-secret", decoded)
        self.assertNotIn("oauth2:gitlab-secret", [
            value for key, value in zip(keys, decoded) if "github.com" in key
        ])

    def test_missing_upstream_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = self.make_repo(root, "target", {"README.md": "target\n"})
            upstream = self.make_repo(root, "upstream", {"README.md": "source\n"})
            # Remove upstream metadata from the target and do not pass an override.
            git(target, "rm", ".ota/config.yml") if (target / ".ota/config.yml").exists() else None
            manifest = root / "manifest.yml"
            manifest.write_text("")
            result = self.run_builder(target, None, root / "payload", manifest)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No upstream configured", result.stderr)


if __name__ == "__main__":
    unittest.main()
