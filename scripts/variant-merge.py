#!/usr/bin/env python3
"""Reconcile shared configuration between canonical GitHub FSA and its GitLab adapter.

GitHub is authoritative for implementation and policy. GitLab-originated
registry/blocklist changes are staged on a deterministic candidate branch and
opened as a draft PR; this script never writes GitLab-originated data to the
GitHub default branch.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

try:
    import yaml
except ImportError as exc:
    raise SystemExit(
        "PyYAML is required. Install dependencies with: python3 -m pip install -r requirements.txt"
    ) from exc

UNION_MERGE_FILES = {
    "config/ota-registry.yml",
    "config/ota-blocklist.yml",
}
GITHUB_WINS_FILES = {
    ".ota/schema.yml",
    "AGENTS.md",
    "CHANGELOG.md",
    "config/template-manifest.yml",
}
ALL_SHARED_FILES = UNION_MERGE_FILES | GITHUB_WINS_FILES
POLICY_VERSION = "variant-merge-policy-v1"
GITLAB_FILE_MAP = {
    "config/ota-registry.yml": "config/ota-registry-gitlab.yml",
    "config/ota-blocklist.yml": "config/ota-blocklist-gitlab.yml",
}


class MergeError(ValueError):
    """Invalid or conflicting shared configuration."""


def gh_request(token: str, path: str, method: str = "GET",
               payload: dict | None = None) -> object:
    url = f"https://api.github.com/{path.lstrip('/')}"
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


def gh_get(token: str, path: str) -> object:
    return gh_request(token, path, "GET")


def gh_post(token: str, path: str, payload: dict) -> object:
    return gh_request(token, path, "POST", payload)


def gh_put(token: str, path: str, payload: dict) -> object:
    return gh_request(token, path, "PUT", payload)


def gl_get(token: str, gitlab_url: str, path: str) -> object:
    url = f"{gitlab_url.rstrip('/')}/api/v4/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={"PRIVATE-TOKEN": token})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def gl_put_file(token: str, gitlab_url: str, project_id: int,
                file_path: str, content_b64: str, message: str,
                branch: str, exists: bool = True,
                last_commit_id: str | None = None) -> object:
    encoded_path = urllib.parse.quote(file_path, safe="")
    url = (f"{gitlab_url.rstrip('/')}/api/v4/projects/{project_id}"
           f"/repository/files/{encoded_path}")
    payload = {
        "branch": branch,
        "content": content_b64,
        "encoding": "base64",
        "commit_message": message,
    }
    if last_commit_id:
        payload["last_commit_id"] = last_commit_id
    data = json.dumps(payload).encode()
    method = "PUT" if exists else "POST"
    req = urllib.request.Request(url, data=data, method=method, headers={
        "PRIVATE-TOKEN": token,
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def fetch_github_file(token: str, repo: str, file_path: str,
                      ref: str | None = None) -> tuple[str, str]:
    encoded = urllib.parse.quote(file_path, safe="")
    query = f"?ref={urllib.parse.quote(ref, safe='')}" if ref else ""
    data = gh_get(token, f"repos/{repo}/contents/{encoded}{query}")
    if not isinstance(data, dict) or "content" not in data or "sha" not in data:
        raise MergeError(f"GitHub returned an incomplete contents response for {file_path}")
    content = base64.b64decode(data["content"], validate=False).decode("utf-8")
    return content, data["sha"]


def fetch_gitlab_file(token: str, gitlab_url: str, project_id: int,
                      file_path: str, branch: str) -> tuple[str, bool, str | None]:
    encoded = urllib.parse.quote(file_path, safe="")
    ref = urllib.parse.quote(branch, safe="")
    try:
        data = gl_get(token, gitlab_url,
                      f"projects/{project_id}/repository/files/{encoded}?ref={ref}")
        if not isinstance(data, dict) or "content" not in data:
            raise MergeError(f"GitLab returned an incomplete contents response for {file_path}")
        content = base64.b64decode(data["content"], validate=False).decode("utf-8")
        return content, True, data.get("last_commit_id")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return "", False, None
        raise


def _yaml_mapping(content: str, label: str) -> dict:
    try:
        value = yaml.safe_load(content) if content.strip() else {}
    except yaml.YAMLError as exc:
        raise MergeError(f"{label} contains invalid YAML: {exc}") from exc
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise MergeError(f"{label} must contain a YAML mapping at its root")
    return value


def _header_comments(content: str) -> str:
    lines = []
    for line in content.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            lines.append(line)
        else:
            break
    return "\n".join(lines).rstrip()


def _dump_yaml(value: dict, header: str) -> str:
    rendered = yaml.safe_dump(
        value, sort_keys=False, allow_unicode=True, default_flow_style=False
    ).rstrip()
    return (header + "\n\n" if header else "") + rendered + "\n"


def _merge_unknown_root(left: dict, right: dict, known: set[str]) -> dict:
    merged = {}
    for key in dict.fromkeys([*left.keys(), *right.keys()]):
        if key in known:
            continue
        if key in left and key in right and left[key] != right[key]:
            raise MergeError(
                f"conflicting unknown root field {key!r}; manual reconciliation required"
            )
        merged[key] = copy.deepcopy(left[key] if key in left else right[key])
    return merged


def _list_field(document: dict, key: str, label: str) -> list:
    value = document.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise MergeError(f"{label}.{key} must be a YAML list")
    return value


def merge_ota_registry(gh_content: str, gl_content: str) -> str:
    """Union registry entries by repo; merge non-conflicting fields, reject conflicts."""
    gh_doc = _yaml_mapping(gh_content, "GitHub OTA registry")
    gl_doc = _yaml_mapping(gl_content, "GitLab OTA registry")
    entries_by_repo = {}
    entries = (
        _list_field(gh_doc, "opted_in", "GitHub OTA registry")
        + _list_field(gl_doc, "opted_in", "GitLab OTA registry")
    )
    for entry in entries:
        if not isinstance(entry, dict):
            raise MergeError("opted_in entries must be YAML mappings")
        repo = entry.get("repo")
        if not isinstance(repo, str) or not repo.strip():
            raise MergeError("every opted_in entry must contain a non-empty repo string")
        key = repo.casefold()
        if key not in entries_by_repo:
            entries_by_repo[key] = copy.deepcopy(entry)
            continue
        current = entries_by_repo[key]
        for field, value in entry.items():
            if field == "repo" and str(value).casefold() == str(current["repo"]).casefold():
                continue
            if field in current and current[field] != value:
                raise MergeError(
                    f"conflicting value for repo {repo!r}, field {field!r}; manual review required"
                )
            current[field] = copy.deepcopy(value)

    result = _merge_unknown_root(gh_doc, gl_doc, {"opted_in"})
    result["opted_in"] = [entries_by_repo[key] for key in sorted(entries_by_repo)]
    return _dump_yaml(result, _header_comments(gh_content))


def merge_ota_blocklist(gh_content: str, gl_content: str) -> str:
    """Union known blocklists and preserve all non-conflicting unknown fields."""
    gh_doc = _yaml_mapping(gh_content, "GitHub OTA blocklist")
    gl_doc = _yaml_mapping(gl_content, "GitLab OTA blocklist")
    list_keys = {"github_orgs", "gitlab_namespaces", "excluded_profiles"}
    result = _merge_unknown_root(gh_doc, gl_doc, list_keys)
    for key in sorted(list_keys):
        left = _list_field(gh_doc, key, "GitHub OTA blocklist")
        right = _list_field(gl_doc, key, "GitLab OTA blocklist")
        if any(not isinstance(item, str) for item in left + right):
            raise MergeError(f"{key} entries must be strings")
        result[key] = list(dict.fromkeys(left + right))
    return _dump_yaml(result, _header_comments(gh_content))


def _branch_ref(branch: str) -> str:
    return urllib.parse.quote(f"heads/{branch}", safe="/")


def stage_github_candidate(token: str, repo: str, files: dict[str, str],
                           source_project: str, source_project_id: int,
                           source_ref: str, source_sha: str) -> dict:
    """Stage GitLab-originated changes on a deterministic branch and draft PR."""
    if not files:
        return {"status": "no_changes"}
    digest_payload = {"files": files, "source_project_id": source_project_id, "source_ref": source_ref, "source_sha": source_sha}
    digest_input = json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode()
    content_digest = hashlib.sha256(digest_input).hexdigest()
    branch = f"fsa/gitlab-candidate/variant-merge-{content_digest[:12]}"
    operation_id = hashlib.sha256(
        f"{source_project_id}:{source_ref}:{source_sha}:{content_digest}".encode()
    ).hexdigest()[:24]

    repo_info = gh_get(token, f"repos/{repo}")
    if not isinstance(repo_info, dict) or not repo_info.get("default_branch"):
        raise MergeError("cannot establish canonical GitHub default branch")
    default_branch = repo_info["default_branch"]
    base_ref = gh_get(
        token,
        f"repos/{repo}/git/ref/heads/{urllib.parse.quote(default_branch, safe='/')}",
    )
    base_sha = base_ref.get("object", {}).get("sha") if isinstance(base_ref, dict) else None
    if not base_sha:
        raise MergeError("cannot establish canonical GitHub base commit SHA")

    try:
        gh_get(token, f"repos/{repo}/git/ref/{_branch_ref(branch)}")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        try:
            gh_post(token, f"repos/{repo}/git/refs", {
                "ref": f"refs/heads/{branch}",
                "sha": base_sha,
            })
        except urllib.error.HTTPError as create_exc:
            if create_exc.code != 422:
                raise
            gh_get(token, f"repos/{repo}/git/ref/{_branch_ref(branch)}")

    commit_message = f"chore(variant-sync): stage GitLab candidate {operation_id}"
    for file_path, file_content in sorted(files.items()):
        try:
            current_content, blob_sha = fetch_github_file(
                token, repo, file_path, ref=branch
            )
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            current_content, blob_sha = "", None
        if current_content == file_content:
            continue
        payload = {
            "message": commit_message,
            "content": base64.b64encode(file_content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if blob_sha:
            payload["sha"] = blob_sha
        # Explicit branch is mandatory; default-branch writes are prohibited.
        gh_put(
            token,
            f"repos/{repo}/contents/{urllib.parse.quote(file_path, safe='')}",
            payload,
        )

    owner = repo.split("/", 1)[0]
    query = urllib.parse.urlencode({
        "state": "all",
        "head": f"{owner}:{branch}",
        "base": default_branch,
    })
    existing = gh_get(token, f"repos/{repo}/pulls?{query}")
    if not isinstance(existing, list):
        raise MergeError("GitHub returned an invalid pull-request listing")
    for pr in existing:
        if pr.get("state") == "open":
            return {
                "status": "existing_open_pr",
                "branch": branch,
                "url": pr.get("html_url"),
                "number": pr.get("number"),
                "operation_id": operation_id,
            }
        if pr.get("state") == "closed":
            raise MergeError(
                "a closed or merged PR already exists for this candidate branch; "
                "automatic reopening is blocked for manual review"
            )

    body = (
        "<!-- fsa-variant-merge:v1 "
        f"operation_id={operation_id} source_project_id={source_project_id} "
        f"source_ref={source_ref} source_sha={source_sha} target_base_sha={base_sha} "
        f"tree_digest={content_digest} policy_version={POLICY_VERSION} "
        f"pipeline_id={os.environ.get('CI_PIPELINE_ID', 'unknown')} -->\n\n"
        "This is a **candidate contribution** from the GitLab FSA adapter.\n\n"
        f"- Source project: {source_project} (ID {source_project_id})\n"
        f"- Source ref: {source_ref}\n"
        f"- Observed source commit: {source_sha}\n"
        f"- Target base commit: {base_sha}\n"
        f"- Content/tree digest: {content_digest}\n"
        f"- Policy version: {POLICY_VERSION}\n"
        f"- GitLab pipeline: {os.environ.get('CI_PIPELINE_URL') or os.environ.get('CI_PIPELINE_ID', 'unavailable')}\n"
        f"- Candidate branch: {branch}\n"
        f"- Files: {', '.join(sorted(files))}\n\n"
        "GitHub remains the canonical source of truth. This workflow does not "
        "write to the default branch, approve, or merge this PR. Review and "
        "run destination-native checks before any merge."
    )
    pr = gh_post(token, f"repos/{repo}/pulls", {
        "title": "chore(variant-sync): review GitLab registry/blocklist contribution",
        "head": branch,
        "base": default_branch,
        "body": body,
        "draft": True,
    })
    return {
        "status": "created_draft_pr",
        "branch": branch,
        "url": pr.get("html_url") if isinstance(pr, dict) else None,
        "number": pr.get("number") if isinstance(pr, dict) else None,
        "operation_id": operation_id,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge shared config between canonical GitHub FSA and its GitLab adapter"
    )
    parser.add_argument("--github-repo", default="Interested-Deving-1896/fork-sync-all")
    parser.add_argument("--gitlab-project", default="openos-project/fork-sync-all-gitlab")
    parser.add_argument("--gitlab-url", default="https://gitlab.com")
    parser.add_argument(
        "--direction",
        choices=["both", "github-to-gitlab", "gitlab-to-github"],
        default="both",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Apply changes; dry-run is the default")
    parser.add_argument(
        "--allow-github-writes", action="store_true",
        help="Permit GitHub candidate-branch and draft-PR creation; never writes default branch",
    )
    args = parser.parse_args()
    github_token = os.environ.get("GH_TOKEN")
    gitlab_token = os.environ.get("GITLAB_TOKEN")
    if not github_token or not gitlab_token:
        parser.error("GH_TOKEN and GITLAB_TOKEN environment variables are required")
    if args.apply and args.dry_run:
        parser.error("--apply and --dry-run cannot be used together")
    if args.apply and args.direction in ("both", "gitlab-to-github") and not args.allow_github_writes:
        parser.error("GitHub candidate PR writes require --allow-github-writes")
    args.dry_run = not args.apply

    encoded_project = urllib.parse.quote(args.gitlab_project, safe="")
    gl_project = gl_get(
        gitlab_token, args.gitlab_url, f"projects/{encoded_project}"
    )
    if not isinstance(gl_project, dict) or not gl_project.get("id"):
        raise MergeError("cannot establish GitLab project identity")
    gl_project_id = int(gl_project["id"])
    gl_default_branch = gl_project.get("default_branch") or "main"
    source_sha = None
    if args.direction in ("both", "gitlab-to-github"):
        encoded_branch = urllib.parse.quote(gl_default_branch, safe="")
        branch_data = gl_get(
            args.gitlab_token, args.gitlab_url,
            f"projects/{gl_project_id}/repository/branches/{encoded_branch}",
        )
        source_sha = (
            (branch_data.get("commit") or {}).get("id")
            if isinstance(branch_data, dict) else None
        )
        if not source_sha:
            raise MergeError("cannot establish GitLab source branch commit SHA")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    errors = 0
    github_candidate_files: dict[str, str] = {}

    for github_path in sorted(ALL_SHARED_FILES):
        gitlab_path = GITLAB_FILE_MAP.get(github_path, github_path)
        print(f"\nProcessing GitHub:{github_path} ↔ GitLab:{gitlab_path}...")
        try:
            gh_content, gh_sha = fetch_github_file(
                github_token, args.github_repo, github_path
            )
        except Exception as exc:
            print(f"  ERROR: Cannot fetch authoritative GitHub source: {exc}", file=sys.stderr)
            sys.exit(1)

        try:
            gl_content, gl_exists, gl_last_commit = fetch_gitlab_file(
                args.gitlab_token, args.gitlab_url, gl_project_id,
                gitlab_path, gl_default_branch,
            )
        except Exception as exc:
            print(f"  ERROR: Cannot fetch GitLab target state: {exc}", file=sys.stderr)
            sys.exit(1)

        if github_path in UNION_MERGE_FILES:
            if github_path == "config/ota-registry.yml":
                merged = merge_ota_registry(gh_content, gl_content)
            else:
                merged = merge_ota_blocklist(gh_content, gl_content)
            print(f"  YAML union merge: {len(merged.splitlines())} lines")
        else:
            merged = gh_content
            print(f"  GitHub authoritative: {len(merged.splitlines())} lines")

        if args.dry_run:
            if args.direction in ("both", "gitlab-to-github") and github_path in UNION_MERGE_FILES and merged != gh_content:
                print(f"  DRY: would stage {github_path} on a GitHub candidate branch and open a draft PR")
            if args.direction in ("both", "github-to-gitlab") and merged != gl_content:
                print(f"  DRY: would update GitLab {gitlab_path} on {gl_default_branch}")
            if merged == gh_content and merged == gl_content:
                print("  Both sides already match")
            continue

        if args.direction in ("both", "gitlab-to-github") and github_path in UNION_MERGE_FILES:
            if merged != gh_content:
                github_candidate_files[github_path] = merged
            else:
                print("  GitHub already contains the merged content")

        if args.direction in ("both", "github-to-gitlab"):
            if merged != gl_content:
                merged_b64 = base64.b64encode(merged.encode("utf-8")).decode("ascii")
                commit_msg = f"chore: cross-variant sync {gitlab_path} [{today}] [skip ci]"
                try:
                    gl_put_file(
                        args.gitlab_token, args.gitlab_url, gl_project_id,
                        gitlab_path, merged_b64, commit_msg,
                        gl_default_branch, exists=gl_exists,
                        last_commit_id=gl_last_commit,
                    )
                    print("  Written to GitLab default branch")
                except Exception as exc:
                    print(f"  ERROR: GitLab write failed for {gitlab_path}: {exc}", file=sys.stderr)
                    errors += 1
            else:
                print("  GitLab already up to date")

    if github_candidate_files and not args.dry_run:
        try:
            result = stage_github_candidate(
                args.github_token, args.github_repo, github_candidate_files,
                gl_project.get("path_with_namespace", args.gitlab_project),
                gl_project_id, gl_default_branch, source_sha,
            )
            print(
                f"\nGitHub candidate result: {result['status']} "
                f"{result.get('url') or result.get('branch')}"
            )
        except Exception as exc:
            print(f"\nERROR: GitHub candidate PR staging failed: {exc}", file=sys.stderr)
            errors += 1
    elif github_candidate_files:
        print("\nDRY: GitHub candidate branch/PR creation was not attempted")

    print(f"\nVariant merge complete. Errors: {errors}")
    raise SystemExit(1 if errors else 0)


if __name__ == "__main__":
    main()
