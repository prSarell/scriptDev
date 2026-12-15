# Asset working folders (user, 2026-10-28): scenes\model, scenes\rig and
# scenes\lookDev, each with a folder per person, named by the RMIT ID of
# whoever is signed in to ShotGrid (never the Windows login). Set
# Project makes the person's folders, Save Here uses the department's,
# Build never mistakes a working file for a publish. ShotGrid not needed.
# Run: mayapy test_workFolders_mayapy.py
import sys, os, getpass, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(PIPE, "publishDev"), os.path.join(PIPE, "buildDev")]
import maya.standalone; maya.standalone.initialize()
import publishTool_api as pub
import projectTool_api as api
import buildTool_api as build

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="workfolders_")
try:
    import studiolibrary
    studiolibrary.config.set("settingsPath", os.path.join(base, "LibraryWidget.json"))
except ImportError:
    pass
# Throwaway settings: never the real Maya prefs pipeline_config.json.
_cfg = os.path.join(base, "pipeline_config.json")
pub._config_path = lambda: _cfg

# -- who: publish_as, else the ShotGrid sign-in's RMIT ID, else a refusal
# (2026-12-09: never the Windows login or a per-computer setting) ----------
import json
os.environ["MPPIPE_SIGNIN_FILE"] = os.path.join(base, "nobody_signed_in.json")
pub.save_config({"shotgrid_as": "e131988"})


def refusal(fn):
    try:
        fn()
    except pub.NotSignedIn as e:
        return str(e)
    return None


check("who: nobody signed in = refused, saying to sign in (not the Windows login)",
      "pipingHot" in (refusal(pub.who) or ""))
check("who: the old shotgrid_as setting doesn't stand in for a sign-in", refusal(pub.who))
check("Project Tool: nobody signed in = refused too", refusal(api.rmit_id))
pub.save_config({"publish_as": "s1234567"})
check("who: publish_as (staff testing) still names publishes", pub.who() == "s1234567")

no_id = os.path.join(base, "signed_in_no_id.json")
with open(no_id, "w") as f:
    json.dump({"site": "https://test.invalid", "session_token": "t", "id": 2, "name": "Chris",
               "login": "chris@rmit.edu.au", "rmit_id": "", "test_only": True}, f)
os.environ["MPPIPE_SIGNIN_FILE"] = no_id
pub.save_config({})
check("who: signed in without an RMIT ID = refused, saying so",
      "no RMIT ID" in (refusal(pub.who) or ""))

signed = os.path.join(base, "signed_in.json")
with open(signed, "w") as f:
    json.dump({"site": "https://test.invalid", "session_token": "t", "id": 1, "name": "Pat",
               "login": "pat@rmit.edu.au", "rmit_id": "E131988", "test_only": True}, f)
os.environ["MPPIPE_SIGNIN_FILE"] = signed
pub.save_config({"shotgrid_as": "e999999"})
check("who: the ShotGrid sign-in's RMIT ID, cleaned",
      pub.who() == "e131988" and api.rmit_id() == "e131988")
pub.save_config({"publish_as": "s1234567"})
check("who: publish_as still beats the sign-in", pub.who() == "s1234567")
pub.save_config({})

# -- Set Project makes the person's folders ----------------------------------
H, SC = os.path.join(base, "H"), os.path.join(base, "scratch")
os.makedirs(SC)


def project(*rel):
    path = os.path.join(H, "NWF_SHF", "maya", *rel)
    for sub in ("scenes", "images"):
        os.makedirs(os.path.join(path, sub), exist_ok=True)
    with open(os.path.join(path, "workspace.mel"), "w") as f:
        f.write('workspace -fr "scene" "scenes";\n')
    return path


asset_h = project("assets", "character", "scout")
for w in pub.WORK_FOLDERS:
    os.makedirs(os.path.join(asset_h, "scenes", w))
project("sequences", "EAP_010", "EAP_010_010")
with open(os.path.join(H, "NWF_SHF", "pipeline.json"), "w") as f:
    f.write('{"film": "NWF_SHF", "shotgrid_project_id": 157}')

path, done = api.set_project(H, SC, ["NWF_SHF", "maya", "assets", "character", "scout"])
check("asset: model, rig and lookDev\\e131988, and no scenes\\e131988 on scratch",
      all(os.path.isdir(os.path.join(path, "scenes", *p)) for p in
          (("model", "e131988"), ("rig", "e131988"), ("lookDev", "e131988")))
      and not os.path.exists(os.path.join(path, "scenes", "e131988")))
check("... and says so", any("rig\\e131988" in d for d in done))
shot, _ = api.set_project(H, SC, ["NWF_SHF", "maya", "sequences", "EAP_010", "EAP_010_010"])
check("shot: layout, anim, fx and lighting\\e131988, no asset ones, no scenes\\e131988",
      all(os.path.isdir(os.path.join(shot, "scenes", *p)) for p in
          (("layout", "e131988"), ("anim", "e131988"), ("fx", "e131988"),
           ("lighting", "e131988")))
      and not os.path.exists(os.path.join(shot, "scenes", "model"))
      and not os.path.exists(os.path.join(shot, "scenes", "e131988")))

# -- Save Here's folder --------------------------------------------------------
check("work_folder: every department its own, never scenes\\<login> (H's publish folder)",
      [os.path.relpath(pub.work_folder(path, c, "e131988"), path) for c in ("model", "rig", "lookDev", "creature")]
      == [os.path.join("scenes", "model", "e131988"), os.path.join("scenes", "rig", "e131988"),
          os.path.join("scenes", "lookDev", "e131988"), os.path.join("scenes", "creature", "e131988")])
check("work_folder: shot departments get their own",
      [os.path.relpath(pub.work_folder(shot, c, "e131988"), shot) for c in ("anim", "lighting")]
      == [os.path.join("scenes", "anim", "e131988"), os.path.join("scenes", "lighting", "e131988")])

# -- Project Tool names someone's new working folder on the H drive --------
os.makedirs(os.path.join(asset_h, "scenes", "rig", "s7654321"))
os.makedirs(os.path.join(asset_h, "scenes", "s1111111"))
shot_h = os.path.join(H, "NWF_SHF", "maya", "sequences", "EAP_010", "EAP_010_010")
os.makedirs(os.path.join(shot_h, "scenes", "lighting", "s2222222"))
diff = api.structure_diff(H, SC, "NWF_SHF")
check("a new person in scenes\\rig or a shot's scenes\\lighting is named, not "
      "'lighting' itself", api.describe_diff(diff) ==
      "new people's folders: s2222222 (in EAP_010_010), s7654321 (in scout)")
check("someone's H publish folder (scenes\\s1111111) isn't copied to scratch",
      not any(r[-1] == "s1111111" for r in diff["missing"]))
os.makedirs(os.path.join(asset_h, "scenes", "edits"))         # Maya's own: still copied
api.update_structure(H, SC, "NWF_SHF")
sc_scout = os.path.join(SC, "NWF_SHF", "maya", "assets", "character", "scout", "scenes")
check("... while new work folders are",
      os.path.isdir(os.path.join(sc_scout, "rig", "s7654321"))
      and os.path.isdir(os.path.join(sc_scout, "edits"))
      and not os.path.exists(os.path.join(sc_scout, "s1111111")))

# -- Build lists publishes in the old and the department folders -------------
# Since spec §4g (2026-11-23) H's scenes\<dept>\<login>\ holds that person's
# publishes (H never holds working files); the old scenes\<login>\ is still
# read. A file whose login doesn't match its folder isn't a publish.
pubs = os.path.join(asset_h, "scenes", "e131988")
os.makedirs(pubs)
open(os.path.join(pubs, "scout_e131988_rig_v001.ma"), "w").write("//")
new = os.path.join(asset_h, "scenes", "rig", "e131988")
os.makedirs(new)
open(os.path.join(new, "scout_e131988_rig_v002.ma"), "w").write("//")
open(os.path.join(new, "scout_s7654321_rig_v009.ma"), "w").write("//")
found = build.list_published(H, "NWF_SHF")
check("Build: publishes in scenes\\<login> and scenes\\rig\\<login> are listed, "
      "a mismatched login isn't",
      [sorted(e["versions"]) for e in found] == [["e131988/v001", "e131988/v002"]])
# Same in a shot: scenes\anim\<login> and the old scenes\<login>.
shot_new = os.path.join(shot_h, "scenes", "anim", "e131988")
os.makedirs(shot_new)
open(os.path.join(shot_new, "EAP_010_010_e131988_anim_v002.ma"), "w").write("//")
shot_pubs = os.path.join(shot_h, "scenes", "e131988")
os.makedirs(shot_pubs, exist_ok=True)
open(os.path.join(shot_pubs, "EAP_010_010_e131988_anim_v001.ma"), "w").write("//")
seen = sorted(n for _, names in build._walk_shot_publishes(os.path.join(shot_h, "scenes"))
              for n in names)
check("Build: a shot's publishes are looked at in scenes\\anim\\<login> and scenes\\<login>",
      seen == ["EAP_010_010_e131988_anim_v001.ma", "EAP_010_010_e131988_anim_v002.ma"])
print("%d/%d passed" % (sum(ok), len(ok)))
