r"""Headless test: an FX publish with caches to H on Google Drive, and Build
bringing them back on an empty scratch (user 2026-12-03: "check if the FX
caches publish is working"). A pretend Google Drive; ShotGrid is faked.

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/publishDev/test_cloudFx_mayapy.py
"""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, d) for d in ("publishDev", "buildDev", "storageDev")]
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import maya.mel as mel
import publishTool_api as api
import publishTool_camera as cam
import publishTool_anim as anim
import buildTool_api as build
import pipeEnv, hfs
from fake_gdrive import FakeDriveStore

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


base = tempfile.mkdtemp(prefix="cloudfx_")
SC, S2, H, FILM, LOGIN = (os.path.join(base, "S"), os.path.join(base, "S2"), "gdrive:HFOLDER",
                          "NWF_SHF", "e131988")
shot_rel = [FILM, "maya", "sequences", "SEQ010", "SEQ010_120"]
store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
store.put([FILM, "pipeline.json"], b'{"shotgrid_project_id": 91}')
store.put(shot_rel + ["workspace.mel"], b"//")
_cfg = os.path.join(base, "pipeline_config.json")
api._config_path = lambda: _cfg
api.set_root(api.SCRATCH, SC)
api.save_config(dict(api.load_config(), h_drive_root=H, publish_as=LOGIN))
os.environ.pop(pipeEnv.VAR, None)
os.makedirs(os.path.join(SC, *shot_rel, "scenes", "fx"))
api.who = lambda: LOGIN
api.artist_name = lambda l: "Test Person"
api.check_rv = lambda: None
api.find_rvio = lambda: None
asked = []


class FakeConn(object):
    def update(self, *a):
        pass


class FakeSG(object):
    def get_connection(self):
        return FakeConn()

    def upload_playblast(self, *a, **k):
        return {"type": "Version", "id": 77}


api._shotgrid = lambda: FakeSG()
cam.find_shotgrid_shot = lambda plan, h: {"type": "Shot", "id": 1185, "code": "SEQ010_120"}
api.approved_tasks = lambda shot: {}
api.task_on = lambda shot, name: asked.append(name) or {"type": "Task", "id": 9, "content": name}
cam.shot_edit_range = lambda sg, shot: {"source": "shot", "cutIn": 0, "cutOut": 9,
                                        "cutDuration": 10}
for plugin in ("AbcImport", "AbcExport", "mayaUsdPlugin"):
    cmds.loadPlugin(plugin, quiet=True)

# A simulated dress on a moving body.
cmds.file(new=True, force=True)
body = cmds.polyCube(name="body", w=1, h=2, d=1)[0]
cmds.setKeyframe(body + ".tx", time=990, value=0)
cmds.setKeyframe(body + ".tx", time=1015, value=3)
dress = cmds.polyCylinder(name="scoutDress_sim", r=0.8, h=1, sx=12, sy=4)[0]
for node, command in ((dress, "createNCloth 0;"), (body, "makeCollideNCloth;")):
    cmds.select(node)
    try:
        mel.eval(command)
    except RuntimeError:
        pass
png = os.path.join(SC, *shot_rel, "sourceimages", "silk.png")
os.makedirs(os.path.dirname(png))
open(png, "wb").write(b"silk")
silk = cmds.shadingNode("lambert", asShader=True, name="silk_MTL")
sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="silkSG")
cmds.connectAttr(silk + ".outColor", sg + ".surfaceShader")
f = cmds.shadingNode("file", asTexture=True, name="silk_file")
cmds.setAttr(f + ".fileTextureName", png.replace("\\", "/"), type="string")
cmds.connectAttr(f + ".outColor", silk + ".color")
cmds.sets(dress, edit=True, forceElement=sg)
cmds.playbackOptions(minTime=1001, maxTime=1010)
scene = os.path.join(SC, *shot_rel, "scenes", "fx", "fx_001.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")

plan = anim.publish_anim(scene, H, SC, [dress], publish_for=anim.FX_CODE,
                         caches=["abc", "usd"], roll=(5, 2))
names = store.names()
print("    on Drive:", [os.path.basename(n) for n in names if "\\fx\\" in n])
for ext, folder in ((".abc", "alembic"), (".usd", "usd")):
    for e in (ext, ".json"):
        check("FX %s cache on Drive (%s)" % (folder, e), os.path.join(
            *shot_rel, "cache", folder, "fx", LOGIN,
            "SEQ010_120_scoutDresssim_fx_v001" + e) in names)
check("its shot file is in scenes\\fx", os.path.join(
    *shot_rel, "scenes", "fx", LOGIN, "SEQ010_120_e131988_fx_v001.ma") in names)
check("its Version goes on the VFX task", asked[-1:] == ["VFX"])
check("nothing left in staging", not os.path.isdir(os.path.join(SC, api.STAGING_FOLDER))
      or not os.listdir(os.path.join(SC, api.STAGING_FOLDER)))

again = anim.publish_anim(scene, H, SC, [dress], publish_for=anim.FX_CODE, caches=["abc"],
                          roll=(5, 2))
check("the next FX publish is v002, v001 untouched", again["version"] == 2)

# Lighting on an empty scratch.
cmds.file(new=True, force=True)
api.set_root(api.SCRATCH, S2)
os.environ.pop(pipeEnv.VAR, None)
hfs.look_again()
shot2 = os.path.join(S2, *shot_rel)
os.makedirs(os.path.join(shot2, "scenes", "lighting"))
open(os.path.join(shot2, "workspace.mel"), "w").write("")
cmds.file(rename=os.path.join(shot2, "scenes", "lighting", "light.ma"))
cmds.file(save=True, type="mayaAscii")
items = [p for p in build.shot_items(H, FILM, "SEQ010", "SEQ010_120", "fx")
         if p.get("kind") == "cache"]
check("Build lists FX's Alembic and USD caches from Drive",
      sorted(p["format"] for p in items) == ["abc", "usd"])
abc = [p for p in items if p["format"] == "abc"][0]
done, warning, _ = build.build_asset(shot2, abc, abc["latest"])
print("   ", done, warning)
node = (cmds.ls(type="AlembicNode") or [None])[0]
check("the Alembic builds from this scratch", node and "gdrive" not in
      cmds.getAttr(node + ".abc_File")
      and os.path.isfile(os.path.expandvars(cmds.getAttr(node + ".abc_File"))))
check("with the preroll and post-roll (996-1012)", node and
      (cmds.getAttr(node + ".startFrame"), cmds.getAttr(node + ".endFrame")) == (996, 1012))
paths = [cmds.getAttr(n + ".fileTextureName") for n in cmds.ls(type="file")]
print("    textures:", paths)
check("wearing its look: texture on this scratch", paths and not warning and all(
    os.path.isfile(os.path.expandvars(p)) and "gdrive" not in p and SC + "\\" not in
    os.path.normpath(os.path.expandvars(p)) for p in paths))
usd = [p for p in items if p["format"] == "usd"][0]
dest, _ = build.copy_published(usd["versions"][usd["latest"]], build.maya_dir_of_shot(shot2))
files, missing = build.usd_files(dest)
check("the USD cache comes down with its texture, nothing missing",
      not missing and any("silk" in os.path.basename(x) for x in files))

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.stdout.flush()
os._exit(0 if all(ok) else 1)
