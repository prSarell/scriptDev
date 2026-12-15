r"""Headless test: Publish builds the publish on scratch and only sends the
finished files to H (PIPE_RULES rule 14, user 2026-11-30: "we don't want any
work done on H drive. All work gets done on the scratch").

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/publishDev/test_publishOnScratch_mayapy.py

Throwaway folders in %TEMP% and a throwaway drive-settings file; never
touches the real H drive, scratch drive or Maya prefs.
"""
import os, sys, stat, shutil, tempfile

import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, "publishDev"), os.path.join(DEV, "buildDev")]
import publishTool_api as api
import publishTool_textures as tex

base = tempfile.mkdtemp(prefix="pubscratch_")
H, S = os.path.join(base, "H"), os.path.join(base, "S")
FILM = "NWF_SHF"
_cfg = os.path.join(base, "pipeline_config.json")
api._config_path = lambda: _cfg
api.set_root(api.H_DRIVE, H)
api.set_root(api.SCRATCH, S)
api.save_config(dict(api.load_config(), publish_as="scout"))
results = []


def check(name, ok):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name)


def under(path, root):
    p, r = os.path.normcase(os.path.normpath(path)), os.path.normcase(os.path.normpath(root))
    return p == r or p.startswith(r + os.sep)


def h_files():
    return sorted(os.path.relpath(os.path.join(d, f), H) for d, _, fs in os.walk(H)
                  for f in fs if "_pipeStats" not in d)   # each publish's stats record


staging_parent = os.path.join(S, api.STAGING_FOLDER)

# --- reroot / on_h -----------------------------------------------------------
plan = {"dest": os.path.join(H, FILM, "a.ma"), "other": os.path.join(S, "x"),
        "nested": {"pair": (os.path.join(H, FILM, "b.abc"), os.path.join(H, FILM, "b.json"))},
        "list": [os.path.join(H, FILM, "c.json"), "not a path"],
        "lookalike": H + "2" + os.sep + "z.ma"}
inner = plan["nested"]
api.reroot(plan, H, os.path.join(S, "stage"))
check("reroot moves H paths, nested and in place",
      plan["dest"] == os.path.join(S, "stage", FILM, "a.ma")
      and inner["pair"][1] == os.path.join(S, "stage", FILM, "b.json")
      and plan["list"] == [os.path.join(S, "stage", FILM, "c.json"), "not a path"])
check("reroot leaves scratch paths and look-alike folders alone",
      plan["other"] == os.path.join(S, "x") and plan["lookalike"] == H + "2" + os.sep + "z.ma")

# --- a model, textured -------------------------------------------------------
asset_s = os.path.join(S, FILM, "maya", "assets", "prop", "backpack")
os.makedirs(os.path.join(H, FILM, "maya", "assets", "prop", "backpack", "scenes"))
os.makedirs(os.path.join(asset_s, "scenes"))
os.makedirs(os.path.join(asset_s, "sourceimages"))
open(os.path.join(asset_s, "workspace.mel"), "w").write("")
open(os.path.join(asset_s, "sourceimages", "cloth.png"), "wb").write(b"png")


def model_scene():
    cmds.file(new=True, force=True)
    cmds.workspace(asset_s, openWorkspace=True)
    root = cmds.group(empty=True, name="backpack_geo")
    bag = cmds.parent(cmds.polyCube(name="bag_geo")[0], root)[0]
    sh = cmds.shadingNode("lambert", asShader=True, name="cloth_MTL")
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="clothSG")
    cmds.connectAttr(sh + ".outColor", sg + ".surfaceShader")
    f = cmds.shadingNode("file", asTexture=True, name="cloth_file")
    cmds.setAttr(f + ".fileTextureName", "sourceimages/cloth.png", type="string")
    cmds.connectAttr(f + ".outColor", sh + ".color")
    cmds.sets(bag, edit=True, forceElement=sg)
    scene = os.path.join(asset_s, "scenes", "model_work.ma")
    cmds.file(rename=scene); cmds.file(save=True, type="mayaAscii")
    return scene


# Spy: everything locked or exported while the publish is being made.
locked, during = [], {}
_real_lock = api._lock
api._lock = lambda p: (locked.append(p), _real_lock(p))[1]
_real_export = api._export_model


def spy_export(objects, plan, info):
    during["dest"] = plan["dest"]
    during["h_before"] = h_files()
    return _real_export(objects, plan, info)


api._export_model = spy_export
copy_order = []
_real_copy2 = api.shutil.copy2


class _Shutil(object):
    def __getattr__(self, name):
        return getattr(shutil, name)

    @staticmethod
    def copy2(src, dst, **kw):
        copy_order.append(dst)
        return _real_copy2(src, dst, **kw)


api.hfs.shutil = _Shutil()     # the send to H happens in hfs (storageDev, 2026-12-03)

scene = model_scene()
plan = api.plan_publish(scene, H, S, "model")
h_dest = plan["dest"]
plan["objects"] = ["backpack_geo"]
textures = tex.collect(api._model_roots(plan["objects"]))
with api.Staged(plan, H, S, last=[plan["dest"]]):
    api.export_model_to_h_drive(plan["objects"], plan, scene, textures)
check("made on scratch: the export wrote to the staging folder",
      under(during["dest"], staging_parent) and not under(during["dest"], H))
check("nothing on H while the publish was being made", during["h_before"] == [])
check("every file locked during the export was on scratch",
      locked and all(under(p, S) for p in locked[:-len(plan["sent"])]))
check("afterwards the plan points at H again", plan["dest"] == h_dest
      and plan["textures"]["folder"].startswith(H))
check("the scene file and its texture are on H",
      os.path.isfile(h_dest) and os.path.isfile(os.path.join(plan["textures"]["folder"],
                                                             "cloth.png")))
check("sent files are locked (read-only) on H",
      all(not os.access(p, os.W_OK) for p in plan["sent"]))
check("the published scene was the last file copied to H",
      os.path.normcase([p for p in copy_order if "_pipeStats" not in p][-1])
      == os.path.normcase(h_dest))
check("the staging folder is gone from scratch", not os.path.exists(staging_parent))
cmds.file(new=True, force=True)
cmds.file(h_dest, open=True, force=True)
p = cmds.getAttr("cloth_file.fileTextureName")
check("the published file's texture path is the portable $PIPE_SCRATCH one, not staging",
      p.startswith("$PIPE_SCRATCH/NWF_SHF/maya/publish/assets/prop/backpack/sourceimages/")
      and api.STAGING_FOLDER not in p)

# --- a failure while making it: nothing on H ---------------------------------
api._export_model = _real_export
before = h_files()
scene = model_scene()
plan = api.plan_publish(scene, H, S, "model")
plan["objects"] = ["backpack_geo"]
textures = tex.collect(api._model_roots(plan["objects"]))
try:
    with api.Staged(plan, H, S, last=[plan["dest"]]):
        api.export_model_to_h_drive(plan["objects"], plan, scene, textures)
        raise RuntimeError("export broke")
    failed = False
except RuntimeError:
    failed = True
check("a failed publish raises", failed)
check("a failed publish leaves nothing new on H", h_files() == before)
check("a failed publish leaves no staging folder", not os.path.exists(staging_parent))
check("a failed publish's plan points at H again", plan["dest"].startswith(H))

# --- someone published the same version meanwhile: nothing copied ------------
plan = api.plan_publish(scene, H, S, "model")
plan["objects"] = ["backpack_geo"]
textures = tex.collect(api._model_roots(plan["objects"]))
os.makedirs(os.path.dirname(plan["dest"]), exist_ok=True)
open(plan["dest"], "w").write("someone else's")
before = h_files()
try:
    with api.Staged(plan, H, S, last=[plan["dest"]]):
        api.export_model_to_h_drive(plan["objects"], plan, scene, textures)
    refused = False
except api.PublishError as e:
    refused = "Already on the H drive" in str(e)
check("a clash on H refuses, nothing copied, the other file untouched",
      refused and h_files() == before and open(plan["dest"]).read() == "someone else's")
check("a refused publish leaves no staging folder", not os.path.exists(staging_parent))

print("\n%d/%d passed" % (sum(results), len(results)))
for root, dirs, files in os.walk(base):
    for f in files:
        os.chmod(os.path.join(root, f), stat.S_IWRITE)
shutil.rmtree(base, ignore_errors=True)
maya.standalone.uninitialize()
