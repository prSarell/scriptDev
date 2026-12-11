# h_sync (staff desktop tool, first piece): plain Python, no Maya, no
# ShotGrid connection needed (ShotGrid's answers are faked). Run with any
# Python 3 on Windows or macOS:  python test_h_sync.py
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_sync

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

def _raises(fn):
    try:
        fn()
    except (ValueError, RuntimeError):
        return True
    return False

check("names: Scout's House / AT-KS / bakedBeans_Can / scoutsHouse_landscape",
      [h_sync.asset_folder_name(c) for c in ("Scout's House", "AT-KS", "bakedBeans_Can", "scoutsHouse_landscape")]
      == ["scoutsHouse", "ATKS", "bakedBeansCan", "scoutsHouseLandscape"])

H = tempfile.mkdtemp(prefix="hsync_")
film = "TST_SHF"
maya = os.path.join(H, film, "maya")
for rel in (("assets", "prop", "backpack"), ("sequences", "SEQ010", "SEQ010_010")):
    p = os.path.join(maya, *rel)
    for sub in (("scenes", "anna"), ("images",), ("cache", "alembic")):
        os.makedirs(os.path.join(p, *sub))
    open(os.path.join(p, "workspace.mel"), "w").write("// layout\n")
    open(os.path.join(p, "scenes", "anna", "work.ma"), "w").write("// someone's work\n")
os.makedirs(os.path.join(maya, "assets", "prop", "oldThing"))
shots = [{"code": "SEQ010_010", "sequence": "SEQ010"}, {"code": "SEQ010_020", "sequence": "SEQ010"},
         {"code": "SEQ010_FULL_CUT", "sequence": "SEQ010"}, {"code": "LOOSE_010", "sequence": None}]
assets = [{"code": "Backpack", "type": "Prop"}, {"code": "Scout's House", "type": "Environment"},
          {"code": "Style Guide", "type": "Graphic"}, {"code": "Mystery", "type": None}]
plan = h_sync.plan_sync(H, film, shots, assets)
check("only what's new gets built", sorted(l for _, l, _ in plan["build"]) == [
    "SEQ010_020", "Scout's House (Environment)"])
check("reference shots, no sequence, Graphic, no type: skipped with a reason",
      sorted(l for l, _ in plan["skipped"]) == ["LOOSE_010", "Mystery", "SEQ010_FULL_CUT", "Style Guide"])
check("folder not in ShotGrid reported, not touched",
      [os.path.basename(p) for p in plan["not_in_shotgrid"]] == ["oldThing"])
logs = []
built = h_sync.apply_sync(H, film, plan, log=logs.append)
house = os.path.join(maya, "assets", "environment", "scoutsHouse")
check("built with the film's layout and workspace.mel",
      os.path.isfile(os.path.join(house, "workspace.mel")) and os.path.isdir(os.path.join(house, "cache", "alembic"))
      and os.path.isfile(os.path.join(maya, "sequences", "SEQ010", "SEQ010_020", "workspace.mel")))
check("no files or people's folders copied",
      not os.path.exists(os.path.join(house, "scenes", "anna"))
      and [f for _, _, fs in os.walk(house) for f in fs] == ["workspace.mel"])
check("second run: nothing to build", not h_sync.plan_sync(H, film, shots, assets)["build"])
open(os.path.join(house, "workspace.mel"), "w").write("// edited")
try:
    h_sync.build_project(h_sync.template_project(H, film, "asset"), house)
    check("never writes over an existing folder", False)
except RuntimeError:
    check("never writes over an existing folder", open(os.path.join(house, "workspace.mel")).read() == "// edited")
check("case differences count as the same folder (macOS)",
      h_sync._key(os.path.join(maya, "assets", "prop", "Backpack")) == h_sync._key(os.path.join(maya, "assets", "prop", "backpack")))
# -- Studio Library show folders (spec §4b) ----------------------------------
chars = assets + [{"code": "Scout", "type": "Character"}, {"code": "Willie Wagtail", "type": "Character"}]
plan = h_sync.plan_sync(H, film, shots, chars)
lib = os.path.join(maya, "studioLibrary")
check("library: characters from ShotGrid, folder-named", plan["characters"] == ["scout", "willieWagtail"])
check("library: 2 characters x (show + 2 shots) x 8 end folders",
      len(plan["library"]) == 2 * 3 * 8)
check("library: no folders for reference or sequence-less shots",
      not any("FULL_CUT" in p or "LOOSE" in p for p in plan["library"]))
h_sync.apply_sync(H, film, plan, log=logs.append)
check("library: show + shot folders built",
      os.path.isdir(os.path.join(lib, "show", "scout", "keyframe", "face", "pose"))
      and os.path.isdir(os.path.join(lib, "sequences", "SEQ010", "SEQ010_020", "willieWagtail",
                                     "mocap", "body", "motion")))
pose = os.path.join(lib, "show", "scout", "keyframe", "face", "pose", "smile.pose")
os.makedirs(pose)
open(os.path.join(pose, "pose.json"), "w").write("{}")
plan = h_sync.plan_sync(H, film, shots, chars)
check("library: second run adds nothing", not plan["library"])
h_sync.apply_sync(H, film, plan, log=logs.append)
check("library: what students saved is never touched", os.path.isfile(os.path.join(pose, "pose.json")))
plan = h_sync.plan_sync(H, film, shots, chars + [{"code": "ATKS", "type": "Character"}])
check("library: a new character gets folders everywhere, the rest left as is",
      len(plan["library"]) == 3 * 8 and all(os.sep + "ATKS" + os.sep in p for p in plan["library"]))
# -- scenes\model, rig, lookDev working folders (user, 2026-10-28) ------------
backpack = os.path.join(maya, "assets", "prop", "backpack")
check("work: existing and new assets got scenes\\model, rig, lookDev",
      all(os.path.isdir(os.path.join(a, "scenes", w)) for a in (backpack, house)
          for w in ("model", "rig", "lookDev")))
check("work: shots don't get the asset ones",
      not os.path.exists(os.path.join(maya, "sequences", "SEQ010", "SEQ010_020", "scenes", "model")))
check("work: existing and new shots got scenes\\layout, anim, fx, lighting",
      all(os.path.isdir(os.path.join(maya, "sequences", "SEQ010", s, "scenes", w))
          for s in ("SEQ010_010", "SEQ010_020") for w in ("layout", "anim", "fx", "lighting")))
check("work: none for reference or sequence-less shots",
      not os.path.exists(os.path.join(maya, "sequences", "SEQ010", "SEQ010_FULL_CUT")))
open(os.path.join(backpack, "scenes", "anna", "work.ma"), "a").close()
os.makedirs(os.path.join(backpack, "scenes", "rig", "anna"))
check("work: second run adds none, people's folders left alone",
      not h_sync.plan_sync(H, film, shots, chars)["work"]
      and os.path.isdir(os.path.join(backpack, "scenes", "rig", "anna")))
# -- Every software folder: same assets/sequences as maya (user, 2026-11-19
# Substance Painter; 2026-11-30 every software, spec §3f) ---------------------
for app in h_sync.APPS:
    a_dir = os.path.join(H, film, app, "assets")
    s_dir = os.path.join(H, film, app, "sequences")
    if not (os.path.isdir(os.path.join(a_dir, "prop", "backpack"))
            and os.path.isdir(os.path.join(a_dir, "environment", "scoutsHouse"))
            and sorted(os.listdir(os.path.join(s_dir, "SEQ010"))) == ["SEQ010_010", "SEQ010_020"]):
        break
check("every software: each asset and shot with a Maya folder got one (%d software)"
      % len(h_sync.APPS), app == h_sync.APPS[-1] and len(h_sync.APPS) == 11)
painter = os.path.join(H, film, "substancePainter", "assets")
painter_seq = os.path.join(H, film, "substancePainter", "sequences")
check("every software: none for reference or sequence-less shots",
      os.listdir(os.path.join(H, film, "houdini", "sequences")) == ["SEQ010"])
check("every software: the four type folders, none for Graphic or untyped assets",
      sorted(os.listdir(os.path.join(H, film, "unreal", "assets")))
      == ["character", "environment", "prop", "vehicle"]
      and not os.listdir(os.path.join(H, film, "unreal", "assets", "vehicle")))
check("film structure: maya's type folders and the edit software's cuts/edl/shotgridMovs",
      os.path.isdir(os.path.join(maya, "assets", "vehicle"))
      and all(os.path.isdir(os.path.join(H, film, app, x)) for app in ("premiere", "davinciResolve")
              for x in ("cuts", "edl", "shotgridMovs"))
      and not os.path.exists(os.path.join(H, film, "houdini", "cuts")))
check("only Maya gets Maya projects",
      not [f for app in h_sync.APPS for _, _, fs in os.walk(os.path.join(H, film, app)) for f in fs])
os.makedirs(os.path.join(painter, "prop", "backpack", "anna"))
plan = h_sync.plan_sync(H, film, shots, chars)
check("every software: second run adds none, people's folders left alone",
      not plan["apps"] and not plan["skeleton"]
      and os.path.isdir(os.path.join(painter, "prop", "backpack", "anna")))
plan = h_sync.plan_sync(H, film, shots, chars + [{"code": "Cabbage Moth", "type": "Prop"}])
plan["build"] = []
h_sync.apply_sync(H, film, plan, log=logs.append)
check("every software: not built for an asset whose Maya folder wasn't",
      not os.path.exists(os.path.join(painter, "prop", "cabbageMoth"))
      and not os.path.exists(os.path.join(H, film, "blender", "assets", "prop", "cabbageMoth")))

# -- A new film, from nothing (built-in Maya project, 2026-12-02) --------------
import json
check("film folder names: NWF + SHF, bad code and type refused",
      h_sync.film_folder_name(" nwf ", "SHF") == "NWF_SHF"
      and all(_raises(lambda c=c, t=t: h_sync.film_folder_name(c, t))
              for c, t in (("N", "SHF"), ("NW F", "SHF"), ("NWF", "XYZ"))))
NEW = "NEW_CLA"
cfg = h_sync.new_film(H, NEW, 157, "Not Worth Fixing")
check("new_film writes pipeline.json with the ShotGrid project",
      json.load(open(cfg)) == {"film": NEW, "shotgrid_project_id": 157,
                               "shotgrid_project_name": "Not Worth Fixing"}
      and NEW in h_sync.films_on(H))
check("... and refuses a second time (only adds)", _raises(lambda: h_sync.new_film(H, NEW, 1)))

# One ShotGrid project per film; relink a film made on the wrong one, and
# make a new project (user 2026-12-02: NUL_SHF landed on NWF's project).
WRONG = "WRG_SHF"
h_sync.new_film(H, WRONG, 157, "Not Worth Fixing")
with open(os.path.join(H, WRONG, h_sync.FILM_CONFIG)) as f:
    before = json.load(f)
before["design"] = {"sequences": []}
with open(os.path.join(H, WRONG, h_sync.FILM_CONFIG), "w") as f:
    json.dump(before, f)
check("neither film built: both borrow (both refused until one is relinked)",
      h_sync.borrowed_from(H, WRONG) == [NEW] and h_sync.borrowed_from(H, NEW) == [WRONG])
os.makedirs(os.path.join(H, NEW, "maya"), exist_ok=True)
check("films_by_project: two films on project 157 show up",
      sorted(h_sync.films_by_project(H).get(157, [])) == [NEW, WRONG])
check("a film with nothing built borrows the project: refused, the built one keeps it",
      h_sync.borrowed_from(H, WRONG) == [NEW] and h_sync.borrowed_from(H, NEW) == []
      and _raises(lambda: h_sync.own_project_id(H, WRONG))
      and h_sync.own_project_id(H, NEW) == 157)
h_sync.new_film(H, WRONG, 200, "Nullarbor", relink=True)
check("... and after relinking it has its own",
      h_sync.borrowed_from(H, WRONG) == [] and h_sync.own_project_id(H, WRONG) == 200)
with open(os.path.join(H, WRONG, h_sync.FILM_CONFIG)) as f:
    after = json.load(f)
check("relink changes only the project link; the design stays",
      after == {"film": WRONG, "shotgrid_project_id": 200, "shotgrid_project_name": "Nullarbor",
                "design": {"sequences": []}} and h_sync.films_by_project(H)[157] == [NEW])
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_shotgun import FakeShotgun
fsg = FakeShotgun()
fsg.add("Project", name="Not Worth Fixing")
made = h_sync.create_project(fsg, " Nullarbor ")
check("create_project makes one named project",
      made["name"] == "Nullarbor" and [w[:2] for w in fsg.writes] == [("create", "Project")])
fsg.writes = []
typed = h_sync.create_project(fsg, "Year 2 class", "CLA", log=lambda *_: None)
check("a new project gets its type on ShotGrid (Class added to the site's list once)",
      [w[0] for w in fsg.writes] == ["schema", "create"]
      and fsg.find_one("Project", [["id", "is", typed["id"]]], ["sg_type"])["sg_type"] == "Class")
fsg.writes = []
h_sync.create_project(fsg, "Year 2 class B", "CLA", log=lambda *_: None)
check("... and the second time only makes the project", [w[0] for w in fsg.writes] == ["create"])


class NoSchema(FakeShotgun):
    def schema_field_update(self, *a):
        raise RuntimeError("not allowed")


nsg = NoSchema()
said = []
made = h_sync.create_project(nsg, "Major", "MP", log=said.append)
check("... if ShotGrid won't add the type, the project is still made, without it",
      made["name"] == "Major" and "sg_type" not in nsg.db["Project"][0] and said)
h_sync.set_medium(H, WRONG, "Stop-motion")
with open(os.path.join(H, WRONG, h_sync.FILM_CONFIG)) as f:
    cfg_after = json.load(f)
check("medium saved in pipeline.json, the rest kept",
      h_sync.film_medium(H, WRONG) == "Stop-motion" and cfg_after["shotgrid_project_id"] == 200
      and cfg_after["design"] == {"sequences": []}
      and h_sync.set_medium(H, WRONG, "Stop-motion") is None)
h_sync.set_medium(H, WRONG, "")
check("... cleared, and only Stop-motion / 2D / 3D / AI taken",
      h_sync.film_medium(H, WRONG) == "" and _raises(lambda: h_sync.set_medium(H, WRONG, "4D"))
      and h_sync.film_medium(H, "no_such_film") == "")
PIC = os.path.join(H, "poster.PNG")
with open(PIC, "wb") as f:
    f.write(b"\x89PNG fake")
EMPTY = "EMP_SHF"
h_sync.new_film(H, EMPTY, 157, "Not Worth Fixing")
first = h_sync.save_thumbnail(H, EMPTY, PIC)
second = h_sync.save_thumbnail(H, EMPTY, PIC)
check("thumbnails kept on H, numbered, never replaced; the newest is found",
      os.path.basename(first) == "EMP_SHF_thumbnail_v001.png"
      and os.path.basename(second) == "EMP_SHF_thumbnail_v002.png"
      and h_sync.latest_thumbnail(H, EMPTY) == second and h_sync.latest_thumbnail(H, NEW) is None)
marker = h_sync.clear_thumbnail(H, EMPTY)
check("clearing adds a numbered marker; the images stay; no thumbnail now",
      os.path.basename(marker) == "EMP_SHF_thumbnail_v003.cleared"
      and os.path.isfile(first) and os.path.isfile(second)
      and h_sync.latest_thumbnail(H, EMPTY) is None and h_sync.clear_thumbnail(H, EMPTY) is None)
third = h_sync.save_thumbnail(H, EMPTY, PIC)
check("... and the next image dropped after it is v004 and shows",
      os.path.basename(third) == "EMP_SHF_thumbnail_v004.png"
      and h_sync.latest_thumbnail(H, EMPTY) == third)
check("... only images; and a thumbnail doesn't make a project 'built' (still borrowing)",
      _raises(lambda: h_sync.save_thumbnail(H, EMPTY, cfg))
      and h_sync.borrowed_from(H, EMPTY) == [NEW])
check("project types: Class, Film, Major project from the folder name (old GSF still read)",
      [h_sync.project_type(f) for f in ("A3_CLA", "NWF_SHF", "BIG_MP", "OLD_GSF", "odd")]
      == ["Class", "Film", "Major project", "Group short film", ""]
      and h_sync.film_folder_name("big", "MP") == "BIG_MP"
      and _raises(lambda: h_sync.film_folder_name("old", "GSF")))
check("project types: WIL, PhD research and Research too (2026-12-07)",
      [h_sync.project_type(f) for f in ("ACME_WIL", "SPINE_PHD", "MOCAP_RSH")]
      == ["WIL (client project)", "PhD research", "Research"]
      and h_sync.film_folder_name("acme", "WIL") == "ACME_WIL"
      and h_sync.film_folder_name("spine", "PHD") == "SPINE_PHD"
      and h_sync.film_folder_name("mocap", "RSH") == "MOCAP_RSH")
fsg.writes = []
check("... refusing a name ShotGrid already has, or none",
      _raises(lambda: h_sync.create_project(fsg, "Not Worth Fixing"))
      and _raises(lambda: h_sync.create_project(fsg, "  ")) and not fsg.writes)
check("an empty film uses the built-in Maya project",
      h_sync.template_project(H, NEW, "shot") == h_sync.BUILTIN_TEMPLATE)
plan = h_sync.plan_sync(H, NEW, [{"code": "SEQ010_010", "sequence": "SEQ010"}],
                        [{"code": "Backpack", "type": "Prop"}])
logs = []
h_sync.apply_sync(H, NEW, plan, log=logs.append)
shot = os.path.join(H, NEW, "maya", "sequences", "SEQ010", "SEQ010_010")
bag = os.path.join(H, NEW, "maya", "assets", "prop", "backpack")
check("... a real Maya project per shot and asset, with Maya's own workspace.mel",
      all(open(os.path.join(p, "workspace.mel")).read() == open(h_sync.TEMPLATE_WORKSPACE).read()
          and os.path.isdir(os.path.join(p, "sourceimages")) and os.path.isdir(os.path.join(p, "scenes", "edits"))
          for p in (shot, bag)))
check("... plus the department work folders and every software's folders",
      os.path.isdir(os.path.join(shot, "scenes", "anim")) and os.path.isdir(os.path.join(bag, "scenes", "rig"))
      and os.path.isdir(os.path.join(H, NEW, "houdini", "sequences", "SEQ010", "SEQ010_010")))
check("... and a second Build copies the film's own layout, not the built-in one",
      h_sync.template_project(H, NEW, "shot") == shot)
check("Maya never loaded", not any(m == "maya" or m.startswith("maya.") for m in sys.modules))
print("%d/%d passed" % (sum(ok), len(ok)))
