#!/usr/bin/env python3
"""Build a read-only OTA payload for one GitLab consumer project.

The builder clones upstream and target repositories, compares tracked source
files, applies the template-workflow ownership boundary and consumer excludes,
and writes changed files plus .ota-changed-files to PAYLOAD_DIR. It never
pushes, creates branches, or calls provider write APIs.
"""
from __future__ import annotations

import argparse
import base64
import fnmatch
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


def run_git(args: list[str], *, env: dict[str, str], cwd: Path | None = None) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def safe_relative(path: str) -> bool:
    p = PurePosixPath(path)
    return bool(path) and not p.is_absolute() and ".." not in p.parts and "\\" not in path


def read_simple_list(text: str, key: str) -> list[str]:
    values: list[str] = []
    active = False
    for raw in text.splitlines():
        line = raw.strip()
        if line == f"{key}:":
            active = True
            continue
        if active and line and not line.startswith("- ") and not line.startswith("#"):
            break
        if active and line.startswith("- "):
            values.append(line[2:].strip().strip("\"'"))
    return values


def scalar(text: str, key: str) -> str:
    match = re.search(rf"(?m)^[ \t]*{re.escape(key)}[ \t]*:[ \t]*['\"]?([^\n#'\"]*)['\"]?[ \t]*(?:#.*)?$", text)
    return match.group(1).strip() if match else ""


def workflow_ownership(manifest: Path, config: str) -> set[str]:
    if not manifest.is_file():
        raise RuntimeError(f"template manifest not found: {manifest}")
    owned: set[str] = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        item = line.strip().lstrip("- ").split(":", 1)[0].strip()
        if item.startswith(".github/workflows/"):
            owned.add(PurePosixPath(item).name)
    claimed = set(read_simple_list(config, "claim"))
    disclaimed = set(read_simple_list(config, "disclaim"))
    return (owned - claimed) | disclaimed


def tracked_files(repo: Path, env: dict[str, str]) -> list[str]:
    raw = run_git(["ls-files", "-z"], env=env, cwd=repo)
    return [p for p in raw.split("\0") if p and safe_relative(p)]


def clone(url: str, dest: Path, env: dict[str, str]) -> None:
    run_git(["clone", "--quiet", "--depth=1", "--", url, str(dest)], env=env)


def configure_git_auth(env: dict[str, str], target_url: str,
                       gitlab_token: str, github_token: str) -> dict[str, str]:
    """Attach credentials only to the host that owns each remote."""
    for key in list(env):
        if key == "GIT_CONFIG_COUNT" or key.startswith("GIT_CONFIG_KEY_") or key.startswith("GIT_CONFIG_VALUE_"):
            env.pop(key, None)
    headers: list[tuple[str, str]] = []
    target_parts = urlsplit(target_url)
    if gitlab_token and target_parts.scheme in ("http", "https") and target_parts.netloc:
        target_prefix = f"{target_parts.scheme}://{target_parts.netloc}/"
        headers.append((f"http.{target_prefix}.extraheader",
                        "Authorization: Basic " +
                        base64.b64encode(f"oauth2:{gitlab_token}".encode()).decode()))
    if github_token:
        headers.append(("http.https://github.com/.extraheader",
                        "Authorization: Basic " +
                        base64.b64encode(f"x-access-token:{github_token}".encode()).decode()))
    if headers:
        env["GIT_CONFIG_COUNT"] = str(len(headers))
        for i, (key, value) in enumerate(headers):
            env[f"GIT_CONFIG_KEY_{i}"] = key
            env[f"GIT_CONFIG_VALUE_{i}"] = value
    return env


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--delta", action="store_true")
    parser.add_argument("--target-repo", default=os.environ.get("TARGET_REPO", ""))
    parser.add_argument("--payload-dir", default=os.environ.get("PAYLOAD_DIR", ""))
    parser.add_argument("--manifest-file", default=os.environ.get("MANIFEST_FILE", "config/template-manifest.yml"))
    parser.add_argument("--upstream-url", default=os.environ.get("UPSTREAM_REPO_URL", ""))
    parser.add_argument("--target-url", default=os.environ.get("GITLAB_REPO_URL", ""))
    args = parser.parse_args()

    if not args.payload_dir:
        parser.error("PAYLOAD_DIR is required")
    if not args.target_repo and not args.target_url:
        parser.error("TARGET_REPO or GITLAB_REPO_URL is required")

    token = os.environ.get("GITLAB_TOKEN", "")
    gitlab_url = os.environ.get("GITLAB_URL", "https://gitlab.com").rstrip("/")
    target_url = args.target_url or f"{gitlab_url}/{args.target_repo}.git"
    payload = Path(args.payload_dir).resolve()
    payload.mkdir(parents=True, exist_ok=True)
    manifest = Path(args.manifest_file)

    env = configure_git_auth(os.environ.copy(), target_url, token, os.environ.get("GH_TOKEN", ""))

    with tempfile.TemporaryDirectory(prefix="fsa-gitlab-ota-") as tmp:
        root = Path(tmp)
        target = root / "target"
        clone(target_url, target, env)
        config_path = target / ".ota" / "config.yml"
        config = config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
        upstream = args.upstream_url or os.environ.get("UPSTREAM_OVERRIDE", "") or scalar(config, "upstream_override")
        if not upstream:
            raise RuntimeError("No upstream configured. Set UPSTREAM_OVERRIDE or upstream_override in target .ota/config.yml; GitLab parent inference is intentionally not assumed.")
        if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", upstream):
            upstream = f"https://github.com/{upstream}.git"
        source = root / "upstream"
        clone(upstream, source, env)

        owned_workflows = workflow_ownership(manifest, config)
        excludes = read_simple_list(config, "exclude_paths")
        target_files = set(tracked_files(target, env))
        source_files = tracked_files(source, env)
        changed: list[str] = []

        for rel in sorted(source_files):
            if rel == ".ota" or rel.startswith(".ota/") or rel == ".git" or rel.startswith(".git/"):
                continue
            if rel.startswith(".github/workflows/") and PurePosixPath(rel).name in owned_workflows:
                continue
            if any(fnmatch.fnmatchcase(rel, pattern) for pattern in excludes):
                continue
            source_path = source / rel
            target_path = target / rel
            if target_path.exists() and source_path.is_file() and target_path.is_file():
                if source_path.read_bytes() == target_path.read_bytes():
                    continue
            elif rel not in target_files and not source_path.is_file():
                # Symlinks and submodule-like entries are deliberately not
                # materialized by this first safe implementation.
                continue
            elif rel in target_files and source_path.is_symlink() == target_path.is_symlink():
                if source_path.is_symlink() and os.readlink(source_path) == os.readlink(target_path):
                    continue
            dest = payload / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source_path.is_symlink():
                if dest.exists() or dest.is_symlink():
                    dest.unlink()
                os.symlink(os.readlink(source_path), dest)
            elif source_path.is_file():
                shutil.copy2(source_path, dest)
            else:
                continue
            changed.append(rel)

        (payload / ".ota-changed-files").write_text(
            "".join(f"{path}\n" for path in changed), encoding="utf-8")
        print(f"[payload] {len(changed)} files changed; payload assembled read-only")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"[payload] ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
