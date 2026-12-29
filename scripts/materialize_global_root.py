#!/usr/bin/env python3
"""Materialize the four requested integration branches without choosing winners."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, tarfile
from pathlib import Path

REPOSITORY = "Interested-Deving-1896/fork-sync-all-gitlab"
SOURCES = {
    "github-osp-ooc": "github/osp-ooc-unified-root",
    "gitlab-osp-ooc": "gitlab/osp-ooc-unified-root",
    "osp-provider-blend": "unified/osp-ops-root",
    "ooc-provider-blend": "unified/ooc-ops-root",
}

def run(args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def git_entries(repo, commit):
    raw = run(["git", "ls-tree", "-r", "-z", "--full-tree", commit], repo).stdout
    entries = []
    for item in raw.split(b"\0"):
        if item:
            meta, path = item.split(b"\t", 1)
            mode, kind, oid = meta.decode().split()
            entries.append((path.decode("utf-8", "surrogateescape"), mode, kind, oid))
    return entries


def verify_blob_content(repo, oid, data):
    """Verify extracted bytes against the immutable Git blob object."""
    expected = run(["git", "cat-file", "blob", oid], repo).stdout
    if data != expected:
        raise RuntimeError(f"materialized blob content does not match Git object {oid}")

def materialize(source_id, branch, repo, workspace):
    ref = f"refs/remotes/origin/{branch}"
    run(["git", "fetch", "--no-tags", "origin", f"+refs/heads/{branch}:{ref}"], repo)
    commit = run(["git", "rev-parse", ref], repo).stdout.decode().strip()
    dest = workspace / "materialized" / "sources" / source_id
    dest.mkdir(parents=True, exist_ok=True)
    entries = git_entries(repo, commit)
    proc = subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=repo,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
        archive.extractall(dest, filter="data")
    proc.stdout.close()
    if proc.wait() != 0:
        raise RuntimeError(f"{source_id}: git archive failed")
    records, gitlinks, lfs = [], [], []
    for path, mode, kind, oid in entries:
        if kind == "commit":
            gitlink = {"path": path, "mode": mode, "commit": oid}
            gitlinks.append(gitlink)
            records.append({"path": path, "mode": mode, "git_object_type": kind,
                            "git_object_id": oid, "kind": "gitlink"})
            continue
        target = dest / path
        record = {"path": path, "mode": mode, "git_object_type": kind, "git_object_id": oid}
        if target.is_symlink():
            link_target = os.readlink(target)
            verify_blob_content(repo, oid, os.fsencode(link_target))
            record.update({"kind": "symlink", "target": link_target,
                           "blob_content_verified": True})
        elif target.is_file():
            data = target.read_bytes()
            verify_blob_content(repo, oid, data)
            digest = hashlib.sha256(data).hexdigest()
            record.update({"kind": "file", "size": len(data), "sha256": digest,
                           "blob_content_verified": True})
            if data.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
                lfs.append({"path": path, "pointer_sha256": digest})
        else:
            raise RuntimeError(f"{source_id}: missing materialized path {path}")
        records.append(record)
    return {"source_id": source_id, "branch": branch, "repository": REPOSITORY,
            "commit": commit, "tree_entries": len(records),
            "file_entries": len(records) - len(gitlinks), "gitlinks": gitlinks,
            "lfs_pointers": lfs, "entries": records}

def build_path_matrix(sources):
    """Build a provenance matrix, including gitlinks and their target commits."""
    by_path = {}
    for source in sources:
        for entry in source["entries"]:
            by_path.setdefault(entry["path"], []).append({
                "source_id": source["source_id"], "branch": source["branch"],
                "mode": entry["mode"], "git_object_id": entry["git_object_id"],
                "sha256": entry.get("sha256"), "kind": entry["kind"],
                "target": entry.get("target")})
    matrix, conflicts = [], []
    for path, variants in sorted(by_path.items()):
        signatures = {
            (v["mode"], v["kind"], v["sha256"], v["target"],
             v["git_object_id"] if v["kind"] == "gitlink" else None)
            for v in variants
        }
        row = {"path": path, "variants": variants,
               "classification": "identical-by-bytes-and-mode" if len(signatures) == 1 else "divergent"}
        matrix.append(row)
        if len(signatures) > 1:
            conflicts.append(row)
    return matrix, conflicts

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", default=".")
    args = parser.parse_args()
    workspace = Path(args.workspace).resolve()
    repo = workspace
    if not (repo / ".git").exists():
        raise SystemExit("--workspace must be a checkout of the integration repository")
    output = workspace / "materialized"
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    sources = [materialize(key, branch, repo, workspace) for key, branch in SOURCES.items()]
    matrix, conflicts = build_path_matrix(sources)
    summary = {
        "schema_version": 1, "integration_id": "osp-ooc-global-unified-root",
        "status": "four_requested_branch_trees_materialized",
        "policy": "Preserve every branch tree in its own provenance namespace; never select a winner silently.",
        "sources": [{k: v for k, v in source.items() if k != "entries"} for source in sources],
        "path_count": len(matrix), "conflict_count": len(conflicts),
        "gitlink_count": sum(len(s["gitlinks"]) for s in sources),
        "lfs_pointer_count": sum(len(s["lfs_pointers"]) for s in sources),
        "validation": {"branch_refs_fetched": True, "commit_ids_resolved_at_run_time": True,
                       "archive_paths_verified": True, "git_blob_content_verified": True,
                       "content_sha256_computed": True, "modes_recorded": True,
                       "symlink_targets_recorded": True,
                       "gitlinks_recorded": True, "lfs_objects_downloaded": False}}
    (output / "resolved-source-heads.json").write_text(json.dumps(summary, indent=2) + "\n")
    (output / "path-source-matrix.json").write_text(json.dumps(matrix, indent=2) + "\n")
    (output / "conflicts.json").write_text(json.dumps(conflicts, indent=2) + "\n")
    provenance = [{"source_id": s["source_id"], "branch": s["branch"],
                   "repository": s["repository"], "commit": s["commit"],
                   "materialized_root": f"sources/{s['source_id']}"} for s in sources]
    (output / "provenance-manifest.json").write_text(json.dumps(provenance, indent=2) + "\n")
    validation = summary["validation"] | {"path_count": len(matrix), "conflict_count": len(conflicts),
        "gitlink_count": summary["gitlink_count"], "lfs_pointer_count": summary["lfs_pointer_count"]}
    (output / "validation-report.json").write_text(json.dumps(validation, indent=2) + "\n")
    print(json.dumps({"path_count": len(matrix), "conflict_count": len(conflicts),
                      "gitlink_count": summary["gitlink_count"], "lfs_pointer_count": summary["lfs_pointer_count"]}))

if __name__ == "__main__":
    main()
