# pipingHot's project design (sg_design): sequences (film / assignment),
# shots per student, omit / restore, Tasks by department, milestones,
# templates. Plain Python, no Maya, no Qt; ShotGrid is faked.
# Run with any Python 3:  python test_design.py
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_sync
import sg_design
from fake_shotgun import FakeShotgun

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


def quiet(*_):
    pass


sg = FakeShotgun()
P = sg.add("Project", name="Class film", users=[])
PID = P["id"]
PROJ = {"type": "Project", "id": PID}
for code in ("Layout", "Animation", "FX", "Light", "Comp"):
    sg.add("Step", code=code, entity_type="Shot")
staff = sg.add("HumanUser", name="Teacher", login="teacher@rmit.edu.au", sg_rmit_id="e131988",
               sg_status_list="act", projects=[PROJ])
ann = sg.add("HumanUser", name="Ann", login="s1234567@student.rmit.edu.au", sg_rmit_id=None,
             sg_status_list="act", projects=[PROJ])
bob = sg.add("HumanUser", name="Bob", login="s7654321@student.rmit.edu.au", sg_rmit_id="s7654321",
             sg_status_list="act", projects=[PROJ])
nobody = sg.add("HumanUser", name="No ID", login="someone@gmail.com", sg_rmit_id=None,
                sg_status_list="act", projects=[])
# an existing film sequence with two shots
seq10 = sg.add("Sequence", code="SEQ010", project=PROJ, sg_sequence_type=None)
for n in (10, 20):
    sg.add("Shot", code="SEQ010_%03d" % n, project=PROJ, sg_status_list="wtg",
           sg_sequence={"type": "Sequence", "id": seq10["id"]})

design = sg_design.normal({
    "departments": ["Modeling", "Rigging", "LookDev", "Layout", "Animation", "Lighting"],
    "extra_tasks": ["Storyboard"],
    "milestones": [{"name": "Animatic", "due": "2027-04-01"}, {"name": "Picture lock", "due": ""}],
    "sequences": [
        {"name": "SEQ010", "type": "film", "shots": 4,
         "milestone": {"name": "Layout lock", "due": "2027-05-01"}},
        {"name": "A1", "type": "assignment", "due": "2027-03-20"},
        {"name": "A2", "type": "assignment", "due": ""},
    ]})

check("design: unknown departments out, FX unticked -> no VFX; own Tasks after the pipe's",
      sg_design.shot_tasks(design) == ["Layout", "Blocking", "Final", "Lighting", "Storyboard"])
check("asset Tasks follow the departments (no Creature)",
      sg_design.asset_task_names(design) == {"Model", "Environment", "Rig", "LookDev"})
check("design checks: bad names, repeats, dates", sg_design.validate(design) == [] and
      len(sg_design.validate({"sequences": [{"name": "1bad", "type": "film"},
                                            {"name": "A1", "type": "assignment", "due": "soon"},
                                            {"name": "a1", "type": "assignment"}]})) == 3)

state = sg_design.shotgrid_state(sg, PID)
plan = sg_design.plan(design, state, PID)
check("site settings asked for: Omit for shots, Film + Assignment sequence types",
      sorted(x[2] for x in plan["schema"]) == ["Assignment", "Film", "omt"])
check("new sequences A1, A2; SEQ010 marked Film",
      [s["name"] for s in plan["sequences"]] == ["A1", "A2"]
      and [(s["code"], v) for s, v in plan["sequence_types"]] == [("SEQ010", "Film")])
codes = [(s["sequence"], s["code"]) for s in plan["shots"]]
check("film: two more shots after the last; assignments: a shot per student, named by number",
      codes == [("SEQ010", "SEQ010_030"), ("SEQ010", "SEQ010_040"),
                ("A1", "s1234567"), ("A1", "s7654321"), ("A2", "s1234567"), ("A2", "s7654321")])
check("staff and people with no RMIT ID get no assignment shot",
      not [s for s in plan["shots"] if s["student"] and s["student"]["id"] == staff["id"]])
check("existing film shots get their missing Tasks", len([t for t in plan["tasks"]
                                                          if t["shot"]["code"] == "SEQ010_010"]) == 5)
check("milestones: Layout lock on SEQ010, A1's Due (A2 has no date), project Animatic + Picture lock",
      sorted([(m["sequence"], m["name"], m["due"]) for m in plan["milestones"]], key=str) ==
      sorted([("SEQ010", "Layout lock", "2027-05-01"), ("A1", "Due", "2027-03-20"),
              (None, "Animatic", "2027-04-01"), (None, "Picture lock", None)], key=str))
check("the plan reads as lines", any("New shots in A1" in l for l in sg_design.describe(plan)))

sg.writes = []
sg_design.apply(sg, PID, plan, log=quiet)
check("site settings changed", "omt" in sg.schema[("Shot", "sg_status_list")]
      and sg.schema[("Sequence", "sg_sequence_type")] == ["Film", "Assignment"])
a1 = sg.find_one("Sequence", [["code", "is", "A1"]])
check("A1 made as an Assignment", a1["sg_sequence_type"] == "Assignment")
ann_a1 = [s for s in sg.find("Shot", []) if s["code"] == "s1234567"
          and s["sg_sequence"]["id"] == a1["id"]][0]
ann_tasks = [t for t in sg.find("Task", []) if (t.get("entity") or {}).get("id") == ann_a1["id"]]
check("Ann's A1 shot has the design's Tasks, Ann on each",
      [t["content"] for t in ann_tasks] == sg_design.shot_tasks(design)
      and all(t["task_assignees"][0]["id"] == ann["id"] for t in ann_tasks))
check("Tasks under their Steps; staff's own Task with none",
      all(t.get("step") for t in ann_tasks if t["content"] != "Storyboard")
      and not [t for t in ann_tasks if t["content"] == "Storyboard"][0].get("step"))
ms = [t for t in sg.find("Task", []) if t.get("milestone")]
check("milestone Tasks: due dates; project ones on no entity",
      sorted([(t["content"], (t.get("entity") or {}).get("type"), t["due_date"]) for t in ms],
             key=str) == sorted([("Animatic", None, "2027-04-01"), ("Due", "Sequence", "2027-03-20"),
                          ("Layout lock", "Sequence", "2027-05-01"), ("Picture lock", None, None)],
                         key=str))
state = sg_design.shotgrid_state(sg, PID)
check("applied twice: nothing left to do", sg_design.plan_size(sg_design.plan(design, state, PID)) == 0)

# A date changes; a student leaves; another joins
design["milestones"][0]["due"] = "2027-04-08"
sg.find_one("HumanUser", [["id", "is", bob["id"]]])  # (still there)
next(u for u in sg.db["HumanUser"] if u["id"] == bob["id"])["projects"] = []
cat = sg.add("HumanUser", name="Cat", login="s1111111@student.rmit.edu.au", sg_rmit_id="s1111111",
             sg_status_list="act", projects=[PROJ])
state = sg_design.shotgrid_state(sg, PID)
students = sg_design.plan(design, state, PID, only_students=True)
check("People Save: Cat gets a shot in each assignment, Bob's are omitted, dates left alone",
      sorted((s["sequence"], s["code"]) for s in students["shots"]) ==
      [("A1", "s1111111"), ("A2", "s1111111")]
      and sorted(s["code"] for s in students["omit"]) == ["s7654321", "s7654321"]
      and not students["due_dates"] and not students["milestones"])
sg_design.apply(sg, PID, students, log=quiet)
full = sg_design.plan(design, sg_design.shotgrid_state(sg, PID), PID)
check("the date change is picked up by a full Apply", [(t["content"], d) for t, d in full["due_dates"]]
      == [("Animatic", "2027-04-08")] and not full["omit"] and not full["shots"])
sg_design.apply(sg, PID, full, log=quiet)

# The project's own due date (Film folders, next to New project)
design["due"] = "2027-06-30"
due = sg_design.plan(design, sg_design.shotgrid_state(sg, PID), PID)
check("project due date: a 'Project due' milestone on the project (no entity)",
      [(m["sequence"], m["name"], m["due"]) for m in due["milestones"]]
      == [(None, sg_design.PROJECT_DUE, "2027-06-30")] and sg_design.plan_size(due) == 1)
sg_design.apply(sg, PID, due, log=quiet)
design["due"] = "2027-07-07"
moved = sg_design.plan(design, sg_design.shotgrid_state(sg, PID), PID)
check("... moving it changes that Task's date, nothing else",
      [(t["content"], d) for t, d in moved["due_dates"]] == [(sg_design.PROJECT_DUE, "2027-07-07")]
      and sg_design.plan_size(moved) == 1)
sg_design.apply(sg, PID, moved, log=quiet)
check("... a bad date, or a milestone taking its name, is refused",
      sg_design.validate(dict(design, due="next week"))
      and sg_design.validate(dict(design, milestones=[{"name": "project due", "due": ""}])))
next(u for u in sg.db["HumanUser"] if u["id"] == bob["id"])["projects"] = [PROJ]
back = sg_design.plan(design, sg_design.shotgrid_state(sg, PID), PID, only_students=True)
check("Bob back: his shots restored, not made again",
      sorted(s["code"] for s in back["restore"]) == ["s7654321", "s7654321"] and not back["shots"])
sg_design.apply(sg, PID, back, log=quiet)
check("restored shots are active again", all(s["sg_status_list"] == "wtg" for s in sg.find("Shot", [])
                                             if s["code"] == "s7654321"))
check("nothing was ever deleted", not [w for w in sg.writes if w[0] == "delete"])

# Staff omit a film shot by hand; the design doesn't bring it back
shot40 = next(s for s in sg.find("Shot", []) if s["code"] == "SEQ010_040")
sg_design.omit_shots(sg, [shot40["id"]])
again = sg_design.plan(design, sg_design.shotgrid_state(sg, PID), PID)
check("an omitted film shot stays out: Apply makes no replacement", not again["shots"])

# Duplicate shot names across assignments are fine (different sequences)
names = [s["code"] for s in sg.find("Shot", []) if s["code"] == "s1234567"]
check("Ann has a shot named s1234567 in both assignments", len(names) == 2)

# Templates on H, without dates; design in pipeline.json
H = tempfile.mkdtemp(prefix="pipingHot_design_")
os.makedirs(os.path.join(H, "TST_CLA"))
with open(os.path.join(H, "TST_CLA", h_sync.FILM_CONFIG), "w") as f:
    json.dump({"shotgrid_project_id": PID, "shotgrid_project_name": "Class film"}, f)
sg_design.save_design(H, "TST_CLA", design)
with open(os.path.join(H, "TST_CLA", h_sync.FILM_CONFIG)) as f:
    saved = json.load(f)
check("design saved in pipeline.json beside its settings", saved["shotgrid_project_id"] == PID
      and saved["design"]["sequences"][1]["name"] == "A1")
sg_design.save_due(H, "TST_CLA", "2027-11-11")
with open(os.path.join(H, "TST_CLA", h_sync.FILM_CONFIG)) as f:
    after = json.load(f)
check("the due date field saves only the date (the rest of the saved design stays)",
      after["design"]["due"] == "2027-11-11"
      and after["design"]["sequences"] == saved["design"]["sequences"]
      and sg_design.save_due(H, "TST_CLA", "2027-11-11") is None)
pd = sg_design.parse_date
check("dates as staff type them, day first (30/06/2027 was silently not saved)",
      [pd(t) for t in ("30/06/2027", "30-6-27", "30.6.2027", "30 June 2027", "30 jun 27",
                       "1 Sept 2027", "2027-06-30", "2027/6/30", " 30/06/2027 ")]
      == ["2027-06-30"] * 5 + ["2027-09-01"] + ["2027-06-30"] * 3)
check("... never month first, and not-dates refused",
      [pd(t) for t in ("06/30/2027", "31/02/2027", "next week", "30/06", "", "30 Ju 2027")]
      == [None] * 6)
sg_design.save_due(H, "TST_CLA", "1/12/2027")
check("the due box saves 1/12/2027 as 2027-12-01",
      sg_design.load_design(H, "TST_CLA")["due"] == "2027-12-01")
sg_design.save_due(H, "TST_CLA", "2027-11-11")
try:
    sg_design.save_due(H, "TST_CLA", "2027-11")
    half = False
except ValueError:
    half = True
check("... a half-typed date isn't saved", half and sg_design.load_design(H, "TST_CLA")["due"]
      == "2027-11-11")
sg_design.save_template(H, "Year 2 class", design, note="worked well")
check("template listed, on H under _pipingHot", sg_design.template_names(H) == ["Year 2 class"]
      and os.path.isfile(os.path.join(H, "_pipingHot", "templates", "Year 2 class.json")))
t = sg_design.load_template(H, "Year 2 class")
check("a template keeps names, departments, Tasks, shot counts but no dates",
      [m["name"] for m in t["milestones"]] == ["Animatic", "Picture lock"]
      and all(not m["due"] for m in t["milestones"]) and t["due"] == ""
      and "due" not in t["sequences"][1] and t["sequences"][0]["milestone"]["due"] == ""
      and t["sequences"][0]["shots"] == 4 and t["extra_tasks"] == ["Storyboard"])
check("the templates folder isn't taken for a film", "_pipingHot" not in h_sync.films_on(H))

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
