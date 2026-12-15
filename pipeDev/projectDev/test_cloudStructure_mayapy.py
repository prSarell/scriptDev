r"""Headless test: the Project Tool's structure check on H on Google Drive
reads the film's saved folder list (pipe_structure_v###.json) instead of
searching every folder (user 2026-12-03: "lets do the propper fix now").
A pretend Google Drive, never the real one.

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/projectDev/test_cloudStructure_mayapy.py
"""
import os, sys, shutil, tempfile

import maya.standalone
maya.standalone.initialize()

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, "publishDev"), os.path.join(DEV, "projectDev"),
                os.path.join(DEV, "storageDev"), os.path.join(DEV, "buildDev")]
import projectTool_api as api
import hfs
from fake_gdrive import FakeDriveStore

base = tempfile.mkdtemp(prefix="cloudstructure_")
S = os.path.join(base, "S")
FILM = "NWF_SHF"
store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
H = "gdrive:HFOLDER"
store.put([FILM, "pipeline.json"], b'{"shotgrid_project_id": 91}')
for shot in ("SEQ010_110", "SEQ010_120"):
    store.put([FILM, "maya", "sequences", "SEQ010", shot, "workspace.mel"], b"//")
    store.put([FILM, "maya", "sequences", "SEQ010", shot, "scenes", "anim", "keep.txt"], b"")
os.makedirs(os.path.join(S, FILM))
api.pub.who = lambda: "e131988"
results = []


def check(name, ok):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name)


def searches():
    return len([c for c in store.calls if c[0] == "search"])


def saved():
    return sorted(n for n in store.names() if "pipe_structure_" in n)


diff = api.structure_diff(H, S, FILM)
check("first check: searches, finds the shots' folders, saves v001",
      searches() == 2 and saved() == [os.path.join(FILM, "pipe_structure_v001.json")]
      and (FILM, "maya", "sequences", "SEQ010", "SEQ010_120", "scenes", "anim") in diff["missing"]
      and (FILM, "maya", "sequences", "SEQ010", "SEQ010_120") in diff["workspaces"])
hfs.look_again()
before = searches()
diff2 = api.structure_diff(H, S, FILM)
check("next check: reads the saved list, no searching", searches() == before
      and diff2["missing"] == diff["missing"])

store.put([FILM, "maya", "sequences", "SEQ010", "SEQ010_130", "workspace.mel"], b"//")
hfs.look_again()
check("a new shot isn't seen without Refresh (the saved list is used)",
      (FILM, "maya", "sequences", "SEQ010", "SEQ010_130")
      not in api.structure_diff(H, S, FILM)["missing"])
hfs.look_again()
diff3 = api.structure_diff(H, S, FILM, rescan=True)
check("Refresh searches again, sees the new shot and adds v002 (v001 untouched)",
      (FILM, "maya", "sequences", "SEQ010", "SEQ010_130") in diff3["missing"]
      and saved() == [os.path.join(FILM, "pipe_structure_v001.json"),
                      os.path.join(FILM, "pipe_structure_v002.json")])
hfs.look_again()
api.structure_diff(H, S, FILM, rescan=True)
check("Refresh with nothing changed adds nothing", len(saved()) == 2)
hfs.look_again()
check("and the next check reads v002", (FILM, "maya", "sequences", "SEQ010", "SEQ010_130")
      in api.structure_diff(H, S, FILM)["missing"])
check("the saved list isn't a folder to copy to scratch",
      not any("pipe_structure" in "/".join(r) for r in diff3["missing"]))

hfs.use_cloud(None)
shutil.rmtree(base, ignore_errors=True)
passed = sum(ok for _, ok in results)
print("\n%d/%d passed" % (passed, len(results)))
sys.exit(0 if passed == len(results) else 1)
