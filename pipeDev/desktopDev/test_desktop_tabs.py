# pipingHot's People, Shots & assets and Edit logic (sg_people, sg_shots,
# sg_edit): plain Python, no Maya, no Qt. ShotGrid is faked, so nothing
# touches the real site. Run with any Python 3:  python test_desktop_tabs.py
import os
import sys
import stat
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sg_people
import sg_shots
import sg_edit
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
made = sg_people.new_people_csv(xl_path, xl_students)
with open(made, encoding="utf-8", newline="") as f:
    people_csv = f.read()
check("not on ShotGrid -> a People Import CSV beside the list, ShotGrid's field names",
      os.path.basename(made) == "class list_not_on_shotgrid_shotgrid.csv"
      and people_csv == "First Name,Last Name,Email,RMIT ID\r\n"
      "Ann,Lee,s1234567@student.rmit.edu.au,s1234567\r\n"
      "Cat Van,Wu,cat@example.com,s1111111\r\n")
# New people on the site (staff only; user 2026-12-03)
site = FakeShotgun()
site.add("PermissionRuleSet", code="admin", display_name="Admin", entity_type="HumanUser")
site.add("PermissionRuleSet", code="artist", display_name="Artist", entity_type="HumanUser")
proj = site.add("Project", name="Class", users=[])
old = site.add("HumanUser", name="Old Gone", login="old@rmit.edu.au", email="old@rmit.edu.au",
               sg_status_list="dis", sg_rmit_id=None, projects=[])
check("permission groups: Artist first", [g[1] for g in sg_people.permission_groups(site)]
      == ["artist", "admin"])
quiet = []
done = sg_people.add_to_site(site, proj["id"], [
    {"first": "Cat Van", "last": "Wu", "email": "S1111111@student.rmit.edu.au", "id": "s1111111"},
    {"first": "Old", "last": "Gone", "email": "old@rmit.edu.au", "id": "e100000"},
    {"first": "No", "last": "Mail", "email": "", "id": "s2222222"}], log=quiet.append)
made_user = next(u for u in site.db["HumanUser"] if u.get("firstname") == "Cat Van")
check("a new person: made with login = email, RMIT ID, Artist, on the project",
      made_user["login"] == made_user["email"] == "s1111111@student.rmit.edu.au"
      and made_user["sg_rmit_id"] == "s1111111"
      and made_user["permission_rule_set"]["id"] == site.db["PermissionRuleSet"][1]["id"]
      and made_user["id"] in [u["id"] for u in proj["users"]])
check("someone switched off is switched back on, never made twice",
      old["sg_status_list"] == "act" and old["sg_rmit_id"] == "e100000"
      and len([u for u in site.db["HumanUser"] if u.get("email") == "old@rmit.edu.au"]) == 1
      and old["id"] in [u["id"] for u in proj["users"]])
check("no email: not added, and said why", done[2][1] is None and "email" in done[2][2]
      and len(site.db["HumanUser"]) == 2)
check("a name and an email are needed; an RMIT ID must look like one",
      sg_people.check_new_person({"first": "A", "email": "a@b.co", "id": ""}) is None
      and sg_people.check_new_person({"first": "", "last": "", "email": "a@b.co"}) == "a name"
      and "RMIT ID" in sg_people.check_new_person({"first": "A", "email": "a@b.co", "id": "x1"}))
check("... never replacing one already there",
      sg_people.new_people_csv(xl_path, xl_students) != made
      and sg_people.new_people_csv(xl_path, []) is None)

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
cuts = sg_edit.plan_cuts(matched, shots, 24)
first = cuts[0]["items"][0]
check("one Cut per sequence, in edit order",
      [(c["sequence"]["name"], [i["code"] for i in c["items"]]) for c in cuts] ==
      [("SEQ010", ["SEQ010_020", "SEQ010_030"]), ("SEQ020", ["SEQ020_010"])])
check("frames: source in/out inclusive, edit from 1",
      (first["cut_item_in"], first["cut_item_out"], first["cut_item_duration"],
       first["edit_in"], first["edit_out"]) == (0, 83, 84, 1, 84)
      and cuts[1]["items"][0]["edit_in"] == 157 and cuts[1]["items"][0]["cut_item_in"] == 5)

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
check("two Cuts on their Sequences, fps a float, revision = version",
      [c["code"] for c in cut_rows] == ["TST_SHF_e131988_edit_v001_SEQ010",
                                        "TST_SHF_e131988_edit_v001_SEQ020"]
      and all(isinstance(c["fps"], float) and c["revision_number"] == 1 for c in cut_rows)
      and cut_rows[0]["entity"]["id"] == seq["id"])
items = sg.find("CutItem", [])
check("a CutItem per shot, linked to its Cut and Shot",
      [(i["code"], i["cut"]["id"]) for i in items] ==
      [("SEQ010_020", cut_rows[0]["id"]), ("SEQ010_030", cut_rows[0]["id"]),
       ("SEQ020_010", cut_rows[1]["id"])])
s20 = sg.find_one("Shot", [["code", "is", "SEQ010_020"]])
check("shot cut fields follow the edit", (s20.get("sg_cut_in"), s20.get("sg_cut_out"),
                                          s20.get("sg_cut_duration"), s20.get("sg_cut_order"))
      == (0, 83, 84, 1))
check("EDL attached to each Cut", len([w for w in sg.writes if w[0] == "upload"]) == 2)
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

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
