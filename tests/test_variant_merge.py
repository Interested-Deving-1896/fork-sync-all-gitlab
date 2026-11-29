#!/usr/bin/env python3
"""Fixture and mocked-API tests for the cross-variant reconciler."""
import importlib.util
import json
import urllib.error
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("variant_merge", ROOT / "scripts" / "variant-merge.py")
VM = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VM)


class YamlMergeTests(unittest.TestCase):
    def test_empty_documents_are_valid_and_deterministic(self):
        result = VM.merge_ota_registry("", "")
        self.assertEqual(VM.yaml.safe_load(result), {"opted_in": []})

    def test_comments_and_quoted_scalars_are_parsed(self):
        left = '# registry header\nopted_in:\n  - repo: "Owner/One"\n    host: "github"\n'
        right = '# gitlab header\nopted_in:\n  - repo: "Owner/Two"\n    host: "gitlab"\n'
        parsed = VM.yaml.safe_load(VM.merge_ota_registry(left, right))
        self.assertEqual([x["repo"] for x in parsed["opted_in"]], ["Owner/One", "Owner/Two"])

    def test_nested_unknown_entry_fields_are_preserved(self):
        left = 'opted_in:\n  - repo: owner/one\n    metadata:\n      channel: stable\n      flags: [a, b]\n'
        parsed = VM.yaml.safe_load(VM.merge_ota_registry(left, "opted_in: []\n"))
        self.assertEqual(parsed["opted_in"][0]["metadata"]["channel"], "stable")
        self.assertEqual(parsed["opted_in"][0]["metadata"]["flags"], ["a", "b"])

    def test_duplicate_repo_entries_merge_non_conflicting_fields(self):
        left = 'opted_in:\n  - repo: owner/one\n    host: github\n'
        right = 'opted_in:\n  - repo: OWNER/ONE\n    pinned_sha: abc1234\n'
        parsed = VM.yaml.safe_load(VM.merge_ota_registry(left, right))
        self.assertEqual(len(parsed["opted_in"]), 1)
        self.assertEqual(parsed["opted_in"][0]["host"], "github")
        self.assertEqual(parsed["opted_in"][0]["pinned_sha"], "abc1234")

    def test_conflicting_duplicate_fields_require_manual_review(self):
        left = 'opted_in:\n  - repo: owner/one\n    pinned_sha: aaaaaaa\n'
        right = 'opted_in:\n  - repo: owner/one\n    pinned_sha: bbbbbbb\n'
        with self.assertRaisesRegex(VM.MergeError, "manual review"):
            VM.merge_ota_registry(left, right)

    def test_blocklist_union_preserves_unknown_fields(self):
        left = 'github_orgs: [org-a]\ngitlab_namespaces: [group-a]\nexcluded_profiles: [full]\nreconcile_eligible_profiles: [mirror]\n'
        right = 'github_orgs: [org-b]\ngitlab_namespaces: [group-b]\nexcluded_profiles: [infra-core]\n'
        parsed = VM.yaml.safe_load(VM.merge_ota_blocklist(left, right))
        self.assertEqual(parsed["github_orgs"], ["org-a", "org-b"])
        self.assertEqual(parsed["gitlab_namespaces"], ["group-a", "group-b"])
        self.assertEqual(parsed["excluded_profiles"], ["full", "infra-core"])
        self.assertEqual(parsed["reconcile_eligible_profiles"], ["mirror"])

    def test_conflicting_unknown_fields_are_not_silently_dropped(self):
        left = 'policy_extension: {mode: strict}\n'
        right = 'policy_extension: {mode: permissive}\n'
        with self.assertRaisesRegex(VM.MergeError, "conflicting unknown root field"):
            VM.merge_ota_blocklist(left, right)

    def test_invalid_yaml_fails_closed(self):
        with self.assertRaisesRegex(VM.MergeError, "invalid YAML"):
            VM.merge_ota_registry("opted_in: [\n", "opted_in: []\n")

    def test_wrong_root_type_fails_closed(self):
        with self.assertRaisesRegex(VM.MergeError, "root"):
            VM.merge_ota_registry("- not-a-mapping\n", "opted_in: []\n")


class ProviderFailureTests(unittest.TestCase):
    def test_gitlab_404_means_absent_but_auth_failure_propagates(self):
        not_found = urllib.error.HTTPError("url", 404, "not found", {}, None)
        with mock.patch.object(VM, "gl_get", side_effect=not_found):
            self.assertEqual(VM.fetch_gitlab_file("t", "https://gitlab.com", 1, "a.yml", "main"), ("", False, None))
        unauthorized = urllib.error.HTTPError("url", 401, "unauthorized", {}, None)
        with mock.patch.object(VM, "gl_get", side_effect=unauthorized):
            with self.assertRaises(urllib.error.HTTPError):
                VM.fetch_gitlab_file("t", "https://gitlab.com", 1, "a.yml", "main")

    def test_github_fetch_failure_is_not_converted_to_empty_content(self):
        missing = urllib.error.HTTPError("url", 404, "not found", {}, None)
        with mock.patch.object(VM, "gh_get", side_effect=missing):
            with self.assertRaises(urllib.error.HTTPError):
                VM.fetch_github_file("t", "owner/repo", "missing.yml")


class CandidatePullRequestTests(unittest.TestCase):
    def setup_candidate(self, existing_branch=False, existing_pr=None):
        branch_ref = {"object": {"sha": "branch-sha"}}
        responses = [
            {"default_branch": "main"},
            {"object": {"sha": "base-sha"}},
            branch_ref if existing_branch else urllib.error.HTTPError("url", 404, "missing", {}, None),
            existing_pr if existing_pr is not None else [],
        ]
        return responses

    def test_candidate_writes_are_pinned_to_candidate_branch_and_open_draft_pr(self):
        responses = self.setup_candidate()
        with (
            mock.patch.object(VM, "gh_get", side_effect=responses),
            mock.patch.object(VM, "gh_post", side_effect=[{}, {"html_url": "https://github.com/o/r/pull/9", "number": 9}]) as post,
            mock.patch.object(VM, "gh_put") as put,
            mock.patch.object(VM, "fetch_github_file", return_value=("old", "blob-sha")),
        ):
            result = VM.stage_github_candidate(
                "token", "owner/repo", {"config/a.yml": "new"},
                "group/project", 42, "main", "a" * 40,
            )
        self.assertEqual(result["status"], "created_draft_pr")
        self.assertTrue(put.call_args.args[2]["branch"].startswith("fsa/gitlab-candidate/"))
        self.assertNotEqual(put.call_args.args[2]["branch"], "main")
        self.assertEqual(post.call_args.args[1], "repos/owner/repo/pulls")
        self.assertTrue(post.call_args.args[2]["draft"])
        body = post.call_args.args[2]["body"]
        for marker in ("source_project_id=42", "source_sha=", "target_base_sha=base-sha", "tree_digest=", "policy_version=variant-merge-policy-v1", "pipeline_id="):
            self.assertIn(marker, body)

    def test_identical_existing_open_candidate_is_reused_without_duplicate_pr(self):
        responses = self.setup_candidate(
            existing_branch=True,
            existing_pr=[{"state": "open", "html_url": "https://github.com/o/r/pull/9", "number": 9}],
        )
        with (
            mock.patch.object(VM, "gh_get", side_effect=responses),
            mock.patch.object(VM, "gh_post") as post,
            mock.patch.object(VM, "gh_put") as put,
            mock.patch.object(VM, "fetch_github_file", return_value=("same", "blob-sha")),
        ):
            result = VM.stage_github_candidate(
                "token", "owner/repo", {"config/a.yml": "same"},
                "group/project", 42, "main", "a" * 40,
            )
        self.assertEqual(result["status"], "existing_open_pr")
        post.assert_not_called()
        put.assert_not_called()

    def test_stale_sha_conflict_stops_before_pr_creation(self):
        responses = self.setup_candidate()
        conflict = urllib.error.HTTPError("url", 409, "sha conflict", {}, None)
        with (
            mock.patch.object(VM, "gh_get", side_effect=responses),
            mock.patch.object(VM, "gh_post", return_value={}) as post,
            mock.patch.object(VM, "gh_put", side_effect=conflict),
            mock.patch.object(VM, "fetch_github_file", return_value=("old", "stale-blob")),
        ):
            with self.assertRaises(urllib.error.HTTPError):
                VM.stage_github_candidate(
                    "token", "owner/repo", {"config/a.yml": "new"},
                    "group/project", 42, "main", "a" * 40,
                )
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[1], "repos/owner/repo/git/refs")

    def test_closed_candidate_pr_is_not_reopened_automatically(self):
        responses = self.setup_candidate(
            existing_branch=True,
            existing_pr=[{"state": "closed", "number": 9}],
        )
        with (
            mock.patch.object(VM, "gh_get", side_effect=responses),
            mock.patch.object(VM, "gh_post") as post,
            mock.patch.object(VM, "gh_put"),
            mock.patch.object(VM, "fetch_github_file", return_value=("same", "blob-sha")),
        ):
            with self.assertRaisesRegex(VM.MergeError, "manual review"):
                VM.stage_github_candidate(
                    "token", "owner/repo", {"config/a.yml": "same"},
                    "group/project", 42, "main", "a" * 40,
                )
        post.assert_not_called()


    def test_network_failure_is_not_treated_as_missing_gitlab_file(self):
        network_error = urllib.error.URLError("network unavailable")
        with mock.patch.object(VM, "gl_get", side_effect=network_error):
            with self.assertRaises(urllib.error.URLError):
                VM.fetch_gitlab_file("t", "https://gitlab.com", 1, "a.yml", "main")


class PartialWriteTests(unittest.TestCase):
    def test_partial_candidate_write_does_not_create_pr(self):
        responses = CandidatePullRequestTests().setup_candidate()
        server_error = urllib.error.HTTPError("url", 500, "server error", {}, None)
        with (
            mock.patch.object(VM, "gh_get", side_effect=responses),
            mock.patch.object(VM, "gh_post", return_value={}) as post,
            mock.patch.object(VM, "gh_put", side_effect=[None, server_error]),
            mock.patch.object(VM, "fetch_github_file", side_effect=[("old-a", "blob-a"), ("old-b", "blob-b")]),
        ):
            with self.assertRaises(urllib.error.HTTPError):
                VM.stage_github_candidate(
                    "token", "owner/repo",
                    {"config/a.yml": "new-a", "config/b.yml": "new-b"},
                    "group/project", 42, "main", "a" * 40,
                )
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[1], "repos/owner/repo/git/refs")


if __name__ == "__main__":

    unittest.main(verbosity=2)
