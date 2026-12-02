"""
A project's design and putting it on ShotGrid: pipingHot's Project Build
tab, without the window (plain Python 3, no Qt, no Maya).

Decided 2026-12-02 (DESKTOP_TOOL.md "Sequences, assignments, milestones and
templates"):
- Staff name any number of sequences, each Film or Assignment (ShotGrid's
  Sequence Type field).
- A Film sequence has a number of shots (<SEQ>_010, _020, ...) and may
  have one milestone (name + due date).
- An Assignment has one shot per student on the project, named exactly
  their student number, the student assigned to its Tasks, and one due
  date. Students taken off the project have their shots Omitted (never
  deleted); back on, the shots come back.
- Project milestones: names staff choose, one due date each.
- Which Tasks a class's shots and assets get: ticked departments (each
  brings the Tasks the pipe publishes to) plus staff's own Task names.
- Templates: a design without its dates, shared on H.

The design lives in the film's pipeline.json ("design"). Putting it on
ShotGrid only adds, except: sequence types fill in when blank, milestone
due dates follow the design, assignment shots are omitted / restored with
their students. Milestones are Tasks ticked "milestone" with a due date:
on the Sequence, or on the project (no entity) for project milestones.
"""

import copy
import datetime
import json
import os
import re

import asset_tasks
import h_sync
import sg_people

FILM, ASSIGNMENT = "film", "assignment"
TYPE_VALUES = {FILM: "Film", ASSIGNMENT: "Assignment"}   # Sequence.sg_sequence_type
OMITTED, ACTIVE = "omt", "wtg"                            # Shot.sg_status_list
DUE = "Due"                                               # an assignment's milestone Task
# The project's own due date (Project Build, on the Project line; user
# 2026-12-02). Project.end_date can't be set through the API, so it's a
# project milestone Task like the staff-named ones.
PROJECT_DUE = "Project due"
# Departments (LOCKED 2026-10-30, PIPE_RULES) and the Tasks each brings,
# the ones the pipe publishes to (publishTool_api.SHOT_TASKS / ASSET_TASKS).
SHOT_DEPARTMENTS = (("Layout", ("Layout",)), ("Animation", ("Blocking", "Final")),
                    ("FX", ("VFX",)), ("Lighting", ("Lighting",)))
ASSET_DEPARTMENTS = (("Modeling", ("Model", "Environment")), ("Rigging", ("Rig",)),
                     ("Creature", ("Creature",)), ("LookDev", ("LookDev",)))
DEPARTMENTS = tuple(d for d, _ in ASSET_DEPARTMENTS + SHOT_DEPARTMENTS)
# The Shot Step each shot Task sits under (staff's own Tasks: none).
SHOT_STEPS = {"Layout": "Layout", "Blocking": "Animation", "Final": "Animation", "VFX": "FX",
              "Lighting": "Light", "Compositing": "Comp"}
FILM_SHOT_STEP = 10
TEMPLATES = os.path.join("_pipingHot", "templates")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july", "august",
                "september", "october", "november", "december")


def parse_date(text):
    """A date as staff type it -> 'YYYY-MM-DD', or None if it isn't one.
    Day first, as in Australia (user 2026-12-02: a typed 30/06/2027 was
    silently not saved): 30/06/2027, 30-6-27, 30.6.2027, 30 June 2027,
    30 Jun 27; and 2027-06-30. Never month first."""
    text = (text or "").strip().lower().rstrip(".")
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{1,2})[-/. ](\d{1,2}|[a-z]+)[-/., ]+(\d{2}|\d{4})$", text)
        if not m:
            return None
        d, y = int(m.group(1)), int(m.group(3))
        month = m.group(2)
        if month.isdigit():
            mo = int(month)
        else:                           # jun, june, sept: 3+ letters of the name
            mo = next((i + 1 for i, name in enumerate(_MONTH_NAMES)
                       if len(month) >= 3 and name.startswith(month)), None)
            if mo is None:
                return None
        y += 2000 if y < 100 else 0
    try:
        return datetime.date(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# The design
# ---------------------------------------------------------------------------

def new_design():
    return {"departments": list(DEPARTMENTS), "extra_tasks": [], "milestones": [],
            "sequences": [], "due": ""}


def normal(design):
    """A complete design (missing keys filled in, unknown departments out)."""
    d = new_design()
    d.update(copy.deepcopy(design or {}))
    d["departments"] = [x for x in DEPARTMENTS if x in d["departments"]]
    d["extra_tasks"] = [t.strip() for t in d["extra_tasks"] if t and t.strip()]
    d["due"] = (d.get("due") or "").strip()
    return d


def shot_tasks(design):
    """The Task names a shot gets: the ticked departments' then staff's own."""
    d = normal(design)
    names = [t for dept, tasks in SHOT_DEPARTMENTS if dept in d["departments"] for t in tasks]
    return names + [t for t in d["extra_tasks"] if t.lower() not in [n.lower() for n in names]]


def asset_task_names(design):
    d = normal(design)
    return set(t for dept, tasks in ASSET_DEPARTMENTS if dept in d["departments"] for t in tasks)


def validate(design):
    """[problem] with the design ([] = fine)."""
    d, problems, seen = normal(design), [], set()
    for seq in d["sequences"]:
        name = seq.get("name") or ""
        if not _NAME.match(name):
            problems.append("'%s': a sequence name is letters, numbers and _ and starts with a "
                            "letter." % name)
        if name.lower() in seen:
            problems.append("Two sequences are called %s." % name)
        seen.add(name.lower())
        if seq.get("type") not in (FILM, ASSIGNMENT):
            problems.append("%s: Film or Assignment?" % name)
        if seq.get("type") == FILM and int(seq.get("shots") or 0) < 0:
            problems.append("%s: shots can't be fewer than 0." % name)
        for ms in _seq_milestones(seq):
            if ms["due"] and not _DATE.match(ms["due"]):
                problems.append("%s: '%s' isn't a date (day first: 30/06/2027)." % (name, ms["due"]))
    if d["due"] and not _DATE.match(d["due"]):
        problems.append("Project due date: '%s' isn't a date (day first: 30/06/2027)." % d["due"])
    for ms in d["milestones"]:
        if not (ms.get("name") or "").strip():
            problems.append("A project milestone has no name.")
        elif ms["name"].strip().lower() == PROJECT_DUE.lower():
            problems.append("'%s' is the project's own due date (next to New project): give "
                            "the milestone another name." % PROJECT_DUE)
        if ms.get("due") and not _DATE.match(ms["due"]):
            problems.append("%s: '%s' isn't a date (day first: 30/06/2027)." % (ms.get("name"), ms["due"]))
    return problems


def _seq_milestones(seq):
    """[{name, due}] a sequence puts on ShotGrid: an assignment's due date,
    a film sequence's own milestone (if it has one)."""
    if seq.get("type") == ASSIGNMENT:
        return [{"name": DUE, "due": seq.get("due") or ""}] if seq.get("due") else []
    ms = seq.get("milestone") or {}
    return [{"name": ms["name"].strip(), "due": ms.get("due") or ""}] \
        if (ms.get("name") or "").strip() else []


def load_design(h_root, film):
    with open(os.path.join(h_root, film, h_sync.FILM_CONFIG), "r") as f:
        return normal(json.load(f).get("design"))


def save_design(h_root, film, design):
    """The design into the film's pipeline.json (its other settings kept)."""
    path = os.path.join(h_root, film, h_sync.FILM_CONFIG)
    with open(path, "r") as f:
        config = json.load(f)
    config["design"] = normal(design)
    with open(path, "w") as f:
        json.dump(config, f, indent=2)
    return path


def save_due(h_root, film, due):
    """Only the project's due date into its saved design (the rest of the
    saved design, and any unsaved edits in the window, untouched)."""
    typed = (due or "").strip()
    due = parse_date(typed) or ""
    if typed and not due:
        raise ValueError("'%s' isn't a date (day first: 30/06/2027)." % typed)
    design = load_design(h_root, film)
    if design["due"] == due:
        return None
    design["due"] = due
    return save_design(h_root, film, design)


# ---------------------------------------------------------------------------
# Templates (shared on H, no dates)
# ---------------------------------------------------------------------------

def template_folder(h_root):
    return os.path.join(h_root, TEMPLATES)


def as_template(design):
    """The design without its dates: next year's dates are entered fresh."""
    d = normal(design)
    d["due"] = ""
    for ms in d["milestones"]:
        ms["due"] = ""
    for seq in d["sequences"]:
        seq.pop("due", None)
        if seq.get("milestone"):
            seq["milestone"]["due"] = ""
    return d


def template_names(h_root):
    folder = template_folder(h_root)
    return sorted(n[:-5] for n in (os.listdir(folder) if os.path.isdir(folder) else [])
                  if n.lower().endswith(".json"))


def template_path(h_root, name):
    clean = re.sub(r"[^A-Za-z0-9 _-]", "", name or "").strip()
    if not clean:
        raise ValueError("Give the template a name (letters, numbers, spaces, - and _).")
    return os.path.join(template_folder(h_root), clean + ".json")


def save_template(h_root, name, design, note=""):
    path = template_path(h_root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"name": name, "note": note, "saved": datetime.date.today().isoformat(),
                   "design": as_template(design)}, f, indent=2)
    return path


def load_template(h_root, name):
    with open(template_path(h_root, name), "r") as f:
        return normal(json.load(f).get("design"))


# ---------------------------------------------------------------------------
# What ShotGrid has
# ---------------------------------------------------------------------------

def shotgrid_state(sg, project_id):
    project = {"type": "Project", "id": project_id}
    return {
        "sequences": sg.find("Sequence", [["project", "is", project]], ["code", "sg_sequence_type"]),
        "shots": sg.find("Shot", [["project", "is", project]],
                         ["code", "sg_sequence", "sg_status_list"]),
        "tasks": sg.find("Task", [["project", "is", project]],
                         ["content", "entity", "milestone", "due_date", "task_assignees"]),
        "people": sg_people.site_people(sg),
        "schema": {
            "sequence_types": _valid(sg, "Sequence", "sg_sequence_type"),
            "shot_statuses": _valid(sg, "Shot", "sg_status_list"),
        },
    }


def _valid(sg, entity_type, field):
    props = sg.schema_field_read(entity_type, field)[field]["properties"]
    return list(props.get("valid_values", {}).get("value") or [])


def students_on(state, project_id):
    """{student id: user} for the students on the project (staff never get
    assignment shots), and [user] students with no RMIT ID."""
    found, no_id = {}, []
    for user in state["people"]:
        if not sg_people.on_project(user, project_id) or sg_people.is_staff(user):
            continue
        sid = sg_people.normal_id(user.get("sg_rmit_id")) or sg_people.student_id_of(user)
        if sid:
            found[sid] = user
        else:
            no_id.append(user)
    return found, no_id


# ---------------------------------------------------------------------------
# The plan: design vs ShotGrid (nothing written)
# ---------------------------------------------------------------------------

def plan(design, state, project_id, only_students=False):
    """What putting the design on ShotGrid would do. only_students: just
    the assignment shots that follow the student list (People tab Save)."""
    d = normal(design)
    p = {"schema": [], "sequences": [], "sequence_types": [], "shots": [], "omit": [],
         "restore": [], "tasks": [], "assign": [], "milestones": [], "due_dates": [],
         "notes": []}
    seq_by_name = dict((s["code"].lower(), s) for s in state["sequences"])
    shots_in = {}
    for shot in state["shots"]:
        sid = (shot.get("sg_sequence") or {}).get("id")
        shots_in.setdefault(sid, {})[shot["code"].lower()] = shot
    tasks_on = {}
    for t in state["tasks"]:
        e = t.get("entity") or {}
        tasks_on.setdefault((e.get("type"), e.get("id")), {})[(t["content"] or "").lower()] = t
    students, no_id = students_on(state, project_id)
    task_names = shot_tasks(d)

    if any(s.get("type") == ASSIGNMENT for s in d["sequences"]):
        if OMITTED not in state["schema"]["shot_statuses"]:
            p["schema"].append(("Shot", "sg_status_list", OMITTED,
                                "add the Omitted status to shots (for students taken off)"))
        if no_id:
            p["notes"].append("No RMIT ID, so no assignment shot (fill it in on the People "
                              "tab): %s" % ", ".join(u["name"] for u in no_id))
        if not students:
            p["notes"].append("No students on the project yet: each gets their assignment "
                              "shots when they're added (People tab).")
    if not only_students:
        for kind in (FILM, ASSIGNMENT):
            if any(s.get("type") == kind for s in d["sequences"]) and \
                    TYPE_VALUES[kind] not in state["schema"]["sequence_types"]:
                p["schema"].append(("Sequence", "sg_sequence_type", TYPE_VALUES[kind],
                                    "add '%s' to Sequence Type" % TYPE_VALUES[kind]))

    for seq in d["sequences"]:
        if only_students and seq["type"] != ASSIGNMENT:
            continue
        name, kind = seq["name"], seq["type"]
        existing = seq_by_name.get(name.lower())
        if not existing and only_students:
            p["notes"].append("%s isn't on ShotGrid yet: Apply the design on Project Build."
                              % name)
            continue
        if not existing:
            p["sequences"].append({"name": name, "type": kind})
        elif not only_students:
            have = existing.get("sg_sequence_type")
            if not have:
                p["sequence_types"].append((existing, TYPE_VALUES[kind]))
            elif have != TYPE_VALUES[kind]:
                p["notes"].append("%s is %s on ShotGrid, %s in the design: left as it is."
                                  % (name, have, TYPE_VALUES[kind]))
        shots = shots_in.get((existing or {}).get("id"), {})
        if kind == FILM:
            # Every shot made counts, omitted ones too: omitting one by hand
            # takes it out of the film; Apply doesn't make a replacement.
            made = list(shots.values())
            want = int(seq.get("shots") or 0)
            numbers = [int(m.group(1)) for m in (re.match(r"^%s_(\d+)$" % re.escape(name),
                                                          s["code"], re.IGNORECASE)
                                                 for s in shots.values()) if m]
            nxt = (max(numbers) if numbers else 0) + FILM_SHOT_STEP
            for _ in range(max(0, want - len(made))):
                p["shots"].append({"sequence": name, "code": "%s_%03d" % (name, nxt),
                                   "student": None, "tasks": task_names})
                nxt += FILM_SHOT_STEP
            if len(made) > want:
                p["notes"].append("%s has %d shots on ShotGrid, the design %d: none omitted "
                                  "(omit shots in Shots & assets)." % (name, len(made), want))
        else:
            for sid, user in sorted(students.items()):
                shot = shots.get(sid)
                if not shot:
                    p["shots"].append({"sequence": name, "code": sid, "student": user,
                                       "tasks": task_names})
                elif shot.get("sg_status_list") == OMITTED:
                    p["restore"].append(shot)
            for code, shot in sorted(shots.items()):
                if code not in students and _is_student_code(code) \
                        and shot.get("sg_status_list") != OMITTED:
                    p["omit"].append(shot)
        # Missing Tasks (and the student on them) on shots ShotGrid has.
        for shot in shots.values():
            if shot.get("sg_status_list") == OMITTED:
                continue
            on = tasks_on.get(("Shot", shot["id"]), {})
            student = students.get(shot["code"].lower()) if kind == ASSIGNMENT else None
            if not only_students or student:
                for t in task_names:
                    if t.lower() not in on:
                        p["tasks"].append({"shot": shot, "name": t, "student": student})
            if student:
                for t in on.values():
                    if t.get("milestone"):
                        continue
                    if student["id"] not in [u["id"] for u in t.get("task_assignees") or []]:
                        p["assign"].append((t, student))
        if not only_students:
            for ms in _seq_milestones(seq):
                _plan_milestone(p, tasks_on.get(("Sequence", (existing or {}).get("id")), {}),
                                ms, {"sequence": name})
    if not only_students:
        project_tasks = tasks_on.get((None, None), {})
        if d["due"]:
            _plan_milestone(p, project_tasks, {"name": PROJECT_DUE, "due": d["due"]},
                            {"sequence": None})
        for ms in d["milestones"]:
            _plan_milestone(p, project_tasks, {"name": ms["name"].strip(), "due": ms.get("due")},
                            {"sequence": None})
    return p


def _is_student_code(code):
    return bool(sg_people.STUDENT_ID.match(code or ""))


def _plan_milestone(p, existing_tasks, ms, where):
    task = existing_tasks.get(ms["name"].lower())
    if not task:
        p["milestones"].append(dict(where, name=ms["name"], due=ms["due"] or None))
    elif (task.get("due_date") or None) != (ms["due"] or None):
        p["due_dates"].append((task, ms["due"] or None))


def plan_size(p):
    return sum(len(p[k]) for k in ("schema", "sequences", "sequence_types", "shots", "omit",
                                   "restore", "tasks", "assign", "milestones", "due_dates"))


def describe(p):
    """Lines saying what the plan does, for the window."""
    lines = []
    if p["schema"]:
        lines.append("ShotGrid site settings (once, for every project): " +
                     "; ".join(x[3] for x in p["schema"]))
    for s in p["sequences"]:
        lines.append("New %s sequence %s" % (TYPE_VALUES[s["type"]].lower(), s["name"]))
    for seq, value in p["sequence_types"]:
        lines.append("%s marked %s" % (seq["code"], value))
    by_seq = {}
    for s in p["shots"]:
        by_seq.setdefault(s["sequence"], []).append(s["code"])
    for seq, codes in by_seq.items():
        lines.append("New shots in %s (%d): %s" % (seq, len(codes), _short(codes)))
    if p["omit"]:
        lines.append("Omit (students taken off): %s" % _short(_shot_label(s) for s in p["omit"]))
    if p["restore"]:
        lines.append("Restore (students back): %s" % _short(_shot_label(s) for s in p["restore"]))
    if p["tasks"]:
        lines.append("Missing Tasks on existing shots: %d" % len(p["tasks"]))
    if p["assign"]:
        lines.append("Students assigned to their own shot's Tasks: %d" % len(p["assign"]))
    for m in p["milestones"]:
        lines.append("Milestone %s%s%s" % (m["name"], " (%s)" % m["sequence"] if m["sequence"]
                                           else " (project)", ", due %s" % m["due"] if m["due"]
                                           else ""))
    for task, due in p["due_dates"]:
        lines.append("Milestone %s due %s" % (task["content"], due or "(no date)"))
    return lines + ["Note: " + n for n in p["notes"]]


def _shot_label(shot):
    return "%s/%s" % ((shot.get("sg_sequence") or {}).get("name") or "?", shot["code"])


def _short(names, limit=10):
    names = list(names)
    return ", ".join(names[:limit]) + (" and %d more" % (len(names) - limit)
                                       if len(names) > limit else "")


# ---------------------------------------------------------------------------
# Putting it on ShotGrid
# ---------------------------------------------------------------------------

def apply(sg, project_id, p, log=print):
    project = {"type": "Project", "id": project_id}
    for entity_type, field, value, _ in p["schema"]:
        values = _valid(sg, entity_type, field)
        if value not in values:
            try:
                sg.schema_field_update(entity_type, field, {"valid_values": values + [value]})
            except Exception as e:
                raise RuntimeError("ShotGrid wouldn't change its %s %s list (%s). Ask a "
                                   "ShotGrid admin to add '%s', then try again."
                                   % (entity_type, field, e, value))
            log("ShotGrid: %s %s now has %s" % (entity_type, field, value))
    seqs = dict((s["code"].lower(), s) for s in sg.find(
        "Sequence", [["project", "is", project]], ["code"]))
    for s in p["sequences"]:
        seqs[s["name"].lower()] = sg.create("Sequence", {
            "project": project, "code": s["name"], "sg_sequence_type": TYPE_VALUES[s["type"]]})
        log("New sequence %s (%s)" % (s["name"], TYPE_VALUES[s["type"]]))
    if p["sequence_types"]:
        sg.batch([{"request_type": "update", "entity_type": "Sequence", "entity_id": seq["id"],
                   "data": {"sg_sequence_type": value}} for seq, value in p["sequence_types"]])
    steps = dict((s["code"], {"type": "Step", "id": s["id"]})
                 for s in sg.find("Step", [["entity_type", "is", "Shot"]], ["code"]))

    def task_data(shot_id, name, student):
        data = {"project": project, "content": name, "entity": {"type": "Shot", "id": shot_id}}
        if SHOT_STEPS.get(name) in steps:
            data["step"] = steps[SHOT_STEPS[name]]
        if student:
            data["task_assignees"] = [{"type": "HumanUser", "id": student["id"]}]
        return {"request_type": "create", "entity_type": "Task", "data": data}

    if p["shots"]:
        made = sg.batch([{"request_type": "create", "entity_type": "Shot", "data": {
            "project": project, "code": s["code"], "sg_status_list": ACTIVE,
            "sg_sequence": {"type": "Sequence", "id": seqs[s["sequence"].lower()]["id"]}}}
            for s in p["shots"]])
        batch = [task_data(shot["id"], name, s["student"])
                 for s, shot in zip(p["shots"], made) for name in s["tasks"]]
        if batch:
            sg.batch(batch)
        log("New shots: %d, with %d Tasks" % (len(made), len(batch)))
    if p["tasks"]:
        sg.batch([task_data(t["shot"]["id"], t["name"], t["student"]) for t in p["tasks"]])
        log("Missing Tasks made: %d" % len(p["tasks"]))
    if p["assign"]:
        sg.batch([{"request_type": "update", "entity_type": "Task", "entity_id": t["id"],
                   "data": {"task_assignees": [{"type": "HumanUser", "id": u["id"]}]},
                   "multi_entity_update_modes": {"task_assignees": "add"}}
                  for t, u in p["assign"]])
        log("Students assigned to their shots' Tasks: %d" % len(p["assign"]))
    for shots, status, word in ((p["omit"], OMITTED, "Omitted"), (p["restore"], ACTIVE, "Restored")):
        if shots:
            sg.batch([{"request_type": "update", "entity_type": "Shot", "entity_id": s["id"],
                       "data": {"sg_status_list": status}} for s in shots])
            log("%s: %s" % (word, _short(_shot_label(s) for s in shots)))
    for m in p["milestones"]:
        data = {"project": project, "content": m["name"], "milestone": True,
                "due_date": m["due"]}
        if m["sequence"]:
            data["entity"] = {"type": "Sequence", "id": seqs[m["sequence"].lower()]["id"]}
        sg.create("Task", data)
        log("Milestone %s%s" % (m["name"], " on %s" % m["sequence"] if m["sequence"] else ""))
    if p["due_dates"]:
        sg.batch([{"request_type": "update", "entity_type": "Task", "entity_id": t["id"],
                   "data": {"due_date": due}} for t, due in p["due_dates"]])
        log("Milestone dates updated: %d" % len(p["due_dates"]))


def omit_shots(sg, shot_ids, restore=False):
    """Staff omitting (or restoring) shots by hand. Never deletes."""
    if shot_ids:
        sg.batch([{"request_type": "update", "entity_type": "Shot", "entity_id": i,
                   "data": {"sg_status_list": ACTIVE if restore else OMITTED}}
                  for i in shot_ids])
    return len(shot_ids)
