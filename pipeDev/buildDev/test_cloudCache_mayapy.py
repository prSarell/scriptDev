r"""Headless test: shot caches (Alembic and USD) published to H on Google
Drive and built back with their look (user 2026-12-03: "would you like to
update it before we try?"). A pretend Google Drive, never the real one.

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/buildDev/test_cloudCache_mayapy.py
"""
import os, sys, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, d) for d in ("publishDev", "buildDev", "storageDev")]
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import buildTool_api as api
import publishTool_anim as anim
import publishTool_outputs as outputs
import publishTool_textures as tex
import pipeEnv, hfs
from fake_gdrive import FakeDriveStore

pub, ok = api.pub, []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


base = tempfile.mkdtemp(prefix="cloudcache_")
S, H, FILM, LOGIN = os.path.join(base, "S"), "gdrive:HFOLDER", "NWF_SHF", "e131988"
store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
store.put([FILM, "pipeline.json"], b'{"shotgrid_project_id": 91}')
store.put([FILM, "maya", "sequences", "SEQ010", "SEQ010_120", "workspace.mel"], b"//")
store.put([FILM, "maya", "assets", "character", "scout", "workspace.mel"], b"//")
_cfg = os.path.join(base, "pipeline_config.json")
pub._config_path = lambda: _cfg
pub.set_root(pub.SCRATCH, S)
pub.save_config(dict(pub.load_config(), h_drive_root=H, publish_as=LOGIN))
pub.artist_name = lambda login: "Test Person"
os.environ.pop(pipeEnv.VAR, None)
for plugin in ("AbcImport", "AbcExport", "mayaUsdPlugin"):
    cmds.loadPlugin(plugin, quiet=True)

# -- the rig, with a textured shader, published to Drive --
scout_s = api.asset_folder(S, FILM, "character", "scout")
os.makedirs(os.path.join(scout_s, "scenes"))
open(os.path.join(scout_s, "workspace.mel"), "w").write("")
png = os.path.join(scout_s, "sourceimages", "eye.png")
os.makedirs(os.path.dirname(png))
open(png, "wb").write(b"eye")
cmds.file(new=True, force=True)
cmds.workspace(scout_s, openWorkspace=True)
rig = cmds.group(empty=True, name="scout_rig")
body = cmds.parent(cmds.polyCube(name="body_geo")[0], rig)[0]
ctl = cmds.parent(cmds.circle(name="root_ctl")[0], rig)[0]
cmds.parent(body, ctl)
eye = cmds.shadingNode("lambert", asShader=True, name="eye_MTL")
sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="eyeSG")
cmds.connectAttr(eye + ".outColor", sg + ".surfaceShader")
f = cmds.shadingNode("file", asTexture=True, name="eye_file")
cmds.setAttr(f + ".fileTextureName", "sourceimages/eye.png", type="string")
cmds.connectAttr(f + ".outColor", eye + ".color")
cmds.sets("body_geo", edit=True, forceElement=sg)
cmds.sets(["body_geo"], name=pub.CACHE_SET)
cmds.sets([ctl], name=pub.BODY_CONTROLS_SET)
rig_scene = os.path.join(scout_s, "scenes", "rig_work.ma")
cmds.file(rename=rig_scene)
cmds.file(save=True, type="mayaAscii")
plan = pub.plan_publish(rig_scene, H, S, "rig")
plan.update(objects=["scout_rig"], sg_asset={"type": "Asset", "id": 99}, cache_set=pub.CACHE_SET,
            control_sets={"body": pub.BODY_CONTROLS_SET, "face": None})
plan["set_uuids"] = cmds.ls([pub.CACHE_SET, pub.BODY_CONTROLS_SET], uuid=True)
with pub.Staged(plan, H, S, last=[plan["dest"]]):
    pub.export_rig_to_h_drive(["scout_rig"], plan, rig_scene, tex.collect(["scout_rig"]), [])
check("rig and its look on Drive", any(n.endswith("scout_e131988_rig_v001_look.ma")
                                       for n in store.names()))

# -- the shot: Build the rig, animate, publish both caches to Drive --
shot_s = api.shot_folder(S, FILM, "SEQ010", "SEQ010_120")
os.makedirs(os.path.join(shot_s, "scenes", "anim"))
open(os.path.join(shot_s, "workspace.mel"), "w").write("")
cmds.file(new=True, force=True)
scene = os.path.join(shot_s, "scenes", "anim", "anim_work.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")
found = [p for p in api.list_published(H, FILM) if p["code"] == "rig"][0]
api.build_asset(shot_s, found, found["latest"])
ctl = cmds.ls("*:root_ctl")[0]
cmds.setKeyframe(ctl + ".tx", time=1, value=0)
cmds.setKeyframe(ctl + ".tx", time=10, value=5)
cmds.playbackOptions(minTime=1, maxTime=10)
cmds.file(save=True, type="mayaAscii")
items = anim.classify([ctl])
p = anim.plan_anim(scene, H, S, items, anim.ANIM_CODE)
p["stage"], p["caches"], p["items"] = anim.FINAL, ["abc", "usd"], items
with pub.Staged(p, H, S, last=[p["dest"]]):
    anim.write_anim(items, p, 1, 10, scene)
names = store.names()
print("    on Drive:", [n for n in names if "\\cache\\" in n])
check("Alembic and USD caches on Drive", any("\\cache\\" in n and n.endswith(".abc") for n in names)
      and any("\\cache\\" in n and n.endswith((".usd", ".usdc", ".usda")) for n in names))
check("nothing left in staging", not os.path.isdir(os.path.join(S, pub.STAGING_FOLDER))
      or not os.listdir(os.path.join(S, pub.STAGING_FOLDER)))

# -- someone else's machine: empty scratch --
cmds.file(new=True, force=True)
S2 = os.path.join(base, "S2")
pub.save_config(dict(pub.load_config(), scratch_root=S2))
pub.set_root(pub.SCRATCH, S2)
os.environ.pop(pipeEnv.VAR, None)
hfs.look_again()
shot2 = api.shot_folder(S2, FILM, "SEQ010", "SEQ010_120")
os.makedirs(os.path.join(shot2, "scenes", "lighting"))
open(os.path.join(shot2, "workspace.mel"), "w").write("")
cmds.file(rename=os.path.join(shot2, "scenes", "lighting", "light.ma"))
cmds.file(save=True, type="mayaAscii")
caches = api.list_shot_caches(H, FILM, "SEQ010", "SEQ010_120")
print("    caches:", [(c["asset"], c["code"], os.path.basename(list(c["versions"].values())[0])) for c in caches])
abc = [c for c in caches if list(c["versions"].values())[0].endswith(".abc")][0]
done, warning, _ = api.build_asset(shot2, abc, abc["latest"])
print("   ", done, warning)
check("Alembic built with its look", any("look v001 put on" in d for d in done) and not warning)
node = [n for n in cmds.ls(type="file")][0]
path = cmds.getAttr(node + ".fileTextureName")
check("look's texture is on this scratch, not Drive", "gdrive" not in path
      and os.path.isfile(os.path.expandvars(path)))
geo = cmds.ls("*:body_geo")[0]
cmds.currentTime(10)
check("the cache moves", abs(cmds.xform(geo, q=True, ws=True, t=True)[0] - 5) < 0.01)

usd = [c for c in caches if ".usd" in list(c["versions"].values())[0]]
check("USD cache listed", bool(usd))
source = usd[0]["versions"][usd[0]["latest"]]
dest, _ = api.copy_published(source, api.maya_dir_of_shot(shot2))
files, missing = api.usd_files(dest)
print("    usd files:", [os.path.relpath(x, S2) for x in files], missing)
check("USD cache opens here, nothing missing", os.path.isfile(dest) and not missing)
check("its texture came too", any(x.endswith("eye.png") for x in files))
from pxr import Sdf
check("no Drive path inside the USD",
      "gdrive" not in Sdf.Layer.FindOrOpen(dest.replace("\\", "/")).ExportToString())

# -- a model's USD written with another publish's Drive texture --
cmds.file(new=True, force=True)
cube = cmds.polyCube(name="box")[0]
sh = cmds.shadingNode("lambert", asShader=True)
sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True)
cmds.connectAttr(sh + ".outColor", sg + ".surfaceShader")
f = cmds.shadingNode("file", asTexture=True)
cmds.connectAttr(f + ".outColor", sh + ".color")
cmds.sets(cube, edit=True, forceElement=sg)
tex_h = [n for n in store.names() if n.endswith("eye.png")][0].split("\\")
var_path = "$PIPE_SCRATCH/%s/maya/publish/%s" % (FILM, "/".join(tex_h[2:]))
S3 = os.path.join(base, "S3")
os.environ[pipeEnv.VAR] = S3
cmds.setAttr(f + ".fileTextureName", var_path, type="string")
with outputs._RealTextures([cube], H) as real:
    got = cmds.getAttr(f + ".fileTextureName")
    inside = os.path.isfile(got) and "gdrive" not in got
check("exporters read a Drive texture as a real file", inside)
check("the scene gets its own path back, temp copy removed",
      cmds.getAttr(f + ".fileTextureName") == var_path and not os.path.exists(got))

hfs.use_cloud(None)
cmds.file(new=True, force=True)
shutil.rmtree(base, ignore_errors=True)
print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
