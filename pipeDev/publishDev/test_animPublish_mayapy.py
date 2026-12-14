# Shot animation publish v0 (spec §4 item 6a): what each selected thing is,
# nothing blocked by approval (only caches wait for an approved Final),
# files per stage (Animation / Layout), all or nothing on failure, and the
# camera's stamp. ShotGrid is faked.
# Run: mayapy test_animPublish_mayapy.py
import sys, os, json, glob, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import publishTool_api as api
import publishTool_camera as cam
import publishTool_anim as anim

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="animpub_")
H, SC = os.path.join(base, "H"), os.path.join(base, "scratch")
shot_rel = ["NWF_SHF", "maya", "sequences", "EAP_010", "EAP_010_010"]
os.makedirs(os.path.join(H, *shot_rel, "scenes"))
os.makedirs(os.path.join(SC, *shot_rel, "scenes"))
api.who = lambda: "scout"
api.artist_name = lambda l: "Test Person"
api.check_rv = lambda: None
api.find_rvio = lambda: None

# A real stamped backpack model publish, plus an old unstamped one.
cmds.polyCube(name="backPack_geo")
model = os.path.join(base, "backpack_scout_model_v008.ma")
api.export_model_to_h_drive([], {"dest": model, "h_folder": base, "ext": ".ma", "asset": "backpack",
                                 "asset_type": "prop", "code": "model", "version": 8, "login": "scout",
                                 "sg_asset": {"id": 1577}}, "work.ma")
cmds.file(new=True, force=True)
cmds.polyCube(name="oldThing")
old = os.path.join(base, "oldprop_model_v001.ma")
cmds.file(rename=old)
cmds.file(save=True, type="mayaAscii")

# The shot scene.
cmds.file(new=True, force=True)
cmds.file(model, reference=True, namespace="backpack")
cmds.file(old, reference=True, namespace="oldprop")
cmds.setKeyframe("backpack:backPack_geo.tx", time=1, value=0)     # the model; the pipe group is locked
cmds.setKeyframe("backpack:backPack_geo.tx", time=10, value=5)
ball = cmds.polySphere(name="ball")[0]
cmds.setKeyframe(ball + ".ty", time=1, value=0)
cmds.setKeyframe(ball + ".ty", time=10, value=3)
cmds.polyCube(name="rock")
cmds.rename(cmds.camera()[0], "camera1")
cmds.playbackOptions(minTime=1, maxTime=10)
scene = os.path.join(SC, *shot_rel, "scenes", "anim_001.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")
objs = ["backpack:backPack_geo", "ball", "rock"]

# -- what each thing is ---------------------------------------------------
items = anim.classify(objs)
by = dict((i["name"], i) for i in items)
check("geo inside the backpack -> the published backpack model",
      by.get("backpack", {}).get("kind") == "model" and by["backpack"]["stamp"].get("sgAssetId") == 1577)
check("backpack keyed, ball keyed, rock not",
      by["backpack"]["animated"] and by["ball"]["animated"] and not by["rock"]["animated"])
check("ball and rock are made in the shot", by["ball"]["kind"] == by["rock"]["kind"] == "shot")
check("labels read well", by["backpack"]["label"] == "backpack (model v008, keyed)")
for sel, words, label in ((["camera1"], "Camera row", "a camera is refused"),
                          (["oldprop:oldThing"], "before the pipe stamp", "unstamped reference is refused"),
                          ([], "Select what you animated", "nothing selected is refused"),
                          (["gone"], "Not in the scene any more", "a deleted object is refused")):
    try:
        anim.classify(sel)
        check(label, False)
    except api.PublishError as e:
        check(label, words in str(e))

# -- fake ShotGrid --------------------------------------------------------
updates = []


class FakeConn(object):
    def update(self, t, i, data):
        updates.append((t, i, data))


class FakeSG(object):
    def get_connection(self):
        return FakeConn()

    def upload_playblast(self, *a, **k):
        return {"type": "Version", "id": 55}


api._shotgrid = lambda: FakeSG()
cam.find_shotgrid_shot = lambda plan, h: {"type": "Shot", "id": 2560, "code": "EAP_010_010"}
approvals = {}
api.approved_tasks = lambda shot: approvals
TASKS = {"layout": 10, "blocking": 11, "final": 12}
api.task_on = lambda shot, name: {"type": "Task", "id": TASKS[name.lower()], "content": name}
# Each stage's publishes in the person's folder for it (spec 4g).
h_scenes = os.path.join(H, *shot_rel, "scenes", "anim", "scout")
h_layout = os.path.join(H, *shot_rel, "scenes", "layout", "scout")
caches = os.path.join(H, *shot_rel, "cache", "alembic", "anim", "scout")   # per person
usd_caches = os.path.join(H, *shot_rel, "cache", "usd", "anim", "scout")


def frames_left():
    return glob.glob(os.path.join(SC, *(shot_rel + ["images", "publish", "**", "*.jpg"])), recursive=True)


def listing(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


# -- no cache ticked: publishes (iterative), no caches ----------------------
plan = anim.publish_anim(scene, H, SC, objs)
names = listing(h_scenes)
check("no caches ticked: full file + keys/map for keyed items", names == [
    "EAP_010_010_scout_anim_v001.ma", "EAP_010_010_scout_anim_v001_contents.json",
    "EAP_010_010_scout_backpack_anim_v001.json", "EAP_010_010_scout_backpack_anim_v001.ma",
    "EAP_010_010_scout_ball_anim_v001.json", "EAP_010_010_scout_ball_anim_v001.ma"])
check("no caches ticked: no caches", not listing(caches) and plan["stage"] == "animation")
check("every publish makes a ShotGrid Version", plan["sg_version"] == {"type": "Version", "id": 55})
_first, _last = plan["movie_range"]
check("the movie's frames go on its Version (the edit's cut points need them)",
      ("Version", 55, {"sg_first_frame": _first, "sg_last_frame": _last,
                       "frame_count": _last - _first + 1,
                       "frame_range": "%d-%d" % (_first, _last)}) in updates
      and _first == int(cmds.playbackOptions(q=True, minTime=True)))
_movs = tempfile.mkdtemp()
_clip = os.path.join(_movs, "EAP_010_010.mp4")
open(_clip, "wb").write(b"movie")
anim.record_movie_for_edit(_movs, "EAP_010_010", _clip, {"id": 55, "code": "v"}, [990, 1020])
check("the movie copied for the edit is recorded with its Version and first frame",
      json.load(open(os.path.join(_movs, ".pulled.json")))["EAP_010_010"]
      == {"version": 55, "code": "v", "size": 5, "first": 990})
m = json.load(open(os.path.join(h_scenes, "EAP_010_010_scout_backpack_anim_v001.json")))
check("keys map: names without namespace, stamp and stage recorded",
      list(m["curves"].values()) == [["backPack_geo", "translateX"]]
      and m["asset"]["sgAssetId"] == 1577 and m["namespace"] == "backpack" and m["stage"] == "animation")
text = open(os.path.join(h_scenes, "EAP_010_010_scout_backpack_anim_v001.ma")).read()
check("keys file holds the curve", "animCurveTL" in text and "backpack__backPack_geo_translateX" in text)
check("Animation Version goes on the Final task (for approval)",
      ("Version", 55, {"sg_task": {"type": "Task", "id": 12}}) in updates)
approvals = {"final": {"type": "Task", "id": 12}}
plan2 = anim.publish_anim(scene, H, SC, objs)
check("an approved Final no longer triggers caches (it's the tick)",
      not listing(caches) and plan2["stage"] == "animation")
names = listing(h_scenes)
check("scene untouched: no leftover curve copies", not cmds.ls("*__*", type="animCurve"))
check("no frames left on scratch", not frames_left())
check("all published files read-only", all(not os.access(os.path.join(h_scenes, n), os.W_OK) for n in names))

# -- ABC + USD ticked: a cache per item in each, a Final publish -----------
approvals = {}
# The ball wears a texture from the animator's scratch drive (2026-11-30: USD
# caches came in untextured, their textures at the publisher's D:\ paths).
ball_png = os.path.join(SC, "ball_paint.png")
open(ball_png, "wb").write(b"png")
_mat = cmds.shadingNode("lambert", asShader=True, name="ballPaint_MTL")
_sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="ballPaint_SG")
cmds.connectAttr(_mat + ".outColor", _sg + ".surfaceShader")
_file = cmds.shadingNode("file", asTexture=True, name="ballPaint_file")
cmds.setAttr(_file + ".fileTextureName", ball_png.replace("\\", "/"), type="string")
cmds.connectAttr(_file + ".outColor", _mat + ".color")
cmds.sets("ball", edit=True, forceElement=_sg)
# The rock wears a published asset's texture, through Build's scratch copy
# (on pipe: the cache points at the published one, nothing copied again).
_rel = ["NWF_SHF", "maya", "assets", "prop", "rock", "sourceimages", "scout", "rock_model_v001"]
for _root in (os.path.join(H, *_rel), os.path.join(SC, *(_rel[:2] + ["publish"] + _rel[2:]))):
    os.makedirs(_root)
    open(os.path.join(_root, "rock.png"), "wb").write(b"png")
_rmat = cmds.shadingNode("lambert", asShader=True, name="rockPaint_MTL")
_rsg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="rockPaint_SG")
cmds.connectAttr(_rmat + ".outColor", _rsg + ".surfaceShader")
_rfile = cmds.shadingNode("file", asTexture=True, name="rockPaint_file")
cmds.setAttr(_rfile + ".fileTextureName", os.path.join(_root, "rock.png").replace("\\", "/"),
             type="string")
cmds.connectAttr(_rfile + ".outColor", _rmat + ".color")
cmds.sets("rock", edit=True, forceElement=_rsg)
cmds.file(save=True, force=True)
plan = anim.publish_anim(scene, H, SC, objs, caches=["usd", "abc"])
check("caches ticked: the publish is final", plan["stage"] == "final" and plan["version"] == 3
      and plan["caches"] == ["abc", "usd"] and plan["final"])
check("final: one Alembic per item, the static one too, each with its .json", listing(caches) == [
    "EAP_010_010_backpack_anim_v003.abc", "EAP_010_010_backpack_anim_v003.json",
    "EAP_010_010_ball_anim_v003.abc", "EAP_010_010_ball_anim_v003.json",
    "EAP_010_010_rock_anim_v003.abc", "EAP_010_010_rock_anim_v003.json"])
info = json.load(open(os.path.join(caches, "EAP_010_010_backpack_anim_v003.json")))
check("cache .json: the item and the asset version it came from",
      info["item"] == "backpack" and info["kind"] == "model" and info["version"] == 3
      and info["asset"]["sgAssetId"] == 1577 and info["asset"]["version"] == 8
      and info["format"] == "abc")
print("    ", listing(usd_caches))
check("USD: one per item, each with its .json (the textured ball, its textures)",
      [n for n in listing(usd_caches) if not n.endswith("_textures")] == [
    "EAP_010_010_backpack_anim_v003.json", "EAP_010_010_backpack_anim_v003.usd",
    "EAP_010_010_ball_anim_v003.json", "EAP_010_010_ball_anim_v003.usd",
    "EAP_010_010_rock_anim_v003.json", "EAP_010_010_rock_anim_v003.usd"]
      and "EAP_010_010_ball_anim_v003_textures" in listing(usd_caches))
from pxr import Usd, UsdShade, Sdf
_ball = Usd.Stage.Open(os.path.join(usd_caches, "EAP_010_010_ball_anim_v003.usd"))
_paths = [a.Get().path for p in _ball.Traverse() for a in p.GetAttributes()
          if a.GetTypeName() == Sdf.ValueTypeNames.Asset and a.Get() and a.Get().path]
check("USD cache: its texture copied beside it and pointed at relatively",
      _paths == ["./EAP_010_010_ball_anim_v003_textures/ball_paint.png"]
      and os.path.isfile(os.path.join(usd_caches, "EAP_010_010_ball_anim_v003_textures",
                                      "ball_paint.png")))
_rock = Usd.Stage.Open(os.path.join(usd_caches, "EAP_010_010_rock_anim_v003.usd"))
_rpaths = [a.Get().path for p in _rock.Traverse() for a in p.GetAttributes()
           if a.GetTypeName() == Sdf.ValueTypeNames.Asset and a.Get() and a.Get().path]
check("USD cache: an already-published texture is pointed at where it's published, "
      "not copied again", _rpaths == ["../../../../../../../assets/prop/rock/sourceimages/"
                                      "scout/rock_model_v001/rock.png"]
      and "EAP_010_010_rock_anim_v003_textures" not in listing(usd_caches)
      and os.path.isfile(os.path.normpath(os.path.join(usd_caches, _rpaths[0]))))
_mat = [UsdShade.Material(p) for p in _ball.Traverse() if p.IsA(UsdShade.Material)
        and "ballPaint" in p.GetName()]
_src = _mat and _mat[0].GetSurfaceOutput().GetConnectedSources()[0]
check("USD cache: a UsdPreviewSurface the viewport can draw",
      _src and UsdShade.Shader(_src[0].source.GetPrim()).GetIdAttr().Get() == "UsdPreviewSurface")
check("USD .json says usd", json.load(open(os.path.join(
    usd_caches, "EAP_010_010_ball_anim_v003.json")))["format"] == "usd")
from pxr import Usd, UsdGeom
stage = Usd.Stage.Open(os.path.join(usd_caches, "EAP_010_010_ball_anim_v003.usd"))
balls = [p for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]
y = [UsdGeom.BBoxCache(t, ["default", "render"]).ComputeWorldBound(stage.GetPseudoRoot())
     .ComputeAlignedRange().GetMax()[1] for t in (1, 10)]
check("USD ball: a mesh, frames 1-10, moves 3 units",
      balls and stage.GetStartTimeCode() == 1 and stage.GetEndTimeCode() == 10
      and abs((y[1] - y[0]) - 3) < 0.05)
rock = Usd.Stage.Open(os.path.join(usd_caches, "EAP_010_010_rock_anim_v003.usd"))
check("USD static rock: one frame", rock.GetStartTimeCode() == rock.GetEndTimeCode())
check("USD caches read-only", not os.access(os.path.join(
    usd_caches, "EAP_010_010_ball_anim_v003.usd"), os.W_OK))
cmds.file(new=True, force=True)
cmds.loadPlugin("AbcImport", quiet=True)
cmds.AbcImport(os.path.join(caches, "EAP_010_010_ball_anim_v003.abc"), mode="import")
cmds.currentTime(1)
y1 = cmds.exactWorldBoundingBox("ball")[1]
cmds.currentTime(10)
y10 = cmds.exactWorldBoundingBox("ball")[1]
check("ball cache moves 3 units over the shot", abs((y10 - y1) - 3) < 0.05)
cmds.file(scene, open=True, force=True)

# -- a failure part way leaves nothing behind -----------------------------
real = anim.export_cache


def flaky(item, path, s, e):
    if item["name"] == "rock":
        raise RuntimeError("disk full")
    real(item, path, s, e)


anim.export_cache = flaky
before = listing(h_scenes), listing(caches), listing(usd_caches)
try:
    anim.publish_anim(scene, H, SC, objs, caches=["abc", "usd"])
    check("failed publish raised", False)
except RuntimeError:
    check("failed publish raised", True)
check("failed publish: nothing new on the H drive, USD caches too",
      (listing(h_scenes), listing(caches), listing(usd_caches)) == before)
check("failed publish: no frames left", not frames_left())
anim.export_cache = real

# -- Layout: same as animation, on the Layout task, never caches ----------
caches_before = listing(caches), listing(usd_caches)
updates[:] = []
plan = anim.publish_anim(scene, H, SC, objs, publish_for=anim.LAYOUT_CODE, caches=["abc", "usd"])
layout_files = [n for n in listing(h_layout) if "_layout_" in n]
check("Layout publish: own series, full file + keys for keyed items", layout_files == [
    "EAP_010_010_scout_backpack_layout_v001.json", "EAP_010_010_scout_backpack_layout_v001.ma",
    "EAP_010_010_scout_ball_layout_v001.json", "EAP_010_010_scout_ball_layout_v001.ma",
    "EAP_010_010_scout_layout_v001.ma", "EAP_010_010_scout_layout_v001_contents.json"])
check("Layout publish: no caches, even ticked",
      (listing(caches), listing(usd_caches)) == caches_before and not plan["caches"])
check("Layout publish: Version linked to the Layout task",
      ("Version", 55, {"sg_task": {"type": "Task", "id": 10}}) in updates)
try:
    anim.plan_anim(scene, H, SC, publish_for="lighting")
    check("Lighting isn't built yet", False)
except api.PublishError as e:
    check("Lighting isn't built yet", "aren't built yet" in str(e))

# -- cameras aren't blocked either ----------------------------------------
approvals = {}
updates[:] = []
plan = cam.publish_camera(scene, H, SC, camera="camera1")
check("camera publishes with nothing approved, Version on the Layout task",
      os.path.isfile(plan["dest"]) and ("Version", 55, {"sg_task": {"type": "Task", "id": 10}}) in updates)
check("a camera published for Layout goes in scenes/layout/<login>",
      os.path.dirname(plan["dest"]) == h_layout)

# -- a camera published from Animation says so ----------------------------
plan = cam.publish_camera(scene, H, SC, camera="camera1", publish_for=anim.ANIM_CODE)
m = json.load(open(plan["map_dest"]))
check("camera map records it came from animation", m["published_from"] == "anim")
check("a camera published for Animation goes in scenes/anim/<login>",
      os.path.dirname(plan["dest"]) == h_scenes)
cmds.file(new=True, force=True)
cmds.file(plan["dest"], open=True, force=True)
grp = cam.camera_group_name(plan["shot"])      # the stamp is on the camera group (2026-10-20)
stamp = dict((a, cmds.getAttr(grp + "." + a)) for a in cmds.listAttr(grp, userDefined=True) or [])
print("   camera stamp:", stamp)
check("published camera carries the pipe stamp, from animation",
      stamp.get("pipe_publishedFrom") == "anim" and stamp.get("pipe_sgShotId") == 2560
      and stamp.get("pipe_department") == "cam" and stamp.get("pipe_version") == plan["version"])
check("camera stamp locked", cmds.getAttr(grp + ".pipe_publishedFrom", lock=True))

# -- camera + animation from one scene: one movie, one Version (2026-10-28) --
cmds.file(scene, open=True, force=True)
uploads, blasts = [], []
FakeSG.upload_playblast = lambda self, *a, **k: uploads.append(k) or {"type": "Version", "id": 56}
real_blast = api.playblast_frames
api.playblast_frames = lambda plan, n, objects=None, camera=None: (
    blasts.append(camera) or real_blast(plan, n, objects=objects, camera=camera))
cam_before = len(cam.published_camera_versions(H, shot_rel, "EAP_010_010", "scout"))
plan = anim.publish_anim(scene, H, SC, objs, camera="camera1")
cp = plan["camera_plan"]
check("camera + anim: one playblast, through the camera, one Version",
      len(blasts) == 1 and blasts[0].split("|")[-1] == "camera1" and len(uploads) == 1
      and plan["sg_version"] == {"type": "Version", "id": 56})
check("camera + anim: the camera's own files, next camera version",
      cp["version"] == cam_before + 1
      and all(os.path.isfile(cp[k]) for k in ("dest", "keys_dest", "map_dest"))
      and cp["dest"] in plan["written"])
check("camera + anim: the anim files too", any(n.endswith("_ball_anim_v%03d.ma" % plan["version"])
                                               for n in listing(h_scenes)))
check("camera + anim: the Version's notes list the camera",
      "Camera v%03d" % cp["version"] in (uploads[0].get("notes") or str(uploads[0])))
# -- preroll / post-roll (user, 2026-12-01): only the caches get the frames --
check("roll: preroll back to frame 1 is fine, before it refused",
      anim.check_roll((1000, 0), 1001) == (1000, 0))
try:
    anim.check_roll((1001, 0), 1001)
    check("roll: preroll before frame 1 refused", False)
except api.PublishError as e:
    check("roll: preroll before frame 1 refused", "1000 frames at most" in str(e))
cmds.playbackOptions(minTime=5, maxTime=10)
cmds.file(save=True, force=True)
plan = anim.publish_anim(scene, H, SC, objs, caches=["abc"], roll=(3, 2))
_info = json.load(open(os.path.join(caches, "EAP_010_010_ball_anim_v%03d.json" % plan["version"])))
check("roll: the cache covers the preroll and post-roll, its .json says which is the shot",
      (_info["start"], _info["end"], _info["shot_start"], _info["shot_end"],
       _info["preroll"], _info["postroll"]) == (2, 12, 5, 10, 3, 2))
_abc = os.path.join(caches, "EAP_010_010_ball_anim_v%03d.abc" % plan["version"])
cmds.loadPlugin("AbcImport", quiet=True)
cmds.file(new=True, force=True)
cmds.AbcImport(_abc.replace("\\", "/"), mode="import")
_node = cmds.ls(type="AlembicNode")[0]
check("roll: the Alembic's frames are 2-12",
      (round(cmds.getAttr(_node + ".startFrame")), round(cmds.getAttr(_node + ".endFrame"))) == (2, 12))
check("roll: no edit range on ShotGrid -> the timeline is the shot, the note says so",
      "Caches 2-12: shot 5-10 (timeline), preroll 3, post-roll 2"
      in (uploads[-1].get("notes") or str(uploads[-1])))
check("... and the Publish window warns", any("no edit range" in w for w in plan["warnings"]))
# The edit on ShotGrid is the shot (2026-12-01: "the tool needs to not depend
# on the framerange in the scene"): 4 frames in the edit -> 1001-1004,
# whatever the timeline shows.
cmds.file(scene, open=True, force=True)
real_edit = anim.cam.shot_edit_range
anim.cam.shot_edit_range = lambda sg, shot: {"source": "shot", "cutIn": 0, "cutOut": 3,
                                             "cutDuration": 4}
cmds.playbackOptions(minTime=990, maxTime=1020)
cmds.file(save=True, force=True)
plan = anim.publish_anim(scene, H, SC, objs, caches=["abc"], roll=(3, 2))
anim.cam.shot_edit_range = real_edit
_info = json.load(open(os.path.join(caches, "EAP_010_010_ball_anim_v%03d.json" % plan["version"])))
check("roll: the shot from the ShotGrid edit, not the timeline (990-1020)",
      (_info["start"], _info["end"], _info["shot_start"], _info["shot_end"])
      == (998, 1006, 1001, 1004) and not any("no edit range" in w for w in plan["warnings"]))
check("... the note says ShotGrid edit",
      "Caches 998-1006: shot 1001-1004 (ShotGrid edit), preroll 3, post-roll 2"
      in (uploads[-1].get("notes") or str(uploads[-1])))
check("edit_shot_range: no edit -> None; cut 0-80 -> 1001-1081",
      anim.edit_shot_range({"source": "none"}) is None
      and anim.edit_shot_range({"source": "shot", "cutIn": 0, "cutOut": 80}) == (1001, 1081))
check("edit_shot_range: an edit with the shot's own frames -> those frames (not from 1001)",
      anim.edit_shot_range({"source": "cut", "shotFrames": True, "cutIn": 1075, "cutOut": 1140,
                            "cutDuration": 66}) == (1075, 1140))
cmds.file(scene, open=True, force=True)
cmds.playbackOptions(minTime=1, maxTime=10)
cmds.file(save=True, force=True)

real_write = anim.write_anim
def broken(*a):
    raise RuntimeError("disk full")
anim.write_anim = broken
before = listing(h_scenes)
try:
    anim.publish_anim(scene, H, SC, objs, camera="camera1")
    check("camera + anim failure raised", False)
except RuntimeError:
    check("camera + anim failure: nothing new on H, camera files too", listing(h_scenes) == before)
anim.write_anim = real_write
api.playblast_frames = real_blast
print("%d/%d passed" % (sum(ok), len(ok)))
