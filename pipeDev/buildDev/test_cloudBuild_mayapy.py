r"""Headless test: Build from H on Google Drive (cloud H, DECIDED
2026-12-03). A pretend Google Drive (storageDev/fake_gdrive.py), never the
real one; scratch in %TEMP%.

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/buildDev/test_cloudBuild_mayapy.py

The colleague test for SEQ010_120: a rig (with a texture) and the shot's
camera published to Drive; Build lists them from Drive, copies only what
the shot uses into scratch's publish folder (never a copy of H), and the
scene points at scratch, never at Drive.
"""
import os, sys, shutil, tempfile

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

base = tempfile.mkdtemp(prefix="cloudbuild_")
S = os.path.join(base, "S")
FILM = "NWF_SHF"
store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
H = "gdrive:HFOLDER"
store.put([FILM, "pipeline.json"], b'{"shotgrid_project_id": 91}')
store.put([FILM, "maya", "sequences", "SEQ010", "SEQ010_120", "workspace.mel"], b"")
store.put([FILM, "maya", "assets", "character", "scout", "workspace.mel"], b"")
store.put([FILM, "maya", "assets", "character", "cabbageMoth", "workspace.mel"], b"")

_cfg = os.path.join(base, "pipeline_config.json")
api.pub._config_path = lambda: _cfg
api.pub.set_root(api.pub.SCRATCH, S)
api.pub.save_config(dict(api.pub.load_config(), h_drive_root=H, publish_as="e131988"))
api.pub.artist_name = lambda login: "Patrick Test"
os.environ.pop(pipeEnv.VAR, None)
results = []


def check(name, ok):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name)


def local_files(folder):
    return sorted(os.path.relpath(os.path.join(d, f), folder)
                  for d, _, fs in os.walk(folder) for f in fs)


# -- publish to Drive: a rig with a texture (made on scratch, sent by hfs) --
work = os.path.join(base, "work")
os.makedirs(work)
cmds.file(new=True, force=True)
grp = cmds.group(cmds.polyCube(name="scout_body")[0], name="scout_rig_GRP")
rig_ma = os.path.join(work, "scout_e131988_rig_v001.ma")
cmds.file(rename=rig_ma)
cmds.file(save=True, type="mayaAscii")
tex = os.path.join(work, "skin.png")
open(tex, "wb").write(b"\x89PNG fake texture")
asset_h = os.path.join(H, FILM, "maya", "assets", "character", "scout")
hfs.send([(tex, os.path.join(asset_h, "sourceimages", "e131988", "scout_e131988_rig_v001", "skin.png")),
          (rig_ma, os.path.join(asset_h, "scenes", "rig", "e131988", "scout_e131988_rig_v001.ma"))])

# -- the camera, published to Drive by the real camera publish --
shot_s = api.shot_folder(S, FILM, "SEQ010", "SEQ010_120")
os.makedirs(os.path.join(shot_s, "scenes"))
open(os.path.join(shot_s, "workspace.mel"), "w").write("")
cmds.file(new=True, force=True)
cmds.playbackOptions(minTime=1001, maxTime=1081)
cam = cmds.rename(cmds.camera()[0], "layoutCam")
cmds.setKeyframe(cam + ".tx", time=1001, value=0)
cmds.setKeyframe(cam + ".tx", time=1081, value=8)
scene = os.path.join(shot_s, "scenes", "layout.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")
plan = pcam.plan_camera(scene, H, S, camera=cmds.ls(cam, long=True)[0])
plan["sg_shot"] = {"type": "Shot", "id": 2560}
with api.pub.Staged(plan, H, S, last=[plan["dest"]]):
    pcam.export_camera(cmds.ls(cam, long=True)[0], plan, 1001, 1081, scene, ())
check("the camera and the rig are on Drive",
      any(n.endswith("SEQ010_120_e131988_cam_v001.ma") for n in store.names())
      and any(n.endswith("scout_e131988_rig_v001.ma") for n in store.names()))

# -- Build reads Drive --
published = api.list_published(H, FILM)
rig = [p for p in published if p["asset"] == "scout" and p["code"] == "rig"]
check("Build lists the rig from Drive (one version, e131988 v001)",
      len(rig) == 1 and list(rig[0]["versions"]) == ["e131988/v001"])
cams = api.list_shot_cameras(H, FILM, "SEQ010", "SEQ010_120")
check("Build lists the shot's camera from Drive", len(cams) == 1
      and "e131988/v001" in cams[0]["files"])
check("assets with nothing published aren't listed",
      not [p for p in published if p["asset"] == "cabbageMoth"])

# -- build the shot on scratch --
cmds.file(new=True, force=True)
api.ensure_maya_project(shot_s)
anim_scene = os.path.join(shot_s, "scenes", "anim.ma")
cmds.file(rename=anim_scene)
cmds.file(save=True, type="mayaAscii")
api.build_asset(shot_s, rig[0], "e131988/v001")
api.build_camera(shot_s, cams[0], "e131988/v001")
publish_folder = os.path.join(S, FILM, "maya", "publish")
pulled = local_files(publish_folder)
print("    pulled to scratch:", pulled)
check("the rig and its texture are copied into scratch's publish folder",
      os.path.join("assets", "character", "scout", "scenes", "rig", "e131988",
                   "scout_e131988_rig_v001.ma") in pulled
      and os.path.join("assets", "character", "scout", "sourceimages", "e131988",
                       "scout_e131988_rig_v001", "skin.png") in pulled)
check("only what the shot uses comes down (no copy of H)", len(pulled) == 2)
refs = [cmds.referenceQuery(r, filename=True) for r in cmds.ls(type="reference")
        if r != "sharedReferenceNode" and "_UNKNOWN_REF_NODE_" not in r]
print("    references:", refs)
check("the scene references scratch, never Google Drive",
      refs and not any("gdrive:" in r for r in refs))
check("camera1 is built and moves (keys from the Drive publish)",
      cmds.objExists("camera1")
      and abs(cmds.getAttr("camera1.translateX", time=1081) - 8) < 1e-3)
check("Build again: nothing new comes down",
      api.copy_published(rig[0]["versions"]["e131988/v001"],
                         os.path.join(S, FILM, "maya"))[1] is False)

hfs.use_cloud(None)
shutil.rmtree(base, ignore_errors=True)
passed = sum(ok for _, ok in results)
print("\n%d/%d passed" % (passed, len(results)))
sys.exit(0 if passed == len(results) else 1)
