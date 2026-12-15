r"""Headless test: an environment published to H on Google Drive (user
2026-12-03: "I don't seem to be able to publish environments - trying to
publish hillshed"). A pretend Google Drive, never the real one.

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/publishDev/test_cloudEnvPublish_mayapy.py
"""
import os, sys, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(DEV, "buildDev"), os.path.join(DEV, "storageDev")]
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import publishTool_api as api
import publishTool_env as env
import hfs
from fake_gdrive import FakeDriveStore

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


base = tempfile.mkdtemp(prefix="cloudenv_")
SC = os.path.join(base, "scratch")
FILM = "NWF_SHF"
store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
H = "gdrive:HFOLDER"
store.put([FILM, "pipeline.json"], b'{"shotgrid_project_id": 91}')
store.put([FILM, "maya", "assets", "environment", "hillShed", "workspace.mel"], b"//")
shot_scenes = os.path.join(SC, FILM, "maya", "sequences", "SEQ010", "SEQ010_120", "scenes")
os.makedirs(shot_scenes)

api.who = lambda: "e131988"
api.artist_name = lambda login: "Test Person"
api.check_rv = lambda: None
api.find_rvio = lambda: ""
api.find_shotgrid_asset = lambda plan, h_root: {"id": 4242, "code": plan["asset"]}
frames = os.path.join(base, "frames")


def fake_playblast(plan, count, objects=None, camera=None):
    os.makedirs(frames, exist_ok=True)
    return frames, []


api.playblast_frames = fake_playblast


class FakeSG(object):
    def upload_playblast(self, *a, **k):
        return {"id": 1, "type": "Version"}

    def get_connection(self):
        raise RuntimeError("no ShotGrid in the test")


api._shotgrid = lambda: FakeSG()

cmds.file(new=True, force=True)
top = cmds.group(empty=True, name="environment")
land = cmds.group(empty=True, name="landscape", parent=top)
cmds.parent(cmds.polyPlane(name="ground")[0], land)
buildings = cmds.group(empty=True, name="buildings", parent=top)
shed = cmds.group(empty=True, name="shed", parent=buildings)
cmds.parent(cmds.polyCube(name="shedBox")[0], shed)
sets = [cmds.sets(["environment|landscape|ground"], name="landscape_SET"),
        cmds.sets(["environment|buildings"], name="building_SET")]
cmds.sets(sets, name="environment_SET")
scene = os.path.join(shot_scenes, "environment_001.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")

try:
    plan = api.publish(scene, H, SC, env.ENV_CODE, target=("environment", "hillShed"))
    error = None
except Exception as e:      # noqa: BLE001
    import traceback
    traceback.print_exc()
    plan, error = None, str(e)
check("hillShed publishes to Google Drive (no 'No folder ... on the H drive')", plan and not error)
names = store.names()
print("    on Drive:", [n for n in names if "hillShed" in n and "workspace" not in n])
check("the environment publish is on Drive in scenes\\model\\e131988\\",
      os.path.join(FILM, "maya", "assets", "environment", "hillShed", "scenes", "model", "e131988",
                   "hillShed_e131988_model_v001.ma") in names)
check("nothing of the publish left on scratch",
      not os.path.exists(os.path.join(SC, api.STAGING_FOLDER)))

hfs.use_cloud(None)
shutil.rmtree(base, ignore_errors=True)
print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
