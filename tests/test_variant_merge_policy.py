#!/usr/bin/env python3
"""Offline tests for cross-variant merge policy and write authorization."""

import importlib.util
import pathlib
import unittest

MODULE_PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "variant-merge.py"
SPEC = importlib.util.spec_from_file_location("variant_merge", MODULE_PATH)
variant_merge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(variant_merge)


class AuthorizationTests(unittest.TestCase):
    def test_dry_run_needs_no_write_authorization(self):
        variant_merge.require_write_authorization(True, False)

    def test_live_write_requires_explicit_authorization(self):
        with self.assertRaises(PermissionError):
            variant_merge.require_write_authorization(False, False)

    def test_explicit_live_write_authorization_is_accepted(self):
        variant_merge.require_write_authorization(False, True)


class UnionMergeTests(unittest.TestCase):
    def test_registry_union_deduplicates_repositories(self):
        github = 'header: preserved\nopted_in:\n  - repo: "org/a"\n    disabled: false\n'
        gitlab = 'opted_in:\n  - repo: "org/a"\n    disabled: true\n  - repo: "group/b"\n'
        merged = variant_merge.merge_ota_registry(github, gitlab)
        self.assertEqual(merged.count('repo: "org/a"'), 1)
        self.assertIn('repo: "group/b"', merged)
        self.assertTrue(merged.startswith("header: preserved"))

    def test_blocklist_union_preserves_both_provider_namespaces(self):
        github = "github_orgs:\n  - org-a\ngitlab_namespaces:\n  - group-a\n"
        gitlab = "github_orgs:\n  - org-b\ngitlab_namespaces:\n  - group-b\n"
        merged = variant_merge.merge_ota_blocklist(github, gitlab)
        self.assertIn("- org-a", merged)
        self.assertIn("- org-b", merged)
        self.assertIn("- group-a", merged)
        self.assertIn("- group-b", merged)


if __name__ == "__main__":
    unittest.main()
