#!/usr/bin/env python3
"""
variant-merge.py

Merges shared config files between fork-sync-all (GitHub) and
fork-sync-all-gitlab (GitLab variant), applying the correct strategy per file:

  Union merge (no data loss):
    config/ota-registry.yml        — combine opted_in lists, dedup by repo
    config/ota-blocklist.yml       — combine github_orgs + gitlab_namespaces, dedup

  GitHub-wins (GitHub is source of truth):
    .ota/schema.yml
    AGENTS.md
    CHANGELOG.md
    config/template-manifest.yml

Usage:
    python3 scripts/variant-merge.py \\
        --github-token GH_TOKEN \\
        --gitlab-token GL_TOKEN \\
        --github-repo Interested-Deving-1896/fork-sync-all \\
        --gitlab-project openos-project/fork-sync-all-gitlab \\
        --gitlab-url https://gitlab.com \\
        --direction both|github-to-gitlab|gitlab-to-github \\
        [--dry-run]

Returns exit code 0 on success, 1 on any failure.
"""

import argparse
import base64
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# ── File sync policy ──────────────────────────────────────────────────────────

# Files synced with union merge (entries from both sides combined, deduped)
UNION_MERGE_FILES = {
    "config/ota-registry.yml",
    "config/ota-blocklist.yml",
}

# Files where GitHub is source of truth (GitHub → GitLab only)
GITHUB_WINS_FILES = {
    ".ota/schema.yml",
    "AGENTS.md",
    "CHANGELOG.md",
    "config/template-manifest.yml",
}

ALL_SHARED_FILES = UNION_MERGE_FILES | GITHUB_WINS_FILES


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def gh_get(token: str, path: str) -> dict:
    url = f"https://api.github.com/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def gh_put(token: str, path: str, payload: dict) -> dict:
    url = f"https://api.github.com/{path.lstrip('/')}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="PUT", headers={
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def gl_get(token: str, gitlab_url: str, path: str) -> dict:
    url = f"{gitlab_url}/api/v4/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={"PRIVATE-TOKEN": token})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def gl_put_file(token: str, gitlab_url: str, project_id: int,
                file_path: str, content_b64: str, message: str,
                branch: str = "main", exists: bool = True) -> dict:
    encoded_path = urllib.parse.quote(file_path, safe="")
    url = f"{gitlab_url}/api/v4/projects/{project_id}/repository/files/{encoded_path}"
    payload = {
        "branch": branch,
        "content": content_b64,
        "encoding": "base64",
        "commit_message": message,
    }
    data = json.dumps(payload).encode()
    method = "PUT" if exists else "POST"
    req = urllib.request.Request(url, data=data, method=method, headers={
        "PRIVATE-TOKEN": token,
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


# ── File content fetchers ─────────────────────────────────────────────────────

def fetch_github_file(token: str, repo: str, file_path: str) -> tuple[str, str]:
    """Returns (content_str, sha)"""
    encoded = urllib.parse.quote(file_path, safe="")
    data = gh_get(token, f"repos/{repo}/contents/{encoded}")
    content = base64.b64decode(data["content"]).decode()
    return content, data["sha"]


def fetch_gitlab_file(token: str, gitlab_url: str, project_id: int,
                      file_path: str, branch: str = "main") -> tuple[str, bool]:
    """Returns (content_str, exists)"""
    encoded = urllib.parse.quote(file_path, safe="")
    try:
        data = gl_get(token, gitlab_url,
                      f"projects/{project_id}/repository/files/{encoded}?ref={branch}")
        content = base64.b64decode(data["content"]).decode()
        return content, True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return "", False
        raise


# ── Union merge logic ─────────────────────────────────────────────────────────

def merge_ota_registry(gh_content: str, gl_content: str) -> str:
    """Combine opted_in lists from both sides, dedup by repo field."""
    def parse_entries(content: str) -> list[dict]:
        entries = []
        current = {}
        in_opted = False
        for line in content.splitlines():
            s = line.strip()
            if s == "opted_in:":
                in_opted = True
            elif in_opted and s.startswith("- repo:"):
                if current:
                    entries.append(current)
                current = {"repo": s.split(":", 1)[1].strip().strip('"')}
            elif in_opted and current and ":" in s and not s.startswith("-"):
                key, _, val = s.partition(":")
                current[key.strip()] = val.strip().strip('"')
            elif in_opted and s.startswith("#"):
                pass
            elif in_opted and not s and current:
                pass
        if current:
            entries.append(current)
        return entries

    gh_entries = parse_entries(gh_content)
    gl_entries = parse_entries(gl_content)

    # Union: combine, dedup by repo
    seen = set()
    merged = []
    for entry in gh_entries + gl_entries:
        repo = entry.get("repo", "")
        if repo and repo not in seen:
            seen.add(repo)
            merged.append(entry)

    # Rebuild YAML preserving header comment
    header_lines = []
    for line in gh_content.splitlines():
        if line.strip().startswith("opted_in"):
            break
        header_lines.append(line)

    result = "\n".join(header_lines) + "\n"
    if merged:
        result += "opted_in:\n"
        for entry in merged:
            result += f'  - repo: "{entry.get("repo", "")}"\n'
            for k, v in entry.items():
                if k == "repo":
                    continue
                result += f'    {k}: {v}\n'
    else:
        result += "opted_in: []\n"

    return result


def merge_ota_blocklist(gh_content: str, gl_content: str) -> str:
    """Combine github_orgs and gitlab_namespaces from both sides, dedup."""
    def parse_list(content: str, key: str) -> list[str]:
        items = []
        in_key = False
        for line in content.splitlines():
            s = line.strip()
            if s == f"{key}:":
                in_key = True
            elif in_key and s.startswith("- "):
                items.append(s[2:].strip())
            elif in_key and s and not s.startswith("-") and not s.startswith("#"):
                in_key = False
        return items

    gh_orgs = parse_list(gh_content, "github_orgs")
    gl_orgs = parse_list(gl_content, "github_orgs")
    gh_ns = parse_list(gh_content, "gitlab_namespaces")
    gl_ns = parse_list(gl_content, "gitlab_namespaces")
    gh_profiles = parse_list(gh_content, "excluded_profiles")
    gl_profiles = parse_list(gl_content, "excluded_profiles")

    merged_orgs = sorted(set(gh_orgs + gl_orgs))
    merged_ns = sorted(set(gh_ns + gl_ns))
    merged_profiles = sorted(set(gh_profiles + gl_profiles))

    # Preserve header from GitHub version
    header_lines = []
    in_lists = False
    for line in gh_content.splitlines():
        s = line.strip()
        if s in ("github_orgs:", "gitlab_namespaces:", "excluded_profiles:"):
            in_lists = True
            break
        header_lines.append(line)

    result = "\n".join(header_lines) + "\n\n"
    result += "github_orgs:\n"
    for org in merged_orgs:
        result += f"  - {org}\n"
    result += "\ngitlab_namespaces:\n"
    for ns in merged_ns:
        result += f"  - {ns}\n"
    result += "\nexcluded_profiles:\n"
    for p in merged_profiles:
        result += f"  - {p}\n"

    return result


# ── Authorization ─────────────────────────────────────────────────────────────

def require_write_authorization(dry_run: bool, allow_live_writes: bool) -> None:
    """Refuse default-branch writes unless explicitly authorized."""
    if not dry_run and not allow_live_writes:
        raise PermissionError(
            "writes are disabled; use --dry-run or explicitly pass --allow-live-writes"
        )


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Merge shared config between fork-sync-all variants")
    parser.add_argument("--github-token", required=True)
    parser.add_argument("--gitlab-token", required=True)
    parser.add_argument("--github-repo", default="Interested-Deving-1896/fork-sync-all")
    parser.add_argument("--gitlab-project", required=True)
    parser.add_argument("--gitlab-url", default="https://gitlab.com")
    parser.add_argument("--direction", choices=["both", "github-to-gitlab", "gitlab-to-github"],
                        default="both")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview changes without writing (recommended)")
    parser.add_argument("--allow-live-writes", action="store_true",
                        help="Explicitly authorize writes to the configured provider default branches")
    args = parser.parse_args()

    # Default-deny provider writes. This script writes directly to provider
    # default branches; a non-dry-run invocation must be explicit at the CLI.
    try:
        require_write_authorization(args.dry_run, args.allow_live_writes)
    except PermissionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)

    # Resolve GitLab project ID
    encoded_project = urllib.parse.quote(args.gitlab_project, safe="")
    gl_project = gl_get(args.gitlab_token, args.gitlab_url, f"projects/{encoded_project}")
    gl_project_id = gl_project["id"]
    gl_default_branch = gl_project.get("default_branch", "main")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    errors = 0

    for file_path in sorted(ALL_SHARED_FILES):
        print(f"\nProcessing {file_path}...")

        try:
            gh_content, gh_sha = fetch_github_file(
                args.github_token, args.github_repo, file_path)
        except Exception as e:
            print(f"  WARN: Cannot fetch from GitHub: {e}")
            gh_content, gh_sha = "", ""

        try:
            gl_content, gl_exists = fetch_gitlab_file(
                args.gitlab_token, args.gitlab_url, gl_project_id,
                file_path, gl_default_branch)
        except Exception as e:
            print(f"  WARN: Cannot fetch from GitLab: {e}")
            gl_content, gl_exists = "", False

        # ── Determine merged content ──────────────────────────────────────────

        if file_path in UNION_MERGE_FILES:
            if not gh_content and not gl_content:
                print("  Both sides empty — skipping")
                continue
            if file_path == "config/ota-registry.yml":
                merged = merge_ota_registry(gh_content or "", gl_content or "")
            elif file_path == "config/ota-blocklist.yml":
                merged = merge_ota_blocklist(gh_content or "", gl_content or "")
            else:
                merged = gh_content  # fallback
            print(f"  Union merge: {len(merged.splitlines())} lines")

        else:  # GITHUB_WINS_FILES
            if not gh_content:
                print("  GitHub content empty — skipping")
                continue
            merged = gh_content
            print(f"  GitHub wins: {len(merged.splitlines())} lines")

        if args.dry_run:
            print(f"  DRY: would write {file_path} to both sides")
            continue

        merged_b64 = base64.b64encode(merged.encode()).decode()
        commit_msg = f"chore: cross-variant sync {file_path} [{today}] [skip ci]"

        # ── Write to GitHub ───────────────────────────────────────────────────
        if args.direction in ("both", "gitlab-to-github") and file_path in UNION_MERGE_FILES:
            if merged != gh_content and gh_sha:
                try:
                    gh_put(args.github_token,
                           f"repos/{args.github_repo}/contents/{urllib.parse.quote(file_path, safe='')}",
                           {"message": commit_msg,
                            "content": merged_b64,
                            "sha": gh_sha})
                    print(f"  ✅ Written to GitHub")
                except Exception as e:
                    print(f"  ❌ GitHub write failed: {e}")
                    errors += 1
            else:
                print(f"  GitHub already up to date")

        # ── Write to GitLab ───────────────────────────────────────────────────
        if args.direction in ("both", "github-to-gitlab"):
            if merged != gl_content:
                try:
                    gl_put_file(args.gitlab_token, args.gitlab_url, gl_project_id,
                                file_path, merged_b64, commit_msg,
                                gl_default_branch, exists=gl_exists)
                    print(f"  ✅ Written to GitLab")
                except Exception as e:
                    print(f"  ❌ GitLab write failed: {e}")
                    errors += 1
            else:
                print(f"  GitLab already up to date")

    print(f"\nVariant merge complete. Errors: {errors}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
