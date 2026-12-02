"""
Sequences, shots, assets and their Tasks on a film's ShotGrid project:
pipingHot's Shots & assets tab, without the window (plain Python 3, no Qt,
no Maya), so the student app can share it.

Only adds: existing shots, assets and Tasks are never renamed, edited or
removed (like asset_tasks.py). Assigning a Task adds or removes people on
it and nothing else. Folders on H come afterwards from the Project Build
tab (h_sync), as for anything made on ShotGrid.
"""

import re

import asset_tasks
import h_sync

# A shot's Tasks: the ones every NWF shot has (2026-12-02, no Task
# template), with the Shot Step each sits under. Publish uses Layout,
# Final (Animation), VFX (FX) and Lighting (publishTool_api.SHOT_TASKS).
SHOT_TASKS = (("Layout", "Layout"), ("Blocking", "Animation"), ("Final", "Animation"),
              ("VFX", "FX"), ("Lighting", "Light"), ("Compositing", "Comp"))
ASSET_TYPES = ("Character", "Prop", "Vehicle", "Environment", "Graphic")
CODE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def shot_codes(sequence, first, count, step=10, digits=3):
    """['SEQ010_010', 'SEQ010_020', ...]: count shots from first, every step."""
    if not CODE.match(sequence or ""):
        raise ValueError("A sequence code is letters, numbers and _ (e.g. SEQ010).")
    if count < 1 or first < 0 or step < 1:
        raise ValueError("Count and step are 1 or more, and the first number 0 or more.")
    return ["%s_%0*d" % (sequence, digits, first + i * step) for i in range(count)]


def asset_names(text):
    """The asset names typed one per line (blank lines and repeats left out)."""
    names, seen = [], set()
    for line in (text or "").splitlines():
        name = line.strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


# ---------------------------------------------------------------------------
# Reading ShotGrid
# ---------------------------------------------------------------------------

def contents(sg, project_id):
    """{"sequences": [{id, code}], "shots": [{id, code, sg_sequence}],
    "assets": [{id, code, sg_asset_type}], "tasks": [{id, content, entity,
    step, task_assignees}]} for a project."""
    project = {"type": "Project", "id": project_id}
    return {
        "sequences": sg.find("Sequence", [["project", "is", project]], ["code", "sg_sequence_type"],
                             order=[{"field_name": "code", "direction": "asc"}]),
        "shots": sg.find("Shot", [["project", "is", project]],
                         ["code", "sg_sequence", "sg_status_list"],
                         order=[{"field_name": "code", "direction": "asc"}]),
        "assets": sg.find("Asset", [["project", "is", project]], ["code", "sg_asset_type"],
                          order=[{"field_name": "code", "direction": "asc"}]),
        "tasks": sg.find("Task", [["project", "is", project]],
                         ["content", "entity", "step", "task_assignees", "milestone"]),
    }


def steps(sg, entity_type):
    """{step code: Step} for a pipeline's Steps (Shot or Asset)."""
    return dict((s["code"], {"type": "Step", "id": s["id"]})
                for s in sg.find("Step", [["entity_type", "is", entity_type]], ["code"]))


# ---------------------------------------------------------------------------
# Plans (nothing written)
# ---------------------------------------------------------------------------

def plan_shots(codes, existing):
    """(new codes, codes ShotGrid already has), matching in any case."""
    have = set((s.get("code") or "").lower() for s in existing)
    return ([c for c in codes if c.lower() not in have],
            [c for c in codes if c.lower() in have])


def plan_assets(names, existing):
    have = set((a.get("code") or "").lower() for a in existing)
    return ([n for n in names if n.lower() not in have],
            [n for n in names if n.lower() in have])


def task_names(names=None):
    """A shot's Task names: the film design's (sg_design.shot_tasks), else
    every NWF shot's (SHOT_TASKS)."""
    return list(names) if names is not None else [n for n, _ in SHOT_TASKS]


def plan_shot_tasks(shots, tasks, names=None):
    """[(shot, task name)] still to make. Names match in any case. The
    reference shot (FULL_CUT, the whole edit) and omitted shots get none,
    as h_sync makes no folder for them."""
    have = set(((t.get("entity") or {}).get("id"), (t.get("content") or "").strip().lower())
               for t in tasks if (t.get("entity") or {}).get("type") == "Shot")
    shots = [s for s in shots if not h_sync.REFERENCE_SHOT.search(s.get("code") or "")
             and s.get("sg_status_list") != h_sync.OMITTED]
    return [(shot, name) for shot in sorted(shots, key=lambda s: s["code"].lower())
            for name in task_names(names) if (shot["id"], name.lower()) not in have]


def plan_asset_tasks(assets, tasks, allowed=None):
    """asset_tasks.py's Tasks still to make, only the allowed names (the
    design's departments) when given."""
    asset_tasks_only = [t for t in tasks if (t.get("entity") or {}).get("type") == "Asset"]
    todo = asset_tasks.plan_tasks(assets, asset_tasks_only)
    return [(a, n) for a, n in todo if allowed is None or n in allowed]


# ---------------------------------------------------------------------------
# Writing (only adds)
# ---------------------------------------------------------------------------

def find_or_make_sequence(sg, project_id, code, log=print):
    project = {"type": "Project", "id": project_id}
    found = sg.find_one("Sequence", [["project", "is", project], ["code", "is", code]], ["code"])
    if found:
        return found
    log("Made sequence %s" % code)
    return sg.create("Sequence", {"project": project, "code": code})


def create_shots(sg, project_id, sequence_code, codes, log=print, names=None):
    """Make the shots (in the sequence, made if new) and their Tasks
    (names: the design's, see task_names). Returns the new Shots."""
    project = {"type": "Project", "id": project_id}
    sequence = find_or_make_sequence(sg, project_id, sequence_code, log=log)
    seq = {"type": "Sequence", "id": sequence["id"]}
    made = sg.batch([{"request_type": "create", "entity_type": "Shot",
                      "data": {"project": project, "code": code, "sg_sequence": seq}}
                     for code in codes]) if codes else []
    for shot in made:
        log("Made shot %s" % shot["code"])
    create_tasks(sg, project_id, [(s, name) for s in made for name in task_names(names)],
                 "Shot", log=log)
    return made


def create_assets(sg, project_id, asset_type, names, log=print, allowed=None):
    """Make the assets and their department Tasks (only the allowed names,
    the design's departments, when given). Returns the new Assets."""
    project = {"type": "Project", "id": project_id}
    made = sg.batch([{"request_type": "create", "entity_type": "Asset",
                      "data": {"project": project, "code": name, "sg_asset_type": asset_type}}
                     for name in names]) if names else []
    for asset in made:
        log("Made %s %s" % (asset_type.lower(), asset["code"]))
    create_tasks(sg, project_id, plan_asset_tasks(made, [], allowed), "Asset", log=log)
    return made


def create_tasks(sg, project_id, todo, entity_type, log=print):
    """Make [(entity, task name)] Tasks under their Steps. Returns how many."""
    if not todo:
        return 0
    project = {"type": "Project", "id": project_id}
    found = steps(sg, entity_type)
    step_of = dict(SHOT_TASKS) if entity_type == "Shot" else asset_tasks.STEP_OF
    # (staff's own Task names have no Step)
    batch = []
    for entity, name in todo:
        data = {"project": project, "content": name,
                "entity": {"type": entity_type, "id": entity["id"]}}
        if step_of.get(name) in found:
            data["step"] = found[step_of[name]]
        batch.append({"request_type": "create", "entity_type": "Task", "data": data})
    made = sg.batch(batch)
    log("Made %d %s Task(s)." % (len(made), entity_type.lower()))
    return len(made)


def assign(sg, task_ids, user_ids, remove=False):
    """Add (or with remove, take off) people on Tasks, leaving anyone else
    on them. Returns how many Tasks changed."""
    if not (task_ids and user_ids):
        return 0
    people = [{"type": "HumanUser", "id": i} for i in user_ids]
    sg.batch([{"request_type": "update", "entity_type": "Task", "entity_id": t,
               "data": {"task_assignees": people},
               "multi_entity_update_modes": {"task_assignees": "remove" if remove else "add"}}
              for t in task_ids])
    return len(task_ids)
