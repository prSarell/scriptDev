# Build lists per department (spec §4o, DECIDED 2026-11-30): a
# department's list is what its newest publish of the shot holds (the
# <published>_contents.json beside it); the open scene gets the list of the
# department whose folder it's saved in, and only that. Load list adds the
# picked department's list for the picked shot, taken the way the scene's
# department takes it: Layout/Animation get rigs, Lighting/FX get the caches
# in their place, Creature gets both. Build writes no list to H, and the old
# saved lists (build_list.json, <department>.json) are no longer read.
# Run: mayapy test_buildDeptLists_mayapy.py
import sys, os, json, stat, shutil, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "publishDev")]
from PySide6 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import buildTool_api as api
import buildTool_ui as ui
# Every cache format offered (Build's Caches ticks, 2026-12-01).
cmds.optionVar(stringValue=(ui.BuildShotTab.FORMATS_VAR, "abc,usd,fbx"))
import pipePicker as picker
import pipeEnv

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="builddeptlists_")
H, SC = os.path.join(base, "H"), os.path.join(base, "scratch")
FILM, SEQ, SHOT, OTHER, LOGIN = "NWF_SHF", "SEQ010", "SEQ010_120", "SEQ010_130", "scout"
_cfg = os.path.join(base, "pipeline_config.json")
api.pub._config_path = lambda: _cfg
api.pub.set_root(api.pub.H_DRIVE, H)
api.pub.set_root(api.pub.SCRATCH, SC)
api.pub.save_config(dict(api.pub.load_config(), publish_as=LOGIN))
os.environ.pop(pipeEnv.VAR, None)

RIG = api.manifest_key("character", "scout", "rig")
MODEL = api.manifest_key("prop", "backpack", "model")
SCOUT_ABC = api.manifest_key("character", "scoutrig", "cache")
SCOUT_USD = api.manifest_key("character", "scoutrig_usd", "cache")
PACK_ABC = api.manifest_key("shot", "powerPack", "cache")


def write(path, text="//Maya ASCII\n"):
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w") as f:
        f.write(text)


def published(asset_type, asset, code):
    write(os.path.join(H, FILM, "maya", "assets", asset_type, asset, "scenes", code, LOGIN,
                       "%s_%s_%s_v001.ma" % (asset, LOGIN, code)))


published("character", "scout", "rig")
published("prop", "backpack", "model")
for shot in (SHOT, OTHER):
    os.makedirs(api.shot_folder(H, FILM, SEQ, shot))
shot_h = api.shot_folder(H, FILM, SEQ, SHOT)


def cache(fmt, item, asset_type, asset):
    rel = "cache/%s/anim/%s/%s_%s_anim_v001.%s" % (api.CACHE_FOLDERS[fmt], LOGIN, SHOT,
                                                   item, fmt)
    path = os.path.join(shot_h, *rel.split("/"))
    write(path, "")
    write(os.path.splitext(path)[0] + ".json", json.dumps(
        {"item": item, "asset": {"assetType": asset_type, "asset": asset}}))
    return rel


scout_abc, scout_usd = cache("abc", "scoutrig", "character", "scout"), \
    cache("usd", "scoutrig", "character", "scout")
pack_abc = cache("abc", "powerPack", None, None)


def contents(dept, version, entries):
    folder = os.path.join(shot_h, "scenes", dept, LOGIN)
    name = "%s_%s_%s_v%03d" % (SHOT, LOGIN, dept, version)
    write(os.path.join(folder, name + ".ma"))
    write(os.path.join(folder, name + "_contents.json"), json.dumps(
        {"format": 1, "shot": SHOT, "department": dept, "login": LOGIN, "version": version,
         "published": name + ".ma", "contents": entries}))


def entry(key, name, load="maya", caches=None):
    return {"key": key, "name": name, "kind": "rig", "load": load, "version": 1,
            "login": LOGIN, "node": name, "published": {"item": name, "caches": caches or {},
                                                        "keys": None}}


contents("anim", 1, [entry(RIG, "scout_rig")])
time.sleep(0.1)
contents("anim", 2, [entry(RIG, "scout_rig", caches={"abc": scout_abc, "usd": scout_usd}),
                     entry(MODEL, "backpack"),
                     entry(None, "powerPack", load="shot", caches={"abc": pack_abc})])
# Friday's stray: an old saved Lighting list on H with scout's rig on it.
old = os.path.join(shot_h, "data", "build")
write(os.path.join(old, "lighting.json"), json.dumps({"assets": [RIG]}))
write(os.path.join(old, "build_list.json"), json.dumps({"shared": True, "assets": [RIG]}))
old_lists = dict((n, os.path.getmtime(os.path.join(old, n))) for n in os.listdir(old))

# --- the API
shot_s = api.shot_folder(SC, FILM, SEQ, SHOT)
scene = lambda dept, name="work.ma": os.path.join(shot_s, "scenes", dept, LOGIN, name)
check("scene_department: the folder's department, Lighting included",
      api.scene_department(scene("anim")) == "anim"
      and api.scene_department(scene("lighting")) == "lighting"
      and api.scene_department(os.path.join(shot_s, "scenes", "loose.ma")) is None)
newest = api.department_publish(H, FILM, SEQ, SHOT, "anim")
check("department_publish: Animation's newest publish of the shot",
      newest and newest["version"] == 2 and newest["path"].endswith("anim_v002_contents.json"))
check("... none from a department that hasn't published it",
      api.department_publish(H, FILM, SEQ, SHOT, "lighting") is None
      and api.department_publish(H, FILM, SEQ, OTHER, "anim") is None)
items = api.department_items(newest)
check("department_items: keys, USD, caches by format",
      [i["key"] for i in items] == [RIG, MODEL, None]
      and items[0]["caches"] == {"abc": scout_abc, "usd": scout_usd})
check("takes_asset / takes_caches by department",
      api.takes_asset("anim", True) and not api.takes_caches("anim")
      and not api.takes_asset("lighting", True) and api.takes_asset("lighting", False)
      and api.takes_caches("lighting")
      and api.takes_asset("creature", True) and api.takes_caches("creature"))
check("the saved-list functions are gone", not hasattr(api, "read_build_list")
      and not hasattr(api, "write_build_list"))


# --- the Build tab
for dept in ("anim", "lighting", "creature", "layout"):
    os.makedirs(os.path.dirname(scene(dept)))
write(os.path.join(shot_s, "workspace.mel"), "")


def open_new(path):
    cmds.file(new=True, force=True)
    if path:
        cmds.file(rename=path); cmds.file(save=True, type="mayaAscii", force=True)


parent = QtWidgets.QWidget()
tab = ui.BuildShotTab(lambda: (H, SC), parent)
keys = lambda: [tab._key(r) for r in tab._rows]
ticked = lambda: [tab._key(r) for r in tab._rows if r["checked"]]

open_new(scene("anim"))
tab.refresh()
check("Animation scene: Animation's list (rig, model), ticked",
      tab._department == "anim" and [k for k in keys() if not k.endswith("/cache")]
      == [RIG, MODEL] and RIG in ticked() and MODEL in ticked())
check("... its newest caches listed unticked, to compare, in the formats published "
      "(user 2026-11-30: only the latest)",
      SCOUT_ABC in keys() and PACK_ABC in keys() and SCOUT_USD in keys()
      and not set(ticked()) & {SCOUT_ABC, SCOUT_USD, PACK_ABC})
check("... the label names the publish", "SEQ010_120_scout_anim_v002" in tab.target_lbl.text())

open_new(scene("lighting"))
tab.check_target()
check("Lighting scene, Lighting never published: the list is empty (old lists not read)",
      tab._department == "lighting" and keys() == []
      and "hasn't published" in tab.target_lbl.text())

tab.picker.set_current(film=FILM, code="anim", kind=picker.SHOT, group=SEQ, name=SHOT)
tab._load_list()
print("   ", tab.status._text)
check("Load list Animation as Lighting: scout's caches in place of the rig",
      RIG not in keys() and SCOUT_ABC in keys() and SCOUT_USD in keys())
check("... the Alembic ticked, the USD listed unticked",
      SCOUT_ABC in ticked() and SCOUT_USD not in ticked())
check("... the backpack (no cache published) comes as itself, and powerPack's cache",
      MODEL in ticked() and PACK_ABC in ticked())
check("... the status names the list", "Animation list" in tab.status._text
      and "anim_v002" in tab.status._text)
count = len(keys())
tab._load_list()
check("Load list again: nothing doubled", len(keys()) == count
      and "already here" in tab.status._text)

tab.picker.set_current(film=FILM, code="lighting", kind=picker.SHOT, group=SEQ, name=SHOT)
tab._load_list()
check("Load list Lighting: it hasn't published, so nothing", "hasn't published"
      in tab.status._text and len(keys()) == count)

open_new(scene("creature"))
tab.check_target()
tab.picker.set_current(film=FILM, code="anim", kind=picker.SHOT, group=SEQ, name=SHOT)
tab._load_list()
check("Creature: the rig and its caches both", RIG in ticked() and SCOUT_ABC in ticked())

open_new(scene("layout"))
tab.check_target()
check("Layout scene: no Layout publish, empty, Animation's caches not offered",
      keys() == [])
tab._load_list()
check("Layout loading Animation's list: the rig, not its caches",
      RIG in keys() and SCOUT_ABC not in keys())

open_new(os.path.join(shot_s, "scenes", "loose.ma"))
tab.check_target()
check("a shot scene outside a department folder: says it has no department list",
      keys() == [] and "No department list" in tab.target_lbl.text())

# Build writes no list to H.
open_new(scene("anim", "built.ma"))
tab.check_target()
built = []
api_build = api.build_asset
api.build_asset = lambda *a, **k: (built.append(a[1]["asset"]), (["built"], None, None))[1]
tab._build_shot()
api.build_asset = api_build
check("Build builds the ticked rows", "scout" in built and "backpack" in built)
check("... and writes no list to H: the old lists untouched, nothing new",
      dict((n, os.path.getmtime(os.path.join(old, n))) for n in os.listdir(old)) == old_lists
      and not os.path.exists(os.path.join(api.shot_folder(H, FILM, SEQ, OTHER), "data")))

# --- untitled scene: empty; + works; Build saves it first, then the list joins
open_new(None)
tab.check_target()
check("untitled scene: no shot, empty list", tab._target_shot is None and keys() == []
      and "Untitled" in tab.target_lbl.text())
tab.picker.set_current(film=FILM, code="model", kind=picker.ASSET, group="prop",
                       name="backpack")
tab._add_asset()
tab._ask_save_path = lambda: scene("anim", "fresh.ma")
built = []
api.build_asset = lambda *a, **k: (built.append(a[1]["asset"]), (["built"], None, None))[1]
tab._build_shot()
api.build_asset = api_build
check("saved into Animation: Animation's list joins, Build stops to check the ticks",
      tab._department == "anim" and RIG in keys() and MODEL in keys() and built == []
      and "Animation list joined" in tab.status._text)

# --- untitled scene, Load list of a shot, then saved in that same shot
# (user, 2026-11-30: "it wipes the list ... except the camera and you have to
# reselect everything"). Loaded from the shot, the caches were "another
# shot's"; saved there, they're its own: the list keeps them.
open_new(None)
tab.check_target()
tab.picker.set_current(film=FILM, code="anim", kind=picker.SHOT, group=SEQ, name=SHOT)
tab._load_list()
loaded = [r["item"] for r in tab._rows if r.get("kind") == "cache" and r["checked"]]
tab._ask_save_path = lambda: scene("lighting", "fromList.ma")
go_on = tab._save_first()       # what Build does first in an untitled scene
own = [r["item"] for r in tab._rows if r.get("kind") == "cache" and r["checked"]
       and not r.get("from_shot")]
check("untitled, Load list, saved in that shot: the loaded caches are kept, ticked",
      loaded and sorted(own) == sorted(loaded) and tab._department == "lighting")
check("... nothing new joined, so Build goes straight on (no second click)",
      go_on is True)

print("\n%d/%d passed" % (sum(ok), len(ok)))
for root, dirs, fs in os.walk(base):
    for f in fs:
        os.chmod(os.path.join(root, f), stat.S_IWRITE)
shutil.rmtree(base, ignore_errors=True)
