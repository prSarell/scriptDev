r"""Headless test: a camera published to H on Google Drive (cloud H,
DECIDED 2026-12-03). A pretend Google Drive (storageDev/fake_gdrive.py),
never the real one; scratch in %TEMP%.

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/publishDev/test_cloudPublish_mayapy.py

Checks the camera publish works the same as on the T7: made on scratch,
sent to Drive only when finished (scene last), versions counted on Drive,
nothing left on Drive by a failed publish, and the shot list read from
Drive for the picker.
"""
import os, re, sys, shutil, tempfile

import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, "publishDev"), os.path.join(DEV, "buildDev"),
                os.path.join(DEV, "storageDev")]
import buildTool_api as api
import publishTool_camera as pcam
import pipeEnv
import hfs
from fake_gdrive import FakeDriveStore

base = tempfile.mkdtemp(prefix="cloudpub_")
S = os.path.join(base, "S")
FILM = "NWF_SHF"
store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
H = "gdrive:HFOLDER"
store.put([FILM, "pipeline.json"], b'{"shotgrid_project_id": 91}')
store.put([FILM, "maya", "sequences", "SEQ010", "SEQ010_120", "workspace.mel"], b"")
store.put([FILM, "maya", "sequences", "SEQ010", "SEQ010_130", "workspace.mel"], b"")

_cfg = os.path.join(base, "pipeline_config.json")
api.pub._config_path = lambda: _cfg
api.pub.set_root(api.pub.SCRATCH, S)
api.pub.save_config(dict(api.pub.load_config(), h_drive_root=H, publish_as="scout"))
api.pub.artist_name = lambda login: "Scout Test"
os.environ.pop(pipeEnv.VAR, None)
results = []


def check(name, ok):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name)


shot = api.shot_folder(S, FILM, "SEQ010", "SEQ010_120")
os.makedirs(os.path.join(shot, "scenes"))
open(os.path.join(shot, "workspace.mel"), "w").write("")


def layout_scene():
    cmds.file(new=True, force=True)
    cmds.playbackOptions(minTime=1, maxTime=10)
    tr = cmds.rename(cmds.camera()[0], "layoutCam")
    cmds.setKeyframe(tr + ".tx", time=1, value=0)
    cmds.setKeyframe(tr + ".tx", time=10, value=10)
    scene = os.path.join(shot, "scenes", "layout.ma")
    cmds.file(rename=scene)
    cmds.file(save=True, type="mayaAscii")
    return cmds.ls(tr, long=True)[0], scene


def publish(camera, scene, formats=()):
    plan = pcam.plan_camera(scene, H, S, camera=camera)
    plan["sg_shot"] = {"type": "Shot", "id": 2560}
    with api.pub.Staged(plan, H, S, last=[plan["dest"]]):
        pcam.export_camera(camera, plan, 1, 10, scene, formats)
    return plan


check("the H setting can be Google Drive", api.pub.get_root(api.pub.H_DRIVE) == H)
check("the film's pipeline.json is read from Drive",
      api.pub.load_film_config(H, FILM)["shotgrid_project_id"] == 91)
check("the picker's shots come from Drive",
      api.pub.list_shots(H, FILM) == [("SEQ010", "SEQ010_120"), ("SEQ010", "SEQ010_130")])
check("... and its films", api.pub.list_films(H) == [FILM])

cam, scene = layout_scene()
plan = publish(cam, scene, ["abc"])
folder = os.path.join(FILM, "maya", "sequences", "SEQ010", "SEQ010_120")
on_drive = store.names()
print("    on Drive:", [n for n in on_drive if "scenes" in n or "cache" in n])
check("v001: the camera, its keys and map are on Drive in scenes\\layout\\scout\\",
      all(os.path.join(folder, "scenes", "layout", "scout", n) in on_drive for n in (
          "SEQ010_120_scout_cam_v001.ma", "SEQ010_120_scout_camAnim_v001.ma",
          "SEQ010_120_scout_camAnim_v001.json"))
      and plan["version"] == 1)
check("v001: the ABC for other software is on Drive too",
      os.path.join(folder, "cache", "alembic", "layout", "scout",
                   "SEQ010_120_scout_cam_v001.abc") in on_drive)
# (each publish then adds its pipe stats record to _pipeStats: not part of it)
uploads = [c[1] for c in store.calls if c[0] == "upload" and not re.match(r"\d{8}_\d{6}_", c[1])]
check("the camera scene goes up last (it only shows once the rest are there)",
      uploads[-1] == "SEQ010_120_scout_cam_v001.ma")
check("everything is locked on Drive", all(i.get("locked") for i in store.items.values()
                                           if i["name"].endswith(("_v001.ma", "_v001.abc"))))
check("the plan points at Drive afterwards", plan["dest"].startswith(H)
      and plan["sent"] and all(p.startswith(H) for p in plan["sent"]))
check("nothing of the publish left on scratch",
      not os.path.exists(os.path.join(S, api.pub.STAGING_FOLDER)))

cam, scene = layout_scene()
plan2 = publish(cam, scene)
check("v002: the next version is counted from what's on Drive", plan2["version"] == 2)

def _publishes(names):
    return [n for n in names if not n.startswith("_pipeStats")]


before = store.names()
cam, scene = layout_scene()
store.fail_upload.add("SEQ010_120_scout_cam_v003.ma")
try:
    publish(cam, scene)
    failed = None
except api.pub.PublishError as e:
    failed = str(e)
check("an upload that fails: the publish fails and says so", failed and "nothing was published" in failed)
check("... and nothing of v003 stays on Drive", _publishes(store.names()) == _publishes(before))
check("... and both publishes and the failure are in _pipeStats",
      len([n for n in store.names() if n.startswith("_pipeStats")]) == 3)
store.fail_upload.clear()
cam, scene = layout_scene()
check("so v003 is free for the next try", publish(cam, scene)["version"] == 3)

hfs.use_cloud(None)
shutil.rmtree(base, ignore_errors=True)
passed = sum(ok for _, ok in results)
print("\n%d/%d passed" % (passed, len(results)))
sys.exit(0 if passed == len(results) else 1)
