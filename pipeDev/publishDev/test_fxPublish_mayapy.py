# FX publishes from a shot (user, 2026-12-01: "I want to be able to make an
# FX with the dress only"): the simulated mesh alone, nothing keyed on it,
# cached over the whole range (not one frame), into FX's own folders, its
# Version on the shot's VFX task. ShotGrid is faked.
# Run: mayapy test_fxPublish_mayapy.py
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

base = tempfile.mkdtemp(prefix="fxpub_")
H, SC = os.path.join(base, "H"), os.path.join(base, "scratch")
shot_rel = ["NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_120"]
os.makedirs(os.path.join(H, *shot_rel, "scenes"))
os.makedirs(os.path.join(SC, *shot_rel, "scenes", "fx", "scout"))
api.who = lambda: "scout"
api.artist_name = lambda l: "Test Person"
api.check_rv = lambda: None
api.find_rvio = lambda: None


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
tasks_asked = []
api.task_on = lambda shot, name: tasks_asked.append(name) or {"type": "Task", "id": 9,
                                                              "content": name}
anim.cam.shot_edit_range = lambda sg, shot: {"source": "shot", "cutIn": 0, "cutOut": 9,
                                             "cutDuration": 10}

# A body that moves and a "dress" simulated on it: nCloth, nothing keyed on
# the dress itself.
body = cmds.polyCube(name="body", w=1, h=2, d=1)[0]
cmds.setKeyframe(body + ".tx", time=990, value=0)
cmds.setKeyframe(body + ".tx", time=1015, value=3)
dress = cmds.polyCylinder(name="scoutDress_sim", r=0.8, h=1, sx=12, sy=4)[0]
cmds.select(dress)
import maya.mel as mel
try:
    mel.eval("createNCloth 0;")
except RuntimeError:
    pass
cmds.select(body)
try:
    mel.eval("makeCollideNCloth;")
except RuntimeError:
    pass
check("the dress has no keys of its own", not cmds.keyframe(dress, query=True))
cmds.playbackOptions(minTime=1001, maxTime=1010)
scene = os.path.join(SC, *shot_rel, "scenes", "fx", "scout", "fx_001.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")

items = anim.classify([dress])
check("the simulated dress counts as moving (it deforms), not one frame",
      anim.moves(items[0]))
still = cmds.polyCube(name="crate")[0]
check("a plain still prop doesn't", not anim.moves(anim.classify([still])[0]))
cmds.delete(still)

plan = anim.publish_anim(scene, H, SC, [dress], publish_for=anim.FX_CODE,
                         caches=["abc", "usd"], roll=(5, 2))
caches = os.path.join(H, *shot_rel, "cache")
abc = glob.glob(os.path.join(caches, "alembic", "fx", "scout", "*.abc"))
usd = glob.glob(os.path.join(caches, "usd", "fx", "scout", "*.usd"))
print("    ", [os.path.basename(p) for p in abc + usd])
check("FX caches in FX's own folders, named for FX",
      [os.path.basename(p) for p in abc] == ["SEQ010_120_scoutDresssim_fx_v001.abc"]
      and [os.path.basename(p) for p in usd] == ["SEQ010_120_scoutDresssim_fx_v001.usd"])
info = json.load(open(abc[0][:-4] + ".json"))
check("the cache covers the ShotGrid shot plus roll: 996-1012",
      (info["start"], info["end"], info["shot_start"], info["shot_end"]) == (996, 1012, 1001, 1010))
check("its full shot file under scenes\\fx\\<login>",
      os.path.isfile(os.path.join(H, *shot_rel, "scenes", "fx", "scout",
                                  "SEQ010_120_scout_fx_v001.ma")))
contents = glob.glob(os.path.join(H, *shot_rel, "scenes", "fx", "scout", "*_contents.json"))
check("its contents say FX (Build's FX list)", contents
      and json.load(open(contents[0]))["department"] == "fx")
check("the Version goes on the shot's VFX task", tasks_asked[-1:] == ["VFX"]
      and plan["stage"] == anim.FINAL)
check("nothing in Animation's folders", not glob.glob(os.path.join(caches, "*", "anim", "*")))

# --- Build sees FX's caches as FX's (Lighting: Add to list > FX) ------------
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "buildDev"))
import buildTool_api as build
fx = build.shot_items(H, "NWF_SHF", "SEQ010", "SEQ010_120", "fx")
check("Build: FX's items for the shot are the dress caches, as FX's",
      sorted((p["asset"], p["format"], p.get("department")) for p in fx if p.get("kind") == "cache")
      == [("SEQ010_120_scoutDresssim_fx", "abc", "fx"),
          ("SEQ010_120_scoutDresssim_fx_usd", "usd", "fx")]
      and sorted(p["label"] for p in fx if p.get("kind") == "cache")
      == ["scoutDresssim_FX_ABC", "scoutDresssim_FX_USD"])
check("Build: Animation's items for the shot don't include them",
      not [p for p in build.shot_items(H, "NWF_SHF", "SEQ010", "SEQ010_120", "anim")
           if p.get("kind") == "cache"])

# --- Animation's roll on the ShotGrid Shot, for FX (user, 2026-12-01) -------
updates, stored = [], {}


class RollConn(FakeConn):
    def update(self, kind, eid, data):
        updates.append((kind, eid, data))
        stored.update(data)

    def find_one(self, kind, filters, fields):
        return dict(stored)


class RollSG(FakeSG):
    def get_connection(self):
        return RollConn()


api._shotgrid = lambda: RollSG()
check("Animation's roll goes on the Shot's Preroll / Post-roll fields",
      anim.record_roll({"id": 1185}, (30, 10)) is None
      and updates == [("Shot", 1185, {"sg_preroll": 30, "sg_post_roll": 10})])
check("... and reads back for FX", anim.shot_roll({"id": 1185}) == (30, 10))
stored.clear()
check("no roll recorded on the Shot: None", anim.shot_roll({"id": 1185}) is None)
# An Animation caches publish records it; FX's own publish doesn't.
updates[:] = []
anim_scene = os.path.join(SC, *shot_rel, "scenes", "anim", "scout", "anim_001.ma")
os.makedirs(os.path.dirname(anim_scene))
cmds.file(rename=anim_scene)
cmds.file(save=True, type="mayaAscii")
anim.publish_anim(anim_scene, H, SC, [body], caches=["abc"], roll=(30, 10))
check("an Animation caches publish records its roll on the Shot",
      ("Shot", 1185, {"sg_preroll": 30, "sg_post_roll": 10}) in updates)
updates[:] = []
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")
anim.publish_anim(scene, H, SC, [dress], publish_for=anim.FX_CODE, caches=["abc"], roll=(5, 0))
check("an FX publish leaves the Shot's roll alone",
      not [u for u in updates if u[0] == "Shot" and "sg_preroll" in u[2]])

# --- Build: an FX scene's timeline covers Animation's roll ------------------
anim.animation_roll = lambda film, shot, h, seq=None: (30, 10)
anim.shotgrid_shot_range = lambda film, shot, h, seq=None: (1001, 1081)
api.get_root = lambda key: H if key == api.H_DRIVE else SC
shot_dir = os.path.join(SC, *shot_rel)
check("Build in an FX scene: the shot plus Animation's preroll / post-roll (971-1091)",
      (build._roll_range(shot_dir) or ())[:2] == (971, 1091))
cmds.file(rename=anim_scene)
cmds.file(save=True, type="mayaAscii")
check("... not in an Animation scene", build._roll_range(shot_dir) is None)

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.stdout.flush()
os._exit(0 if all(ok) else 1)
