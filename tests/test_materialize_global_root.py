import importlib.util
from pathlib import Path
import tempfile, unittest
SPEC=importlib.util.spec_from_file_location("materialize",Path(__file__).parents[1]/"scripts"/"materialize_global_root.py")
MODULE=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(MODULE)
class MaterializerTests(unittest.TestCase):
 def test_source_pins_are_full_commit_ids(self):
  self.assertEqual(len(MODULE.SOURCES),4)
  for _,commit in MODULE.SOURCES.values(): self.assertRegex(commit,r"^[0-9a-f]{40}$")
 def test_git_tree_parser_preserves_modes_and_paths(self):
  with tempfile.TemporaryDirectory() as tmp:
   repo=Path(tmp); MODULE.run(["git","init","-q"],repo)
   (repo/"normal.txt").write_text("content"); (repo/"run.sh").write_text("#!/bin/sh\n"); (repo/"run.sh").chmod(0o755)
   MODULE.run(["git","add","."],repo)
   MODULE.run(["git","-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","fixture"],repo)
   found={path:mode for path,mode,_,_ in MODULE.git_entries(repo)}
   self.assertEqual(found["normal.txt"],"100644"); self.assertEqual(found["run.sh"],"100755")
 def test_four_sources_are_distinct_and_pinned(self):
  self.assertEqual(set(MODULE.SOURCES),{"github-osp","github-ooc","gitlab-osp","gitlab-ooc"})
if __name__=="__main__": unittest.main()
