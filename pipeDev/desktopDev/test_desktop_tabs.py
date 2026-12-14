# pipingHot's People, Shots & assets and Edit logic (sg_people, sg_shots,
# sg_edit): plain Python, no Maya, no Qt. ShotGrid is faked, so nothing
# touches the real site. Run with any Python 3:  python test_desktop_tabs.py
import json
import os
import sys
import stat
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sg_people
import sg_shots
import sg_edit
import sg_movies
from fake_shotgun import FakeShotgun

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)




# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

sg = FakeShotgun()
P = sg.add("Project", name="Test film", users=[])
PID = P["id"]
patrick = sg.add("HumanUser", name="Patrick", login="patrick@rmit.edu.au", email="patrick@rmit.edu.au",
                 sg_rmit_id="e131988", sg_status_list="act", projects=[{"type": "Project", "id": PID}])
andy = sg.add("HumanUser", name="Andy", login="andy@rmit.edu.au", email="andy@rmit.edu.au",
              sg_rmit_id=None, sg_status_list="act", projects=[])
ann = sg.add("HumanUser", name="Ann", login="s1234567@student.rmit.edu.au", email="",
             sg_rmit_id=None, sg_status_list="act", projects=[{"type": "Project", "id": PID}])
bob = sg.add("HumanUser", name="Bob", login="s7654321@student.rmit.edu.au", email="",
             sg_rmit_id="s1234567", sg_status_list="act", projects=[])
sg.add("HumanUser", name="Template User", login="shotgun_template_user", sg_status_list="act")
P["users"] = [{"type": "HumanUser", "id": patrick["id"]}, {"type": "HumanUser", "id": ann["id"]}]

people = sg_people.site_people(sg)
check("site people leave out ShotGrid's own accounts", [u["name"] for u in people] ==
      ["Andy", "Ann", "Bob", "Patrick"])
find = lambda t: [u["name"] for u in sg_people.find_people(people, t)]
check("add person: by RMIT ID, login, email or student number",
      find(" E131988 ") == ["Patrick"] and find("andy@rmit.edu.au") == ["Andy"]
      and find("s7654321") == ["Bob"])
check("add person: an ID two people claim finds both (staff pick one)",
      sorted(find("s1234567")) == ["Ann", "Bob"])
check("add person: part of a name; nothing for no one or blank",
      find("an") == ["Andy", "Ann"] and find("zoe") == [] and find("  ") == [])
check("IDs: student from login; e/s shapes; rubbish refused",
      sg_people.student_id_of(ann) == "s1234567" and sg_people.normal_id(" E131988 ") == "e131988"
      and sg_people.normal_id("scout") is None and sg_people.is_staff(andy)
      and not sg_people.is_staff(ann))

plan = sg_people.plan_rmit_ids(people)
fills = dict((u["name"], (new, how)) for u, new, how in plan["fill"])
check("Ann's ID filled from her login; Andy (staff) missing",
      fills.get("Ann", (None,))[0] == "s1234567" and [u["name"] for u in plan["missing"]] == ["Andy"])
check("Bob's typed-wrong ID clashes with Ann's", sorted(u["name"] for u in plan["clashes"].get("s1234567", []))
      == ["Ann", "Bob"])
plan2 = sg_people.plan_rmit_ids(people, typed={andy["id"]: "e131628", bob["id"]: "s7654321"})
check("typed IDs fill staff and fix the clash", not plan2["clashes"] and not plan2["missing"]
      and dict((u["name"], n) for u, n, _ in plan2["fill"]) ==
      {"Andy": "e131628", "Ann": "s1234567", "Bob": "s7654321"})
check("a typed ID that isn't one is reported", sg_people.plan_rmit_ids(
    people, typed={andy["id"]: "andy"})["bad"][0][1] == "andy")
sg_people.apply_rmit_ids(sg, plan2["fill"])
check("RMIT IDs written", sg.find_one("HumanUser", [["id", "is", andy["id"]]])["sg_rmit_id"] == "e131628")

sg.writes = []
sg_people.set_project_people(sg, PID, add_ids=[andy["id"]], remove_ids=[ann["id"]])
check("project people: add Andy, remove Ann, Patrick stays",
      sorted(u["id"] for u in sg.find_one("Project", [["id", "is", PID]])["users"])
      == sorted([patrick["id"], andy["id"]]))
check("never creates people", not [w for w in sg.writes if w[0] == "create"])

# Students are added as Artists; owners set students' groups (user 2026-12-07)
for code in ("Admin", "Manager", "Artist"):
    sg.add("PermissionRuleSet", display_name=code, entity_type="HumanUser")
sg.add("PermissionRuleSet", display_name="Shot viewer", entity_type="Shot")
groups = sg_people.permission_groups(sg)
g = dict((x["name"], x) for x in groups)
check("groups offered: people's only, Artist first, never Admin",
      [x["name"] for x in groups] == ["Artist", "Manager"])
ann["permission_rule_set"] = {"type": "PermissionRuleSet", "id": g["Manager"]["id"],
                              "name": "Manager"}
bob["permission_rule_set"] = {"type": "PermissionRuleSet", "id": g["Artist"]["id"],
                              "name": "Artist"}
andy["permission_rule_set"] = {"type": "PermissionRuleSet", "id": g["Manager"]["id"],
                               "name": "Manager"}
people = sg_people.site_people(sg)
plan = sg_people.plan_groups(people, [ann["id"], bob["id"], andy["id"]], {}, groups)
check("added: a student becomes an Artist; one already an Artist and staff are left",
      plan == {ann["id"]: g["Artist"]})
plan = sg_people.plan_groups(people, [ann["id"]], {ann["id"]: g["Manager"]}, groups)
check("added with a group picked: the pick wins (already theirs: nothing to set)", plan == {})
plan = sg_people.plan_groups(people, [], {bob["id"]: g["Manager"], andy["id"]: g["Artist"]},
                             groups)
check("owner sets a student's group any time; staff's never", plan == {bob["id"]: g["Manager"]})
admin = {"type": "PermissionRuleSet", "id": 999, "name": "Admin"}
check("never makes a student an Admin",
      sg_people.plan_groups(people, [], {bob["id"]: admin}, groups) == {})
sg.writes = []
sg_people.set_groups(sg, {ann["id"]: g["Artist"]})
check("groups saved on the person",
      sg.find_one("HumanUser", [["id", "is", ann["id"]]])["permission_rule_set"]["id"]
      == g["Artist"]["id"] and len(sg.writes) == 1)

tmp = tempfile.mkdtemp(prefix="pipingHot_")
csv_path = os.path.join(tmp, "class.csv")
with open(csv_path, "w", encoding="utf-8") as f:
    f.write("Student ID,First Name,Last Name,Email\n"
            "1234567,Ann,Lee,s1234567@student.rmit.edu.au\n"
            "s7654321,Bob,Ng,\n"
            "s7654321,Bob,Ng,\n"
            "s1111111,Cat,Wu,\n"
            "Total,,,\n")
students = sg_people.read_class_list(csv_path)
check("class list: IDs with or without s, names joined, repeats once",
      [(s["id"], s["name"]) for s in students] ==
      [("s1234567", "Ann Lee"), ("s7654321", "Bob Ng"), ("s1111111", "Cat Wu")])
staff_csv = os.path.join(tmp, "staff.csv")
with open(staff_csv, "w") as f:
    f.write("ID,First Name,Last Name,Email\nE102587,Luke,Richardson,\nJob 1234,Not,Anyone,\n")
staff = sg_people.read_class_list(staff_csv)
check("class list: staff e-numbers read too; no student email guessed for staff",
      [(s["id"], s["name"]) for s in staff] == [("e102587", "Luke Richardson")]
      and sg_people.student_email("e102587") == ""
      and sg_people.student_email("s1234567") == "s1234567@student.rmit.edu.au")
people = sg_people.site_people(sg)
sg.find_one("HumanUser", [["id", "is", ann["id"]]])["projects"] = [{"type": "Project", "id": PID}]
extra = sg.add("HumanUser", name="Dan", login="s2222222@student.rmit.edu.au", sg_status_list="act",
               projects=[{"type": "Project", "id": PID}])
match = sg_people.match_class_list(students, sg_people.site_people(sg), PID)
check("class list matched: Ann, Bob; Cat not on ShotGrid; Dan on project but not in the list",
      sorted(u["name"] for _, u in match["matched"]) == ["Ann", "Bob"]
      and [s["id"] for s in match["not_on_site"]] == ["s1111111"]
      and [u["name"] for u in match["not_in_list"]] == ["Dan"])

# Class lists from Excel (dropped on People, user 2026-12-03): a title row
# above the header, the student number as a number, one Name column.
import zipfile  # noqa: E402
xl_path = os.path.join(tmp, "class list.xlsx")
MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _t(ref, text):
    return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, text)


with zipfile.ZipFile(xl_path, "w") as z:
    z.writestr("[Content_Types].xml", "<Types/>")
    z.writestr("xl/workbook.xml", '<workbook %s xmlns:r="http://schemas.openxmlformats.org/'
               'officeDocument/2006/relationships"><sheets><sheet name="Class" sheetId="1" '
               'r:id="rId1"/></sheets></workbook>' % MAIN)
    z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats'
               '.org/package/2006/relationships"><Relationship Id="rId1" '
               'Target="worksheets/sheet1.xml"/></Relationships>')
    z.writestr("xl/worksheets/sheet1.xml", "<worksheet %s><sheetData>"
               "<row r='1'>%s</row><row r='3'>%s%s%s</row>"
               "<row r='4'><c r='A4'><v>1234567</v></c>%s</row>"
               "<row r='5'>%s%s%s</row></sheetData></worksheet>" % (
                   MAIN, _t("A1", "ANIM2027 class list"),
                   _t("A3", "Student ID"), _t("B3", "Name"), _t("C3", "Email"),
                   _t("B4", "Ann Lee"),
                   _t("A5", "s1111111"), _t("B5", "Cat Van Wu"), _t("C5", "cat@example.com")))
xl_students = sg_people.read_class_list(xl_path)
check("Excel class list: title row skipped, numbers read, names split for ShotGrid",
      [(s["id"], s["first"], s["last"], s["email"]) for s in xl_students]
      == [("s1234567", "Ann", "Lee", ""), ("s1111111", "Cat Van", "Wu", "cat@example.com")])
made = sg_people.new_people_csv(xl_students + [{"id": "e102587", "first": "Luke",
                                                 "last": "Richardson", "email": ""}],
                               os.path.join(tmp, sg_people.people_csv_name(xl_path)))
with open(made, encoding="utf-8", newline="") as f:
    people_csv = f.read()
check("not on ShotGrid -> a People Import CSV where staff save it, ShotGrid's field names; "
      "students are Artists, staff's group is left to whoever uploads it",
      os.path.basename(made) == "class list_for_shotgrid.csv"
      and people_csv == "First Name,Last Name,Email,RMIT ID,Permission Group\r\n"
      "Ann,Lee,s1234567@student.rmit.edu.au,s1234567,Artist\r\n"
      "Cat Van,Wu,cat@example.com,s1111111,Artist\r\n"
      "Luke,Richardson,,e102587,\r\n")
check("no one missing: no CSV", sg_people.new_people_csv([], made) is None)
# pipingHot never creates people: dsc only lets its website add them
# (tried 2026-12-03).
check("nothing left that creates people on the site",
      not any(hasattr(sg_people, n) for n in ("add_to_site", "check_new_person"))
      and "NewPersonDialog" not in open(
          os.path.join(os.path.dirname(os.path.abspath(__file__)), "desktop_tabs.py"),
          encoding="utf-8").read())

# ---------------------------------------------------------------------------
# Shots & assets
# ---------------------------------------------------------------------------

sg = FakeShotgun()
P = sg.add("Project", name="Test film", users=[])
PID = P["id"]
for code, kind in (("Layout", "Shot"), ("Animation", "Shot"), ("FX", "Shot"), ("Light", "Shot"),
                   ("Comp", "Shot"), ("Model", "Asset"), ("Rig", "Asset"), ("Texture", "Asset"),
                   ("Character FX", "Asset")):
    sg.add("Step", code=code, entity_type=kind)
seq = sg.add("Sequence", code="SEQ010", project={"type": "Project", "id": PID})
old = sg.add("Shot", code="SEQ010_010", project={"type": "Project", "id": PID},
             sg_sequence={"type": "Sequence", "id": seq["id"], "name": "SEQ010"})
sg.add("Task", content="Layout", project={"type": "Project", "id": PID},
       entity={"type": "Shot", "id": old["id"]})

codes = sg_shots.shot_codes("SEQ010", 10, 3, 10)
check("shot codes", codes == ["SEQ010_010", "SEQ010_020", "SEQ010_030"])
new, have = sg_shots.plan_shots(codes, sg.find("Shot", []))
check("existing shot left alone", new == ["SEQ010_020", "SEQ010_030"] and have == ["SEQ010_010"])
made = sg_shots.create_shots(sg, PID, "SEQ020", ["SEQ020_010"], log=lambda *_: None)
seq20 = sg.find_one("Sequence", [["code", "is", "SEQ020"]])
tasks = [t for t in sg.find("Task", []) if t["entity"]["id"] == made[0]["id"]]
check("new sequence made, shot in it, its six Tasks under their Steps",
      seq20 and made[0]["sg_sequence"]["id"] == seq20["id"]
      and [t["content"] for t in tasks] == [n for n, _ in sg_shots.SHOT_TASKS]
      and all(t.get("step") for t in tasks))
todo = sg_shots.plan_shot_tasks(sg.find("Shot", []), sg.find("Task", []))
check("missing shot Tasks: the old shot's five (Layout is there)",
      [n for s, n in todo if s["id"] == old["id"]] == ["Blocking", "Final", "VFX", "Lighting",
                                                       "Compositing"]
      and not [1 for s, _ in todo if s["id"] == made[0]["id"]])
ref = sg.add("Shot", code="SEQ010_FULL_CUT", project={"type": "Project", "id": PID})
check("the reference shot (FULL_CUT) gets no Tasks", not [1 for s, _ in sg_shots.plan_shot_tasks(
    sg.find("Shot", []), sg.find("Task", [])) if s["id"] == ref["id"]])
check("asset names: one per line, blanks and repeats out",
      sg_shots.asset_names("Scout\n\n scout \nBackpack\n") == ["Scout", "Backpack"])
assets = sg_shots.create_assets(sg, PID, "Character", ["Scout"], log=lambda *_: None)
atasks = [t["content"] for t in sg.find("Task", []) if t["entity"]["id"] == assets[0]["id"]]
check("new character gets Model, Rig, Creature, LookDev", atasks == ["Model", "Rig", "Creature", "LookDev"])
check("a Graphic gets no Tasks", not [t for t in sg.find("Task", []) if t["entity"]["id"] ==
      sg_shots.create_assets(sg, PID, "Graphic", ["Logo"], log=lambda *_: None)[0]["id"]])
someone = sg.add("HumanUser", name="Ann")
other = sg.add("HumanUser", name="Bob")
task = sg.db["Task"][0]          # the stored row, so changes show
task["task_assignees"] = [{"type": "HumanUser", "id": other["id"]}]
sg_shots.assign(sg, [task["id"]], [someone["id"]])
check("assign adds, keeps who's there", sorted(u["id"] for u in task["task_assignees"]) ==
      sorted([someone["id"], other["id"]]))
sg_shots.assign(sg, [task["id"]], [other["id"]], remove=True)
check("unassign takes off only them", [u["id"] for u in task["task_assignees"]] == [someone["id"]])

# ---------------------------------------------------------------------------
# Edit
# ---------------------------------------------------------------------------

EDL = """TITLE: NWF cut 4
FCM: NON-DROP FRAME

001  AX       V     C        00:00:00:00 00:00:03:12 01:00:00:00 01:00:03:12
* FROM CLIP NAME: SEQ010_020_lighting_v008.mp4

002  AX       A     C        00:00:00:00 00:00:10:00 01:00:00:00 01:00:10:00
* FROM CLIP NAME: music.wav

003  AX       V     C        00:00:00:00 00:00:00:00 01:00:03:12 01:00:03:12
* FROM CLIP NAME: SEQ010_030.mp4
003  AX       V     D    012 00:00:00:00 00:00:02:00 01:00:03:12 01:00:05:12
* FROM CLIP NAME: SEQ010_030.mp4

004  TITLE    V     C        00:00:00:00 00:00:01:00 01:00:05:12 01:00:06:12
* FROM CLIP NAME: Title card

005  AX       V     C        00:00:00:05 00:00:01:05 01:00:06:12 01:00:07:12
* FROM CLIP NAME: SEQ020_010.mov
"""
parsed = sg_edl = sg_edit.parse_edl(EDL, 24)
check("EDL: picture events only, dissolve's empty half out, clip names read",
      [(e["event"], e["clip"]) for e in parsed["events"]] ==
      [(1, "SEQ010_020_lighting_v008.mp4"), (3, "SEQ010_030.mp4"), (4, "Title card"),
       (5, "SEQ020_010.mov")] and parsed["title"] == "NWF cut 4")
check("timecode to frames", sg_edit.tc_frames("01:00:03:12", 24) == 86400 + 84
      and sg_edit.frames_tc(86484, 24) == "01:00:03:12")
shots = sg_edit.project_shots(sg, PID)
for code in ("SEQ010_020", "SEQ010_030", "SEQ010_0300"):
    if code not in shots:
        shots[code] = sg.add("Shot", code=code, project={"type": "Project", "id": PID},
                             sg_sequence={"type": "Sequence", "id": seq["id"], "name": "SEQ010"})
matched, unmatched = sg_edit.match_shots(parsed["events"], list(shots))
check("clips matched to shots (not SEQ010_0300); title card left out",
      [c for _, c in matched] == ["SEQ010_020", "SEQ010_030", "SEQ020_010"]
      and [e["clip"] for e in unmatched] == ["Title card"])
check("the edit's shots come from SEQ010 and SEQ020",
      sg_edit.shot_sequences(matched, shots) == ["SEQ010", "SEQ020"])
check("the film's sequences, by code, to pick from",
      [q["code"] for q in sg_edit.project_sequences(sg, PID)] == ["SEQ010", "SEQ020"])
picked = sg_edit.project_sequences(sg, PID)[0]
cuts = sg_edit.plan_cuts(matched, shots, 24, picked)
first = cuts[0]["items"][0]
check("one Cut on the sequence picked, every shot in edit order (SEQ020's too)",
      [(c["sequence"]["code"], [i["code"] for i in c["items"]]) for c in cuts] ==
      [("SEQ010", ["SEQ010_020", "SEQ010_030", "SEQ020_010"])]
      and [i["cut_order"] for i in cuts[0]["items"]] == [1, 2, 3])
check("frames: source in/out inclusive, edit from 1",
      (first["cut_item_in"], first["cut_item_out"], first["cut_item_duration"],
       first["edit_in"], first["edit_out"]) == (0, 83, 84, 1, 84)
      and cuts[0]["items"][2]["edit_in"] == 157 and cuts[0]["items"][2]["cut_item_in"] == 5)

H = tempfile.mkdtemp(prefix="pipingHot_H_")
edl_path = os.path.join(tmp, "my cut.edl")
open(edl_path, "w").write(EDL)
prproj = os.path.join(tmp, "my cut.prproj")
open(prproj, "w").write("project")
sg.writes = []
names = sg_edit.publish_edit(sg, PID, H, "TST_SHF", "e131988", edl_path, cuts, 24,
                             project_file=prproj, title="NWF cut 4", log=lambda *_: None)
folder = os.path.join(H, "TST_SHF", "premiere", "cuts", "e131988")
check("files on H, versioned v001, read-only",
      sorted(os.listdir(folder)) == ["TST_SHF_e131988_edit_v001.edl",
                                     "TST_SHF_e131988_edit_v001.prproj"]
      and not os.stat(names["edl"]).st_mode & stat.S_IWRITE)
cut_rows = sg.find("Cut", [])
check("one Cut on the picked Sequence, fps a float, revision = version",
      [c["code"] for c in cut_rows] == ["TST_SHF_e131988_edit_v001"]
      and all(isinstance(c["fps"], float) and c["revision_number"] == 1 for c in cut_rows)
      and cut_rows[0]["entity"]["id"] == seq["id"])
items = sg.find("CutItem", [])
check("a CutItem per shot, linked to the Cut and its Shot",
      [(i["code"], i["cut"]["id"]) for i in items] ==
      [("SEQ010_020", cut_rows[0]["id"]), ("SEQ010_030", cut_rows[0]["id"]),
       ("SEQ020_010", cut_rows[0]["id"])])
s20 = sg.find_one("Shot", [["code", "is", "SEQ010_020"]])
check("no movies yet: the shot's frames count from 1001; shot cut fields follow the edit",
      (s20.get("sg_cut_in"), s20.get("sg_cut_out"), s20.get("sg_cut_duration"),
       s20.get("sg_cut_order")) == (1001, 1084, 84, 1)
      and (items[0]["cut_item_in"], items[0]["cut_item_out"]) == (1001, 1084))
check("the Cut says its items are the shots' own frames",
      sg_edit.SHOT_FRAMES_MARK in (cut_rows[0].get("description") or ""))
check("EDL attached to the Cut", len([w for w in sg.writes if w[0] == "upload"]) == 1)
again = sg_edit.publish_names(H, "TST_SHF", "e131988", edl_path)
check("next publish is v002; EDL only goes to premiere", again["version"] == 2
      and again["editor"] == "premiere" and again["project"] is None)
check("a Resolve project goes to davinciResolve",
      sg_edit.editor_for("cut.drp") == "davinciResolve")
try:
    sg_edit.copy_to_h(names, edl_path, log=lambda *_: None)
    refused = False
except RuntimeError:
    refused = True
check("never replaces a file on H", refused)

# Movies for RV (user 2026-12-09: RV didn't play the Cut; no item had a
# Version). Publish links what's there; Relink catches up later.
check("published before any movies: nothing linked yet",
      all(not i.get("version") for i in sg.find("CutItem", [])))
ptasks = dict((n, sg.add("Task", content=n, name=n)) for n in ("Final", "Lighting", "Layout"))
s30 = sg.find_one("Shot", [["code", "is", "SEQ010_030"]])


def pmovie(shot, code, task, **more):
    return sg.add("Version", code=code, project={"type": "Project", "id": PID},
                  entity={"type": "Shot", "id": shot["id"]},
                  sg_task={"type": "Task", "id": ptasks[task]["id"]},
                  sg_uploaded_movie={"name": code + ".mp4"}, **more)


# Publishes before 2026-12-09 wrote a local folder onto the Version.
anim20 = pmovie(s20, "SEQ010_020_e131988_anim_v003", "Final", sg_path_to_frames="D:/x/anim")
light20 = pmovie(s20, "SEQ010_020_e131988_light_v001", "Lighting",
                 sg_path_to_frames="G:/H/x/light", sg_path_to_movie="G:/H/x/light.mp4")
pmovie(s30, "SEQ010_030_e131988_cam_v001", "Layout")
anim30 = pmovie(s30, "SEQ010_030_e131988_anim_v001", "Final")
newest = sg_edit.newest_edit(sg, PID)
check("newest edit: the v001 Cut", [c["code"] for c in newest] == ["TST_SHF_e131988_edit_v001"])
got = sg_edit.link_movies(sg, PID, newest, log=lambda *_: None)
linked = dict((i["code"], (i.get("version") or {}).get("id")) for i in sg.find("CutItem", []))
check("each item on its shot's most finished movie (Lighting over anim, anim over cam)",
      linked == {"SEQ010_020": light20["id"], "SEQ010_030": anim30["id"], "SEQ020_010": None})
check("a shot with no movie is reported, not linked", got["no_movie"] == ["SEQ020_010"])
v20 = sg.find_one("Version", [["id", "is", light20["id"]]],
                  ["sg_path_to_frames", "sg_path_to_movie"])
check("a linked movie's local paths are cleared (RV streams ShotGrid's copy)",
      got["cleared"] == [light20["code"]] and not v20.get("sg_path_to_frames")
      and not v20.get("sg_path_to_movie"))
check("a movie the cut doesn't use keeps its paths",
      sg.find_one("Version", [["id", "is", anim20["id"]]],
                  ["sg_path_to_frames"]).get("sg_path_to_frames") == "D:/x/anim")
again = sg_edit.link_movies(sg, PID, newest, log=lambda *_: None)
check("relinking again changes nothing", again["linked"] == [] and again["cleared"] == [] and
      sorted(again["current"]) == ["SEQ010_020", "SEQ010_030"])
# RV plays each item's frames against its Version's First Frame (2026-12-14:
# 170's short render of the wrong frames played one frame): a movie that
# doesn't hold the cut's frames (SEQ010_020: 1001-1084) is passed over.
sg.update("Version", light20["id"], {"sg_first_frame": 1001, "sg_last_frame": 1050})
sg.update("Version", anim20["id"], {"sg_first_frame": 1001, "sg_last_frame": 1200})
short = sg_edit.link_movies(sg, PID, newest, log=lambda *_: None)
linked = dict((i["code"], (i.get("version") or {}).get("id")) for i in sg.find("CutItem", []))
check("relink: the most finished movie that holds the cut's frames (anim over a short render)",
      linked["SEQ010_020"] == anim20["id"])
check("covers: known frames must hold the cut; unknown ones count",
      sg_movies.covers({"sg_first_frame": 1001, "sg_last_frame": 1066}, (1075, 1140)) is False
      and sg_movies.covers({}, (1075, 1140)) and sg_movies.covers({"sg_first_frame": 1001}, (1075, 1140)))
sg.update("Version", light20["id"], {"sg_last_frame": 1200})
sg_edit.link_movies(sg, PID, newest, log=lambda *_: None)

# The shots' own frames (user 2026-12-14: "We aim to have every shot start
# at 1001 but not every shot will"). SEQ010_020's clip is a movie recorded
# in shotgridMovs as starting at 1075; SEQ010_030's has no record, so its
# most finished Version's first frame (anim30, 980) is used; SEQ020_010 has
# no movie: from 1001.
sg.update("Version", anim30["id"], {"sg_first_frame": 980})
edit_movies = tempfile.mkdtemp(prefix="shotgridMovs_")
with open(os.path.join(edit_movies, "SEQ010_020.mp4"), "wb") as f:
    f.write(b"clip")
with open(os.path.join(edit_movies, "SEQ010_030.mp4"), "wb") as f:
    f.write(b"another movie since")
with open(os.path.join(edit_movies, sg_movies.RECORD), "w") as f:
    json.dump({"SEQ010_020": {"version": anim20["id"], "code": anim20["code"], "size": 4,
                              "first": 1075},
               "SEQ010_030": {"version": 1, "size": 999, "first": 5}}, f)
starts = sg_edit.clip_starts(sg, PID, ["SEQ010_020", "SEQ010_030", "SEQ020_010"], edit_movies)
check("clip starts: the pulled movie's record, else the shot's newest movie, else 1001",
      dict((c, (v["first"], (v["version"] or {}).get("id"))) for c, v in starts.items()) ==
      {"SEQ010_020": (1075, anim20["id"]), "SEQ010_030": (980, anim30["id"]),
       "SEQ020_010": (1001, None)})
placed = sg_edit.place_cuts(sg_edit.plan_cuts(matched, shots, 24, picked), starts)
got = [(i["code"], i["cut_item_in"], i["cut_item_out"], i["cut_item_duration"],
        (i.get("version") or {}).get("id")) for i in placed[0]["items"]]
check("cut points become the shot's own frames, each item on the movie it was cut with",
      got == [("SEQ010_020", 1075, 1158, 84, anim20["id"]),
              ("SEQ010_030", 980, 1027, 48, anim30["id"]),
              ("SEQ020_010", 1006, 1029, 24, None)])
sg_edit.place_cuts(placed, starts)
check("placing twice doesn't add twice", placed[0]["items"][0]["cut_item_in"] == 1075)

# A movie of the whole cut (user 2026-12-14: "We should add an option to add
# a mov to the EDL upload in pipingHot"): to H beside the EDL, and to
# ShotGrid as a Version on the Sequence that is the Cut's own movie.
cut_mov = os.path.join(tmp, "my cut export.MOV")
open(cut_mov, "wb").write(b"the whole cut")
sg.writes = []
v2 = sg_edit.publish_edit(sg, PID, H, "TST_SHF", "e131988", edl_path,
                          sg_edit.plan_cuts(matched, shots, 24, picked), 24,
                          title="NWF cut 5", log=lambda *_: None, movie_file=cut_mov)
check("the cut's movie goes to H with the EDL, same name, read-only",
      v2["movie"] == os.path.join(folder, "TST_SHF_e131988_edit_v002.mov")
      and open(v2["movie"], "rb").read() == b"the whole cut"
      and not os.stat(v2["movie"]).st_mode & stat.S_IWRITE)
cut2 = sg.find_one("Cut", [["code", "is", "TST_SHF_e131988_edit_v002"]], ["version"])
mv = sg.find_one("Version", [["code", "is", "TST_SHF_e131988_edit_v002"]], ["entity"])
check("... and is the Cut's own Version on ShotGrid, on the Sequence, movie uploaded",
      mv and (cut2.get("version") or {}).get("id") == mv["id"]
      and (mv["entity"]["type"], mv["entity"]["id"]) == ("Sequence", seq["id"])
      and ("upload", "Version", mv["id"], "my cut export.MOV") in sg.writes)
check("the cut's movie is never a shot's movie (pull and Relink ignore it)",
      all((r["version"] or {}).get("id") != mv["id"] for r in sg_movies.plan(sg, PID, tmp))
      and all((i.get("version") or {}).get("id") != mv["id"] for i in sg.find("CutItem", [])))
real_upload = sg.upload
def broken_upload(*a, **k):
    raise RuntimeError("upload failed")
sg.upload = broken_upload
said = []
v3 = sg_edit.publish_edit(sg, PID, H, "TST_SHF", "e131988", edl_path,
                          sg_edit.plan_cuts(matched, shots, 24, picked), 24,
                          log=said.append, movie_file=cut_mov)
sg.upload = real_upload
check("a failed movie upload is reported; the Cut is still published and the movie is on H",
      sg.find_one("Cut", [["code", "is", "TST_SHF_e131988_edit_v003"]], ["id"])
      and os.path.isfile(v3["movie"])
      and any("cut's movie wasn't uploaded" in line for line in said))
check("no movie: none goes to H", sg_edit.publish_names(H, "TST_SHF", "e131988", edl_path)["movie"] is None)

# pipingHot updated while open (2026-12-14: edits v005 and v006 went out
# with the old code from a window opened a minute before the update): its
# code fingerprint changes, so the window refuses to act until restarted.
import updater
code_dir = os.path.join(tmp, "app_code")
os.makedirs(code_dir)
open(os.path.join(code_dir, "sg_edit.py"), "w").write("old = 1\n")
stamp = updater.code_stamp(code_dir)
check("pipingHot's code unchanged: not stale", not updater.code_changed(stamp, code_dir))
open(os.path.join(code_dir, "sg_edit.py"), "w").write("new = 1\n")
check("... its files replaced while open: stale", updater.code_changed(stamp, code_dir))

# ---------------------------------------------------------------------------
# Pull movies for the edit
# ---------------------------------------------------------------------------

msg = FakeShotgun()
mp = {"type": "Project", "id": 5}
s1 = msg.add("Shot", code="SEQ010_010", project=mp)
s2 = msg.add("Shot", code="SEQ010_020", project=mp)
msg.add("Shot", code="SEQ010_030", project=mp, sg_sequence={"type": "Sequence", "name": "EAP_010"})
msg.add("Shot", code="SEQ010_040", project=mp, sg_status_list="omt")
tasks = dict((n, msg.add("Task", name=n)) for n in ("Final", "Lighting", "Layout"))


def movie(shot, code, task, data=b"x", **more):
    return msg.add("Version", code=code, project=mp, entity={"type": "Shot", "id": shot["id"]},
                   sg_task={"type": "Task", "id": tasks[task]["id"]},
                   sg_uploaded_movie=dict({"name": code + ".mp4", "data": data}, **more))


light = movie(s1, "SEQ010_010_e1_render_v001", "Lighting", b"light")
movie(s1, "SEQ010_010_e1_anim_v005", "Final", b"anim")
movie(s2, "SEQ010_020_e1_anim_v001", "Final", b"one")
movie(s2, "SEQ010_020_e1_cam_v009", "Final", b"camera")
mdir = sg_movies.movie_folder(os.path.join(tempfile.mkdtemp(), "S"), "TST_SHF", "davinciResolve")
rows = sg_movies.plan(msg, 5, mdir)
got = dict((r["shot"], r["version"]["code"] if r["version"] else None) for r in rows)
check("most finished: the render over a newer animation; anim over a newer camera; omitted left out",
      got == {"SEQ010_010": "SEQ010_010_e1_render_v001", "SEQ010_020": "SEQ010_020_e1_anim_v001",
              "SEQ010_030": None})
check("each row says its sequence: ShotGrid's, else the start of the shot's name",
      [(r["shot"], r["sequence"]) for r in rows]
      == [("SEQ010_010", "SEQ010"), ("SEQ010_020", "SEQ010"), ("SEQ010_030", "EAP_010")])
check("one department only", dict((r["shot"], (r["version"] or {}).get("code")) for r in
      sg_movies.plan(msg, 5, mdir, "Animation"))["SEQ010_010"] == "SEQ010_010_e1_anim_v005")
check("nothing pulled yet", [r["state"] for r in rows] == [sg_movies.MISSING, sg_movies.MISSING,
                                                           sg_movies.NO_MOVIE])
quiet = lambda *_: None
pulled, failed = sg_movies.pull(msg, rows, mdir, log=quiet)
read = lambda n: open(os.path.join(mdir, n), "rb").read()
check("pulled under the shot's own name", pulled == ["SEQ010_010", "SEQ010_020"] and not failed
      and read("SEQ010_010.mp4") == b"light" and read("SEQ010_020.mp4") == b"one")
rows = sg_movies.plan(msg, 5, mdir)
check("then up to date, and nothing pulled again", rows[0]["state"] == sg_movies.CURRENT
      and sg_movies.pull(msg, rows, mdir, log=quiet) == ([], []))
movie(s2, "SEQ010_020_e1_anim_v002", "Final", b"two!")
movie(s1, "SEQ010_010_e1_render_v002", "Lighting", b"bad", fail=True)
os.chmod(os.path.join(mdir, "SEQ010_020.mp4"), stat.S_IREAD)
rows = sg_movies.plan(msg, 5, mdir)
check("a newer one on ShotGrid: out of date", rows[1]["state"] == sg_movies.OLD)
pulled, failed = sg_movies.pull(msg, rows, mdir, log=quiet)
check("replaced (even read-only); a failed download keeps the old movie and the rest carry on",
      pulled == ["SEQ010_020"] and failed[0][0] == "SEQ010_010"
      and read("SEQ010_020.mp4") == b"two!" and read("SEQ010_010.mp4") == b"light"
      and not [n for n in os.listdir(mdir) if n.endswith(".part")])
with open(os.path.join(mdir, "SEQ010_020.mp4"), "wb") as f:
    f.write(b"published here since")
check("a movie Publish put there since counts as out of date",
      sg_movies.plan(msg, 5, mdir)[1]["state"] == sg_movies.OLD)
check("ShotGrid is only read", not msg.writes)

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
