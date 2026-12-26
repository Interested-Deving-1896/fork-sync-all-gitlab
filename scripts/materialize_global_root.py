#!/usr/bin/env python3
"""Materialize pinned OSP/OOC GitHub and GitLab roots without choosing winners."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, tarfile
from pathlib import Path

SOURCES = {
 "github-osp": ("https://github.com/OpenOS-Project-OSP/fork-sync-all.git", "2d1f226a8bb001a6bea83acb1664c85a15ef6ef2"),
 "github-ooc": ("https://github.com/OpenOS-Project-Ecosystem-OOC/fork-sync-all.git", "8f3d2e3d75cec1d6925d2b874ec8b3d4bd919262"),
 "gitlab-osp": ("https://gitlab.com/openos-project/ops/fork-sync-all.git", "fde9ab930b1bb92d6b8617f72782b52f3a3afc34"),
 "gitlab-ooc": ("https://gitlab.com/openos-project-ooc-ecosystem/ops/fork-sync-all.git", "2a789456d2a59381296b1acab86c0bd8bd52a44a"),
}
def run(args, cwd=None):
 return subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
def git_entries(repo):
 raw=run(["git","ls-tree","-r","-z","--full-tree","HEAD"],repo).stdout
 out=[]
 for item in raw.split(b"\0"):
  if item:
   meta,path=item.split(b"\t",1); mode,kind,oid=meta.decode().split()
   out.append((path.decode("utf-8","surrogateescape"),mode,kind,oid))
 return out
def materialize(source_id,url,commit,workspace):
 checkout=workspace/".checkouts"/source_id
 dest=workspace/"materialized"/"sources"/source_id
 checkout.parent.mkdir(parents=True,exist_ok=True); dest.parent.mkdir(parents=True,exist_ok=True)
 run(["git","clone","--no-checkout",url,str(checkout)])
 run(["git","checkout","--detach",commit],checkout)
 actual=run(["git","rev-parse","HEAD"],checkout).stdout.decode().strip()
 if actual!=commit: raise RuntimeError(f"{source_id}: expected {commit}, got {actual}")
 entries=git_entries(checkout)
 dest.mkdir(parents=True,exist_ok=True)
 archive=subprocess.Popen(["git","archive","--format=tar","HEAD"],cwd=checkout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 with tarfile.open(fileobj=archive.stdout,mode="r|") as tf: tf.extractall(dest,filter="data")
 archive.stdout.close()
 if archive.wait()!=0: raise RuntimeError(f"{source_id}: git archive failed")
 records=[]; gitlinks=[]; lfs=[]
 for path,mode,kind,oid in entries:
  if kind=="commit": gitlinks.append({"path":path,"mode":mode,"commit":oid}); continue
  target=dest/path
  rec={"path":path,"mode":mode,"git_object_type":kind,"git_object_id":oid}
  if target.is_symlink(): rec.update({"kind":"symlink","target":os.readlink(target)})
  elif target.is_file():
   data=target.read_bytes(); digest=hashlib.sha256(data).hexdigest()
   rec.update({"kind":"file","size":len(data),"sha256":digest})
   if data.startswith(b"version https://git-lfs.github.com/spec/v1\n"): lfs.append({"path":path,"pointer_sha256":digest})
  else: raise RuntimeError(f"{source_id}: missing materialized path {path}")
  records.append(rec)
 return {"source_id":source_id,"url":url,"commit":actual,"file_entries":len(records),"gitlinks":gitlinks,"lfs_pointers":lfs,"entries":records}
def main():
 p=argparse.ArgumentParser(); p.add_argument("--workspace",default="."); args=p.parse_args()
 root=Path(args.workspace).resolve(); out=root/"materialized"
 if out.exists(): shutil.rmtree(out)
 checkouts=root/".checkouts"
 if checkouts.exists(): shutil.rmtree(checkouts)
 out.mkdir(parents=True)
 sources=[materialize(k,*v,root) for k,v in SOURCES.items()]
 by_path={}
 for src in sources:
  for e in src["entries"]:
   by_path.setdefault(e["path"],[]).append({"source_id":src["source_id"],"mode":e["mode"],"git_object_id":e["git_object_id"],"sha256":e.get("sha256"),"kind":e["kind"],"target":e.get("target")})
 matrix=[]; conflicts=[]
 for path,variants in sorted(by_path.items()):
  sig={(v["mode"],v["kind"],v["sha256"],v["target"]) for v in variants}
  row={"path":path,"variants":variants,"classification":"identical-by-bytes-and-mode" if len(sig)==1 else "divergent"}
  matrix.append(row)
  if len(sig)>1: conflicts.append(row)
 summary={"schema_version":1,"integration_id":"osp-ooc-global-unified-root","status":"materialized; validation-report-generated","policy":"All source variants remain in separate provenance namespaces; no winner is selected.","sources":[{k:v for k,v in s.items() if k!="entries"} for s in sources],"path_count":len(matrix),"conflict_count":len(conflicts),"gitlink_count":sum(len(s["gitlinks"]) for s in sources),"lfs_pointer_count":sum(len(s["lfs_pointers"]) for s in sources),"validation":{"pinned_heads_verified":True,"archive_paths_verified":True,"content_sha256_computed":True,"modes_recorded":True,"symlink_targets_recorded":True,"gitlinks_recorded":True,"lfs_objects_downloaded":False}}
 (out/"resolved-source-heads.json").write_text(json.dumps(summary,indent=2)+"\n")
 (out/"path-source-matrix.json").write_text(json.dumps(matrix,indent=2)+"\n")
 (out/"conflicts.json").write_text(json.dumps(conflicts,indent=2)+"\n")
 (out/"provenance-manifest.json").write_text(json.dumps([{"source_id":s["source_id"],"url":s["url"],"commit":s["commit"],"materialized_root":f"sources/{s['source_id']}"} for s in sources],indent=2)+"\n")
 validation=summary["validation"]|{"path_count":len(matrix),"conflict_count":len(conflicts),"gitlink_count":summary["gitlink_count"],"lfs_pointer_count":summary["lfs_pointer_count"]}
 (out/"validation-report.json").write_text(json.dumps(validation,indent=2)+"\n")
 shutil.rmtree(checkouts)
 print(json.dumps({"path_count":len(matrix),"conflict_count":len(conflicts),"gitlink_count":summary["gitlink_count"],"lfs_pointer_count":summary["lfs_pointer_count"]}))
if __name__=="__main__": main()
