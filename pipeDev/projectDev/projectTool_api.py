"""
Project Tool — core (no UI, so it can be tested under mayapy)
Sets the Maya project to any asset or shot of a film the person is on in
ShotGrid, building the scratch folder structure when it isn't there yet,
and keeps that structure in step with the H drive.

Design: pipeDev/projectSwitcher_brief.md (DECIDED 2026-10-19), spec §3h
(scratch mirrors the H drive 1:1):
- Top level = the ShotGrid projects the person is on; each maps to its
  film folder on the H drive by <H>/<FILM>/pipeline.json's
  shotgrid_project_id.
- The whole film is listed (assets and shots); the person's own ShotGrid
  task assignments are highlighted, not used as a filter.
- Setting a project on a clean scratch drive lays down the film's full
  folder structure from the H drive (folders + workspace.mel, no files),
  plus scenes/<login>/ in that project, then sets the Maya project.
- When the H drive's structure changes the tool sees it and asks before
  updating. Things on scratch that are no longer on the H drive are listed,
  never deleted (they may hold work).
"""

import os
import re
import json
import shutil
import tempfile

import maya.cmds as cmds

import publishTool_api as pub
import pipeStudioLibrary as slib
from publishTool_api import PublishError

hfs = pub.hfs        # H as files or Google Drive (storageDev, 2026-12-03)

WORKSPACE = "workspace.mel"
# Settings key: who to be in ShotGrid on a machine whose Windows login isn't
# an RMIT login (home testing). Same idea as publish_as, for ShotGrid only.
SHOTGRID_AS = pub.SHOTGRID_AS
# Made on scratch by the tools or Maya, never on the H drive: not "extra".
SCRATCH_ONLY = (("maya", "publish"),)


# ---------------------------------------------------------------------------
# Who, and which ShotGrid projects
# ---------------------------------------------------------------------------

def rmit_id():
    """The RMIT staff/student number to find the person by in ShotGrid
    (HumanUser.sg_rmit_id): whoever is signed in (pipingHot), else the
    shotgrid_as setting, else the login."""
    return (pub._signed_in_id() or pub.clean_login(pub.load_config().get(SHOTGRID_AS, ""))
            or pub.who())


def shotgrid_user(sg=None):
    """The person's ShotGrid HumanUser, found by RMIT ID (sg_rmit_id),
    falling back to the student email login. None if ShotGrid doesn't know
    them."""
    sg = sg or pub._shotgrid().get_connection()
    number = rmit_id()
    fields = ["name", "login", "sg_rmit_id"]
    user = sg.find_one("HumanUser", [["sg_rmit_id", "is", number]], fields)
    if not user:
        user = sg.find_one("HumanUser", [["login", "is", "%s@student.rmit.edu.au" % number]],
                           fields)
    return user


def user_projects(user, sg=None):
    """[{"id", "name"}] of the ShotGrid projects the person is on."""
    sg = sg or pub._shotgrid().get_connection()
    projects = sg.find("Project", [["users", "in", [{"type": "HumanUser", "id": user["id"]}]]],
                       ["name"])
    return sorted(({"id": p["id"], "name": p["name"]} for p in projects),
                  key=lambda p: p["name"].lower())


def films_by_project(h_root):
    """{ShotGrid project id: film folder name} for every film on the H
    drive with a pipeline.json."""
    found = {}
    if not h_root or not hfs.isdir(h_root):
        return found
    for name in sorted(hfs.listdir(h_root)):
        if pub.FILM_FOLDER_RE.match(name) and hfs.isdir(os.path.join(h_root, name)):
            try:
                config = pub.load_film_config(h_root, name)
            except PublishError:
                continue
            if config.get("shotgrid_project_id"):
                found[config["shotgrid_project_id"]] = name
    return found


def assigned(user, project_id, sg=None):
    """{("Shot" | "Asset", code)} the person has a task on in this project."""
    sg = sg or pub._shotgrid().get_connection()
    tasks = sg.find("Task", [["project", "is", {"type": "Project", "id": project_id}],
                             ["task_assignees", "in", [{"type": "HumanUser", "id": user["id"]}]]],
                    ["entity"])
    return set((t["entity"]["type"], t["entity"]["name"]) for t in tasks if t.get("entity"))


# ---------------------------------------------------------------------------
# What's in a film
# ---------------------------------------------------------------------------

def film_projects(h_root, film):
    """Every Maya project (asset or shot) of the film on the H drive, as
    [{"kind": "asset" | "shot", "group", "name", "rel"}]. rel is the path
    below the drive root, e.g. ["NWF_SHF", "maya", "assets", "prop", "backpack"]."""
    found = []
    if hfs.is_cloud(h_root):
        # Google Drive: from the film's saved folder list (_dirs), not by
        # listing every asset type and sequence (5 s on Drive).
        dirs, _ = _dirs(h_root, film)
        rels = [r for r in dirs if len(r) == 5 and r[1] == "maya"]
        for r in sorted((r for r in rels if r[2] == "assets"), key=lambda r: (r[3], r[4].lower())):
            found.append({"kind": "asset", "group": r[3], "name": r[4], "rel": list(r)})
        for r in sorted(r for r in rels if r[2] == "sequences"):
            found.append({"kind": "shot", "group": r[3], "name": r[4], "rel": list(r)})
        return found
    for asset_type, asset in pub.list_h_assets(h_root, film):
        found.append({"kind": "asset", "group": asset_type, "name": asset,
                      "rel": [film, "maya", "assets", asset_type, asset]})
    seq_dir = os.path.join(h_root, film, "maya", "sequences")
    if hfs.isdir(seq_dir):
        for seq in sorted(hfs.listdir(seq_dir)):
            if not hfs.isdir(os.path.join(seq_dir, seq)):
                continue
            for shot in sorted(hfs.listdir(os.path.join(seq_dir, seq))):
                if hfs.isdir(os.path.join(seq_dir, seq, shot)):
                    found.append({"kind": "shot", "group": seq, "name": shot,
                                  "rel": [film, "maya", "sequences", seq, shot]})
    return found


def is_assigned(project, mine):
    """Does a film project match one of the person's ShotGrid assignments?
    Shot folders use the ShotGrid code as is; asset folders are camelCase
    versions of the asset code (spec §3f), so compare loosely."""
    entity = "Shot" if project["kind"] == "shot" else "Asset"
    key = pub._match_key(project["name"])
    return any(t == entity and pub._match_key(code) == key for t, code in mine)


# ---------------------------------------------------------------------------
# Folder structure: H drive -> scratch, 1:1
# ---------------------------------------------------------------------------

# H on Google Drive: the film's folders kept in one file on H, so the
# structure check reads one file, not every folder (user 2026-12-03: "lets
# do the propper fix now"; searching took 40 s). H is add-only: a change
# adds the next version, never edits one. Refresh in the Project Tool
# searches again and adds a version if anything changed.
STRUCTURE_FILE = "pipe_structure_v%03d.json"
_STRUCTURE_RE = re.compile(r"^pipe_structure_v(\d{3})\.json$")


def _structure_versions(top):
    try:
        names = hfs.listdir(top)
    except OSError:
        return []
    return sorted(int(m.group(1)) for m in map(_STRUCTURE_RE.match, names) if m)


def _read_structure(top, version):
    data = hfs.read_json(os.path.join(top, STRUCTURE_FILE % version))
    return (set(tuple(d) for d in data["folders"]),
            set(tuple(w) for w in data["workspaces"]))


def _save_structure(top, version, dirs, workspaces):
    """Add the next version of the film's folder list to H. A failure only
    means the next check searches again."""
    try:
        by = pub.who()
    except Exception:       # noqa: BLE001 (no login set: still save it)
        by = ""
    temp = tempfile.mkdtemp(prefix="pipeStructure_")
    local = os.path.join(temp, STRUCTURE_FILE % version)
    try:
        with open(local, "w", encoding="utf-8") as f:
            json.dump({"folders": sorted(dirs), "workspaces": sorted(workspaces),
                       "saved_by": by}, f)
        hfs.send([(local, os.path.join(top, STRUCTURE_FILE % version))])
    except Exception:       # noqa: BLE001 (someone added it at the same moment, offline...)
        pass
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def _dirs(root, film, rescan=False):
    """Every folder of the film below root, as relative path tuples
    (film first), plus the set of those holding a workspace.mel. H on
    Google Drive: from the film's newest pipe_structure file unless
    rescan (or there's none yet); a search saves a new one if it differs."""
    top = os.path.join(root, film)
    if hfs.is_cloud(top):
        versions = _structure_versions(top)
        kept = None
        if versions:
            try:
                kept = _read_structure(top, versions[-1])
            except (OSError, ValueError, KeyError, TypeError):
                kept = None
        if kept and not rescan:
            return kept
        found = _scan_dirs(top, film)
        if found[0] and found != kept:
            _save_structure(top, (versions[-1] + 1) if versions else 1, *found)
        return found
    return _scan_dirs(top, film)


def _scan_dirs(top, film):
    dirs, workspaces = set(), set()
    if not hfs.isdir(top):
        return dirs, workspaces
    # Google Drive: every folder from a few searches (tree), not one by one.
    walked = hfs.tree(top, (WORKSPACE,)) if hfs.is_cloud(top) else os.walk(top)
    for dirpath, dirnames, filenames in walked:
        # Studio Library folders aren't structure: they come and go with
        # people's poses, and set_studio_library brings them down with
        # their files (spec §4b).
        dirnames[:] = [d for d in dirnames if d != slib.FOLDER]
        rel = (film,) + tuple(p for p in os.path.relpath(dirpath, top).split(os.sep) if p != ".")
        if slib.FOLDER in rel:
            continue
        dirs.add(rel)
        if WORKSPACE in filenames:
            workspaces.add(rel)
    return dirs, workspaces


def _scratch_only(rel):
    return any(rel[1:1 + len(p)] == p for p in SCRATCH_ONLY)


# Folders in a project's scenes\ that aren't anyone's: the departments' work
# folders and Maya's own workspace folder (scenes\edits).
_NOT_PEOPLE = set(code for _, code in pub.DEPARTMENTS) | {"edits"}


def _publish_folder(rel):
    """True for a person's publish folder on the H drive, or a folder in it:
    <asset or shot>\\scenes\\<login>\\. H only: the structure copy leaves
    them off scratch, where working files go in scenes\\<dept>\\<login>\\
    (user, 2026-11-19: scenes\\e131988 "should not be appearing in this
    place")."""
    return (len(rel) >= 7 and rel[1] == "maya" and rel[2] in ("sequences", "assets")
            and rel[5] == "scenes" and rel[6] not in _NOT_PEOPLE)


def structure_diff(h_root, scratch_root, film, rescan=False):
    """How the film's folders on scratch differ from the H drive:
    {"on_scratch": the film exists on scratch,
     "missing": folders on H not on scratch (sorted rel tuples),
     "workspaces": of those + existing ones, where workspace.mel is missing,
     "gone": asset/shot projects on scratch that the H drive no longer has}."""
    h_dirs, h_ws = _dirs(h_root, film, rescan)
    s_dirs, s_ws = _dirs(scratch_root, film)
    h_projects = set(tuple(p["rel"]) for p in film_projects(h_root, film))
    s_projects = set(tuple(p["rel"]) for p in film_projects(scratch_root, film)) \
        if s_dirs else set()
    return {
        "on_scratch": bool(s_dirs),
        "missing": sorted(r for r in h_dirs - s_dirs if not _publish_folder(r)),
        "workspaces": sorted(h_ws - s_ws),
        "gone": sorted(r for r in s_projects - h_projects if not _scratch_only(r)),
    }


def describe_diff(diff):
    """Plain-language summary of new projects in a diff, e.g. 'new shots:
    EAP_010_110; new assets: willieWagtail'."""
    new = [r for r in diff["missing"] if len(r) == 5 and r[1] == "maya"
           and r[2] in ("sequences", "assets")]
    shots = sorted(r[4] for r in new if r[2] == "sequences")
    assets = sorted(r[4] for r in new if r[2] == "assets")
    parts = []
    if shots:
        parts.append("new shots: " + ", ".join(shots))
    if assets:
        parts.append("new assets: " + ", ".join(assets))
    # Someone's scenes\model\<login>\ etc. (pub.WORK_FOLDERS) in assets and
    # scenes\anim\<login>\ etc. (pub.SHOT_WORK_FOLDERS) in shots: name
    # whose, and where. (Their H publish folder, scenes\<login>\, isn't
    # copied to scratch: _publish_folder.)
    def person(r):
        if len(r) < 7 or r[1] != "maya" or r[2] not in ("sequences", "assets") \
                or r[5] != "scenes" or r[:5] in new:
            return None
        work = pub.WORK_FOLDERS if r[2] == "assets" else pub.SHOT_WORK_FOLDERS
        if len(r) == 8 and r[6] in work:
            return r[7]
        return None
    people = sorted(set((person(r), r[4]) for r in diff["missing"] if person(r)))
    if people:
        parts.append("new people's folders: " + ", ".join("%s (in %s)" % p for p in people))
    # Folders inside a new shot/asset (scenes, images...) aren't news.
    others = len([r for r in diff["missing"] if r not in new
                  and not any(r[:5] == n for n in new)
                  and not person(r)
                  and not (len(r) == 4 and r[1] == "maya" and r[2] in ("sequences", "assets"))])
    if others:
        parts.append("%d other new folder(s)" % others)
    return "; ".join(parts)


def update_structure(h_root, scratch_root, film, diff=None, progress=None):
    """Bring scratch in line with the H drive: create every missing folder
    and copy in missing workspace.mel files. Never removes or overwrites
    anything. Returns (folders made, workspaces copied)."""
    diff = diff or structure_diff(h_root, scratch_root, film)
    total = len(diff["missing"])
    for i, rel in enumerate(diff["missing"]):
        os.makedirs(os.path.join(scratch_root, *rel), exist_ok=True)
        if progress and (i % 50 == 0 or i == total - 1):
            progress(i + 1, total)
    for rel in diff["workspaces"]:
        src = os.path.join(h_root, *(rel + (WORKSPACE,)))
        dest = os.path.join(scratch_root, *(rel + (WORKSPACE,)))
        if not os.path.exists(dest):
            if hfs.is_cloud(src):
                hfs.fetch(src, dest)        # a plain, writable copy
            else:
                shutil.copyfile(src, dest)  # a plain, writable copy
    return len(diff["missing"]), len(diff["workspaces"])


# ---------------------------------------------------------------------------
# Setting the project
# ---------------------------------------------------------------------------

def scratch_project(scratch_root, rel):
    return os.path.join(scratch_root, *rel)


def current_project():
    return os.path.normpath(cmds.workspace(query=True, rootDirectory=True) or "")


def set_project(h_root, scratch_root, rel, login=None, progress=None):
    """Make sure the project exists on scratch (laying down the film's full
    structure first on a clean scratch drive), make scenes/<login>/, and set
    it as the Maya project. Returns (project path, what was done)."""
    h_root, scratch_root = pub.resolve_root(h_root), pub.resolve_root(scratch_root)
    pub.check_roots(h_root, scratch_root)
    film = rel[0]
    done = []
    if not hfs.isdir(os.path.join(h_root, *rel)):
        raise PublishError("%s isn't on the H drive any more." % "\\".join(rel))
    project = scratch_project(scratch_root, rel)
    if not os.path.isdir(os.path.join(scratch_root, film)):
        # Clean scratch drive: the film's whole structure, 1:1.
        folders, _ = update_structure(h_root, scratch_root, film, progress=progress)
        done.append("built %s's folder structure on scratch (%d folders)" % (film, folders))
    elif not os.path.isfile(os.path.join(project, WORKSPACE)):
        # The film is there but this project is new on the H drive: build
        # just this one. The rest of any H-drive change waits for the
        # student to say yes to the update (they're asked separately).
        diff = structure_diff(h_root, scratch_root, film)
        inside = lambda r: r[:len(rel)] == tuple(rel)
        diff = {"missing": [r for r in diff["missing"] if inside(r)],
                "workspaces": [r for r in diff["workspaces"] if inside(r)]}
        folders, _ = update_structure(h_root, scratch_root, film, diff=diff)
        done.append("made %s on scratch (%d folders)" % (rel[-1], folders))
    login = login or pub.who()
    # Only the department work folders: no scenes\<login>\ on scratch (that's
    # the H drive's publish folder; see _publish_folder).
    work = pub.WORK_FOLDERS if rel[2] == "assets" else pub.SHOT_WORK_FOLDERS
    mine = [pub.work_folder(project, code, login) for code in work]
    for folder in mine:
        if not os.path.isdir(folder):
            os.makedirs(folder)
            done.append("made your %s folder" % os.path.relpath(folder, project))
    done += set_studio_library(h_root, scratch_root, rel, login)
    pub.set_maya_project(project)
    done.append("Maya project set")
    return project, done


def set_studio_library(h_root, scratch_root, rel, login):
    """Spec §4b: a shot gets the person's own data\\studioLibrary\\<login>
    folder; the show library and their shot libraries come down from the H
    drive; Studio Library is pointed at the show library and (for a shot)
    their shot library. Never stops the project being set: problems come
    back as a line in what was done."""
    done = []
    film = rel[0]
    project = scratch_project(scratch_root, rel)
    is_shot = len(rel) == 5 and rel[2] == "sequences"
    try:
        shot_lib = slib.shot_library(project, login) if is_shot else None
        if shot_lib and not os.path.isdir(shot_lib):
            os.makedirs(shot_lib)
            done.append("made your Studio Library folder for this shot "
                        "(data\\studioLibrary\\%s)" % login)
        text = slib.describe(dict(slib.restore(h_root, scratch_root, film, login), kept=[]),
                             "brought down from the H drive")
        if text:
            done.append(text)
        show_lib = slib.show_library(scratch_root, film)
        if not os.path.isdir(show_lib):
            os.makedirs(show_lib)
        names = slib.configure(film, show_lib, shot_lib, rel[-1] if is_shot else None)
        if names:
            done.append("Studio Library set to %s (reopen Studio Library if it's open)"
                        % " and ".join(names))
        elif names is None:
            done.append("Studio Library isn't installed, so it wasn't set up")
    except Exception as e:
        done.append("Studio Library not set up: %s" % e)
    return done
