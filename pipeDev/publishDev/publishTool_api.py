"""
Publish Tool — core
Copies a saved scratch scene to the matching folder on the H drive as a
locked, versioned milestone. No UI, so it can be tested under mayapy.

Design: pipeDev/filmPipeline_spec.md §3h (drives, 1:1 mirror) and §3i
(tabs, department codes, where publishes land).

    scratch  G:\\scratch\\NWF_SHF\\maya\\assets\\prop\\backpack\\scenes\\anything\\backPackPrevis.mb
    H drive  G:\\H\\NWF_SHF\\maya\\assets\\prop\\backpack\\scenes\\model\\s1234567\\backpack_s1234567_model_v001.mb

Publishes are personal: each person's go in scenes\\<department>\\<login>\\,
the same path as their working folder on scratch (spec §4g, 2026-11-23;
before that scenes\\<login>\\, still read), with the login in the name, so
everyone has their own version series. Working files can be called
anything.

One click publishes: playblast (shotSub-style, default 2 frames) ->
copy to H drive -> ShotGrid Version on the matching Asset. The local
frames are removed once ShotGrid has them. Clearing an asset off scratch
lives in the Build tool (pipeDev/buildDev), not here.

v0: asset publishes only; the scene file (or the listed objects) is the
only thing published, not textures/references.
"""

import os
import re
import glob
import json
import stat
import shutil
import tempfile
import time
from datetime import datetime

# H as files or Google Drive (storageDev). From the dev folders, always
# the dev copy: an installed older hfs.py in Maya's scripts must not win.
_DEV_STORAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "storageDev")
if os.path.isfile(os.path.join(_DEV_STORAGE, "hfs.py")):
    import sys as _sys
    if _DEV_STORAGE not in _sys.path:
        _sys.path.insert(0, _DEV_STORAGE)
import hfs  # noqa: E402
# Publish hands the upload to a background process (user, 2026-12-11).
import publishTool_handoff as handoff  # noqa: E402
# The ShotGrid sign-in (sg_signin, shared with pipingHot): the same, from
# the dev folders the dev copy.
_DEV_DESKTOP = os.path.join(os.path.dirname(_DEV_STORAGE), "desktopDev")
if os.path.isfile(os.path.join(_DEV_DESKTOP, "sg_signin.py")):
    import sys as _sys
    if _DEV_DESKTOP not in _sys.path:
        _sys.path.insert(0, _DEV_DESKTOP)

import maya.cmds as cmds


# ---------------------------------------------------------------------------
# Departments — (tab label, code). The code is used in published filenames
# and as the department subfolder in a shot (§3i). Order = tab order.
# ---------------------------------------------------------------------------

# THE PIPE'S DEPARTMENTS — LOCKED (user, 2026-10-30): "That is the list.
# Please lock that list don't revert it or change it going forward without
# explicit instruction from me." A fixed design feature: Build's two
# Department dropdowns and Publish's show exactly this, in this order.
# Environment is not a department: environments are modelled, and an
# environment asset's publish is its Modeling publish (publishTool_env).
DEPARTMENTS = [
    ("Modeling", "model"),
    ("Rigging", "rig"),
    ("Creature", "creature"),
    ("LookDev", "lookDev"),
    ("Layout", "layout"),
    ("Animation", "anim"),
    ("FX", "fx"),
    ("Lighting", "lighting"),
]
# Every department's folder in an asset's or shot's scenes\ (spec §4g):
# scenes\<code>\<login>\ holds that person's working files on scratch and
# their publishes on H.
DEPT_FOLDERS = tuple(code for _, code in DEPARTMENTS)

# Film folders are named <FILM>_<TYPE>, TYPE a three-letter code (§3f).
FILM_FOLDER_RE = re.compile(r"^[A-Za-z0-9]+_[A-Z]{3}$")

SCENE_EXTS = (".ma", ".mb")
CONFIG_NAME = "pipeline_config.json"     # per machine, Maya prefs folder
FILM_CONFIG_NAME = "pipeline.json"       # per film, in the H-drive film folder


class PublishError(Exception):
    """A problem the student can fix (unsaved scene, wrong folder...)."""


class NotSignedIn(PublishError):
    """Nobody signed in to ShotGrid in pipingHot (or it expired), or their
    ShotGrid person has no RMIT ID: the fix is pipingHot (offer_sign_in)."""


class PublishCancelled(PublishError):
    """The student watched the movie and chose not to publish."""


class NamespaceClash(PublishError):
    """Taking the namespaces off would rename something (_NoNamespaces).
    uuids: the namespaced nodes that clash, for the Publish window's Fix
    button (plan_namespace_fix / fix_namespace_clashes)."""

    def __init__(self, uuids, message):
        super(NamespaceClash, self).__init__(message)
        self.uuids = list(uuids)


# ---------------------------------------------------------------------------
# Settings — where the H drive is. Drive letters differ between setups
# (home test rig, RMIT), so it's a setting, never hard-coded (§3h).
# ---------------------------------------------------------------------------

def _config_path():
    return os.path.join(cmds.internalVar(userPrefDir=True), CONFIG_NAME)


def _carry_forward(path):
    """A new Maya version starts with empty prefs (maya\\2027\\prefs), so the
    first time the pipe runs there it copies the settings from the newest
    other version's prefs (the move to 2027, 2026-10-28). Only for the real
    prefs location (<maya>\\<version>\\prefs). Returns True if copied."""
    prefs = os.path.dirname(path)
    version_dir = os.path.dirname(prefs)
    if os.path.basename(prefs).lower() != "prefs" or not os.path.basename(version_dir).isdigit():
        return False
    others = [p for p in glob.glob(os.path.join(os.path.dirname(version_dir), "*", "prefs", CONFIG_NAME))
              if os.path.basename(os.path.dirname(os.path.dirname(p))).isdigit()
              and not _same_path(p, path)]
    if not others:
        return False
    try:
        shutil.copy2(max(others, key=os.path.getmtime), path)
    except (IOError, OSError):
        return False
    return True


def load_config():
    path = _config_path()
    if not os.path.isfile(path):
        _carry_forward(path)
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return {}


def save_config(config):
    with open(_config_path(), "w") as f:
        json.dump(config, f, indent=2)


# Setting keys for the two drive locations. Shared with the Build tool.
H_DRIVE = "h_drive_root"
SCRATCH = "scratch_root"


def get_root(key):
    value = load_config().get(key, "")
    # A Drive link saved before it was turned into gdrive:<id> still works.
    return hfs.normal_root(value) if value and key == H_DRIVE else value


# Who is publishing. Publishes are personal (spec §4 "Personal work
# folders", DECIDED 2026-10-15; a folder per department since §4g,
# 2026-11-23): they go in scenes\<dept>\<login>\ with the login in the file
# name, so everyone has their own version series. The login is the RMIT ID
# of whoever is signed in to ShotGrid in pipingHot, and nothing else: no
# Windows login or per-computer setting to fall back on, or work lands in a
# folder named after the computer's user (user 2026-12-09, Chris testing
# on his own machine). "publish_as" in the machine's settings still
# overrides it, deliberately, for staff testing.
PUBLISH_AS = "publish_as"
# Every asset's scenes folder has these working folders, each holding one
# folder per person (scenes\model\s1234567\): model, rig and lookdev
# iteration and development (user, 2026-10-28). Named by department code.
# On H the same folders hold that person's publishes (spec §4g).
WORK_FOLDERS = ("model", "rig", "lookDev")
# Every shot's scenes folder has the same, for shot departments
# (scenes\anim\s1234567\), so a shot can be built for rendering (user,
# 2026-10-28).
SHOT_WORK_FOLDERS = ("layout", "anim", "fx", "lighting")


def clean_login(name):
    """Logins go in file names between underscores: letters and digits only."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def signed_in():
    """The ShotGrid sign-in made in pipingHot (sg_signin, user 2026-12-07:
    the login goes through pipingHot and "filters out to all the tools"),
    or PublishError saying how to sign in. Says nothing about whether
    ShotGrid still takes it (sg_signin.check does, with a request)."""
    try:
        import sg_signin
    except ImportError:
        raise PublishError("The pipe's ShotGrid sign-in (sg_signin) isn't installed: "
                           "reinstall the pipe.")
    try:
        session = sg_signin.require()
    except sg_signin.NotSignedIn as e:
        raise NotSignedIn(str(e))
    if not session.get("rmit_id"):
        raise NotSignedIn(
            "You're signed in to ShotGrid as %s, but your ShotGrid person has no RMIT ID, so "
            "the pipe can't name your work.\nAsk your teacher to put it in (pipingHot > People, "
            "RMIT ID), then sign out and in again in pipingHot." % session.get("name"))
    return session


def check_signed_in():
    """signed_in(), and ShotGrid still takes it (one request): for a tool
    to check as it opens."""
    session = signed_in()
    import sg_signin
    try:
        return sg_signin.check(session)
    except sg_signin.NotSignedIn as e:
        raise NotSignedIn(str(e))
    except sg_signin.SignInError as e:
        raise PublishError(str(e))


def _signed_in_id():
    try:
        import sg_signin
        return clean_login((sg_signin.load() or {}).get("rmit_id", ""))
    except ImportError:
        return ""


def who():
    """The login publishes are made under, e.g. 's1234567': the RMIT ID of
    whoever is signed in to ShotGrid (pipingHot), unless publish_as says
    otherwise (staff testing). NotSignedIn when nobody is, or their ShotGrid
    person has no RMIT ID: never a guess from the computer."""
    login = clean_login(load_config().get(PUBLISH_AS, ""))
    return login or clean_login(signed_in()["rmit_id"])


def pipinghot_app():
    """pipingHot's desktop_app.py as the pipe installs it
    (Documents\\maya\\pipingHot), or None."""
    path = os.path.join(os.path.normpath(cmds.internalVar(userAppDir=True)), "pipingHot",
                        "desktop_app.py")
    return path if os.path.isfile(path) else None


def open_pipinghot():
    """Start pipingHot (it asks you to sign in as it opens), on this Maya's
    Python, as its desktop icon does. PublishError if it isn't installed."""
    import subprocess
    import sys
    app = pipinghot_app()
    if not app:
        raise PublishError("pipingHot isn't installed on this computer: reinstall the pipe "
                           "(mpPipe's install.py puts it on the desktop).")
    location = os.environ.get("MAYA_LOCATION") or os.path.dirname(os.path.dirname(sys.executable))
    mayapy = os.path.join(location, "bin", "mayapy.exe" if os.name == "nt" else "mayapy")
    subprocess.Popen([mayapy, app], cwd=os.path.dirname(app),
                     creationflags=0x08000000 if os.name == "nt" else 0)


def offer_sign_in(parent, error):
    """The refusal for not being signed in, with its fix: a button that
    opens pipingHot (off-pipe is refused with a fix, never just a warning)."""
    from PySide6 import QtWidgets
    box = QtWidgets.QMessageBox(parent)
    box.setWindowTitle("Sign in to ShotGrid")
    box.setIcon(QtWidgets.QMessageBox.Warning)
    box.setText(str(error))
    fix = box.addButton("Open pipingHot", QtWidgets.QMessageBox.AcceptRole)
    box.addButton(QtWidgets.QMessageBox.Close)
    box.setDefaultButton(fix)
    box.exec()
    if box.clickedButton() is fix:
        try:
            open_pipinghot()
        except (PublishError, OSError) as e:
            QtWidgets.QMessageBox.warning(parent, "pipingHot", str(e))


def set_root(key, path):
    config = load_config()
    config[key] = hfs.normal_root(path)
    save_config(config)


def resolve_root(path):
    """Accept the film folder itself (F:\\NWF_SHF) as well as the folder
    that holds it (F:\\): a drive root is always the latter."""
    if not path:
        return path
    # A Google Drive folder link pasted in becomes gdrive:<id> (hfs).
    path = hfs.normal_root(path)
    if FILM_FOLDER_RE.match(os.path.basename(path)):
        return os.path.dirname(path)
    return path


def _same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def set_maya_project(path):
    """Set the Maya project the way File > Set Project does, for the Build
    and Project tools. A bare `workspace -openWorkspace` (what both used
    to do) leaves File > Open in the old project, and the project isn't in
    Recent Projects or remembered next time, so it looked like it hadn't
    been set (user, 2026-10-21). A folder without a workspace.mel gets
    Maya's default one, as Set Project does. Raises PublishError if the
    project didn't change."""
    import maya.mel as mel
    if not os.path.isdir(path):
        raise PublishError("Can't set the Maya project: %s isn't there." % path)
    mel_path = os.path.normpath(path).replace("\\", "/")
    if cmds.about(batch=True):
        # No UI (mayapy): Set Project's file-browser and menu steps don't apply.
        if not os.path.isfile(os.path.join(path, "workspace.mel")):
            mel.eval('source "setProject.mel"')
            mel.eval('sp_createAndSetDefaultProject("%s", false)' % mel_path)
        cmds.workspace(mel_path, openWorkspace=True)
    else:
        mel.eval('setProject "%s"' % mel_path)
    now = cmds.workspace(query=True, rootDirectory=True) or ""
    if not _same_path(now, path):
        raise PublishError("Maya didn't switch project (it's still %s). Try File > Set "
                           "Project and pick %s." % (now, path))
    return path


def check_roots(h_root, scratch_root):
    """Both locations set, both exist, and not the same place."""
    for name, path in (("H drive", h_root), ("Scratch drive", scratch_root)):
        if not path:
            raise PublishError("The %s location isn't set yet.\nSet it at the top of "
                               "the tool (Browse...)." % name)
        if hfs.is_cloud(path):
            try:
                if hfs.isdir(path):
                    continue
            except Exception as e:      # noqa: BLE001 (no network, not signed in...)
                raise PublishError("Couldn't reach the H drive on Google Drive:\n%s" % e)
            raise PublishError("The H drive on Google Drive (%s) can't be found. Is it "
                               "shared with your Google account?" % path)
        if not os.path.isdir(path):
            # Students move between classrooms, so a saved drive may not
            # exist on this machine (spec "Scratch drive follows the work").
            raise PublishError(
                "The %s is set to %s, but that isn't on this machine.\n"
                "Pick where the %s is on this machine (Browse...), or open a "
                "scene from your scratch drive and the tool will follow it."
                % (name, path, name))
    if _same_path(h_root, scratch_root):
        raise PublishError(
            "The H drive and scratch drive are set to the same place (%s)."
            % h_root)


def follow_open_scene(h_root, scratch_root):
    """The scratch drive follows the work (spec §3i "Scratch drive follows
    the work"): students move between classrooms and machines, so the drive
    a scene was opened from beats the saved setting.

    If the open scene is inside a film folder that isn't on the H drive,
    and its drive differs from scratch_root, save that drive as the scratch
    setting and return it. Otherwise return None (keep using scratch_root:
    no scene open -> the saved setting; saved drive missing -> check_roots
    explains)."""
    scene = cmds.file(query=True, sceneName=True) or ""
    if not scene:
        return None
    try:
        root, _ = find_film_folder(scene)
    except PublishError:
        return None
    if (h_root and _same_path(root, h_root)) or (scratch_root and _same_path(root, scratch_root)):
        return None
    if not os.path.isdir(root):
        return None
    set_root(SCRATCH, root)
    return os.path.normpath(root)


# ---------------------------------------------------------------------------
# Working out what the open scene is, from where it sits
# ---------------------------------------------------------------------------

def _split(path):
    return os.path.normpath(path).replace("\\", "/").split("/")


def find_film_folder(scene_path):
    """Split a scene path at its <FILM>_<TYPE> folder.

    Returns (root, film_relative_parts), e.g.
    ("D:\\", ["NWF_SHF", "maya", "assets", "prop", "backpack", "scenes", "x.mb"]).
    The root is whatever drive/folder holds the film folder, so the same
    film-relative path can be rebuilt under the H drive root.
    """
    parts = _split(scene_path)
    for i, part in enumerate(parts):
        if FILM_FOLDER_RE.match(part):
            root = os.path.normpath("/".join(parts[:i]) + "/")
            return root, parts[i:]
    raise PublishError(
        "This scene isn't inside a film folder (e.g. NWF_SHF).\n"
        "Open it from your scratch drive's film folder.")


# ---------------------------------------------------------------------------
# The open scene vs the Maya project (user, 2026-10-28: "I keep changing the
# project expecting that to effect where the build tool is building from and
# where the publish tool is publishing to ... that's why I keep sending stuff
# to the wrong place"). Build and Publish go by the open scene; when it's in
# a different shot or asset from the Maya project they say so loudly, and
# let the artist carry on.
# ---------------------------------------------------------------------------

def pipe_place(path):
    """The shot or asset folder a path is in (a scene, or a project folder
    itself): {"film", "kind" ("shot"/"asset"), "group", "name", "folder"},
    or None outside the pipe's <film>\\maya\\sequences|assets layout."""
    if not path:
        return None
    try:
        root, rel = find_film_folder(os.path.normpath(path))
    except PublishError:
        return None
    if len(rel) < 5 or rel[1].lower() != "maya" or rel[2].lower() not in ("sequences", "assets"):
        return None
    return {"film": rel[0], "kind": "shot" if rel[2].lower() == "sequences" else "asset",
            "group": rel[3], "name": rel[4], "folder": os.path.join(root, *rel[:5])}


def place_label(place):
    return "%s %s" % (place["kind"], place["name"])


# ---------------------------------------------------------------------------
# Versioning up the working scene (renderSub 2026-11-20, Publish 2026-11-24):
# a scene with changes is offered a save as its next version, and the artist
# carries on in that one; an unchanged scene goes as it is, so re-publishes
# and re-renders don't pile up working files. Shared by Publish and renderSub.
# ---------------------------------------------------------------------------

_NUMBERED = re.compile(r"^(.*?)(\d+)$")


def version_up_path(path):
    """The next free version of a working file: NFW_SEQ010_170_001.ma ->
    NFW_SEQ010_170_002.ma (past any number already in the folder); a name
    with no number gets _001."""
    folder, name = os.path.split(path)
    stem, ext = os.path.splitext(name)
    m = _NUMBERED.match(stem)
    base, width = (m.group(1), len(m.group(2))) if m else (stem + "_", 3)
    pattern = re.compile(r"^%s(\d+)%s$" % (re.escape(base), re.escape(ext)), re.IGNORECASE)
    try:
        used = [int(p.group(1)) for p in map(pattern.match, os.listdir(folder or ".")) if p]
    except OSError:
        used = []
    number = max(used + [int(m.group(2)) if m else 0]) + 1
    return os.path.join(folder, "%s%0*d%s" % (base, width, number, ext))


def save_version_up():
    """Save the open scene as its next version and carry on in that one.
    Returns the new path."""
    scene = cmds.file(query=True, sceneName=True)
    if not scene:
        raise PublishError("Save the scene first (File > Save Scene As), then try again.")
    path = version_up_path(os.path.normpath(scene))
    kind = "mayaBinary" if path.lower().endswith(".mb") else "mayaAscii"
    cmds.file(rename=path.replace("\\", "/"))
    cmds.file(save=True, type=kind)
    return os.path.normpath(cmds.file(query=True, sceneName=True))


def project_mismatch():
    """{"scene": place, "project": place} when the open scene is in one shot
    or asset and the Maya project is set to another, else None. Untitled
    scenes, and scenes or projects outside the pipe, never count."""
    scene = cmds.file(query=True, sceneName=True) or ""
    project = cmds.workspace(query=True, rootDirectory=True) or ""
    s, p = pipe_place(scene), pipe_place(project)
    # The same shot or asset on another drive (a shot carried to a new
    # scratch drive) isn't a mismatch: Build and Publish follow the scene.
    same = lambda a, b: all(a[k].lower() == b[k].lower() for k in ("film", "kind", "group", "name"))
    if not (s and p) or same(s, p):
        return None
    return {"scene": s, "project": p}


def mismatch_text(mismatch, verb):
    """The banner: 'Your open scene is in shot SEQ010_140, but your Maya
    project is asset shed. <verb> uses the open scene: shot SEQ010_140.'"""
    return ("Your open scene is in <b>%s</b>, but your Maya project is <b>%s</b>.<br>"
            "%s uses the open scene: <b>%s</b>." % (
                place_label(mismatch["scene"]), place_label(mismatch["project"]),
                verb, place_label(mismatch["scene"])))


def latest_scene(project):
    """The newest .ma/.mb under a project's scenes folder, or None."""
    found = []
    for dirpath, _, filenames in os.walk(os.path.join(project, "scenes")):
        found += [os.path.join(dirpath, n) for n in filenames
                  if os.path.splitext(n)[1].lower() in (".ma", ".mb")]
    return max(found, key=os.path.getmtime) if found else None


def asset_context(scene_path):
    """Describe the asset a scene belongs to.

    Expects <FILM>/maya/assets/<type>/<asset>/scenes/.../<file>.
    """
    root, rel = find_film_folder(scene_path)
    if (len(rel) < 7 or rel[1] != "maya" or rel[2] != "assets"
            or rel[5] != "scenes"):
        raise PublishError(
            "This scene isn't in an asset's scenes folder.\n"
            "Expected: <film>\\maya\\assets\\<type>\\<asset>\\scenes\\")
    return {
        "root": root,
        "film": rel[0],
        "asset_type": rel[3],
        "asset": rel[4],
        "rel_folder": rel[:-1],     # film-relative folder the scene is in
        "asset_project": os.path.join(root, *rel[:5]),   # on scratch
        "ext": os.path.splitext(rel[-1])[1].lower(),
    }


# ---------------------------------------------------------------------------
# Versions on the H drive
# ---------------------------------------------------------------------------

def published_versions(folder, asset, login, code, exts=("ma", "mb")):
    """Sorted version numbers of <asset>_<login>_<code>_v###.<ext> in
    folder: one person's version series for one asset + department."""
    pattern = re.compile(
        r"^%s_%s_%s_v(\d{3})\.(%s)$" % (re.escape(asset), re.escape(login),
                                        re.escape(code), "|".join(exts)),
        re.IGNORECASE)
    # A publish still on its way to H holds its number (handoff).
    names = handoff.pending_names(folder)
    if hfs.isdir(folder):
        names += hfs.listdir(folder)
    versions = []
    for name in names:
        m = pattern.match(name)
        if m:
            versions.append(int(m.group(1)))
    return sorted(set(versions))


def published_name(asset, login, code, version, ext):
    """e.g. backpack_s1234567_model_v003.ma. Only the pipeline names
    published files; working files on scratch can be called anything."""
    return "%s_%s_%s_v%03d%s" % (asset, login, code, version, ext)


def personal_folder(h_root, rel_project, login, department):
    """<H>\\<film>\\maya\\...\\<asset or shot>\\scenes\\<department>\\<login>:
    where one person's publishes for an asset or shot go, the same path as
    their working folder on scratch (spec §4g, user 2026-11-23: scratch and
    H match 1:1, so several artists each have their own folder per
    department). department is a department code (DEPT_FOLDERS)."""
    if department not in DEPT_FOLDERS:
        raise ValueError("not a department folder: %r" % (department,))
    return os.path.join(h_root, *(list(rel_project) + ["scenes", department, login]))


def old_personal_folder(h_root, rel_project, login):
    """<asset or shot>\\scenes\\<login>: where publishes went before §4g
    (2026-10-15 to 2026-11-23). Nothing is written there any more; those
    publishes stay put, and are still read (Build) and counted (versions)."""
    return os.path.join(h_root, *(list(rel_project) + ["scenes", login]))


def person_folders(h_root, rel_project, login):
    """Every folder one person's publishes for an asset or shot can be in:
    the old scenes\\<login>\\ and each scenes\\<department>\\<login>\\."""
    return [old_personal_folder(h_root, rel_project, login)] + [
        personal_folder(h_root, rel_project, login, d) for d in DEPT_FOLDERS]


def person_versions(h_root, rel_project, asset, login, code, exts=("ma", "mb")):
    """published_versions across all of person_folders(): one person's
    version series for an asset + department, wherever each version is, so
    a v003 in the old folder makes the next one v004 in the new one."""
    found = set()
    for folder in person_folders(h_root, rel_project, login):
        found.update(published_versions(folder, asset, login, code, exts))
    return sorted(found)


def project_of_publish(path):
    """The asset or shot folder a published file (or its folder) is in: the
    folder holding its scenes\\, whether the file sits in
    scenes\\<dept>\\<login>\\ (spec §4g) or the old scenes\\<login>\\."""
    folder = os.path.normpath(path)
    while os.path.basename(folder).lower() != "scenes":
        parent = os.path.dirname(folder)
        if parent == folder:
            raise PublishError("Not inside a scenes folder: %s" % path)
        folder = parent
    return os.path.dirname(folder)


def scene_department(rel):
    """The department folder a scene is in, from its film-relative parts
    (<film>\\maya\\<sequences|assets>\\<x>\\<y>\\scenes\\<dept>\\...), as the
    department code (case as in DEPT_FOLDERS), or None."""
    if len(rel) > 7 and rel[5] == "scenes":
        return next((d for d in DEPT_FOLDERS if d.lower() == rel[6].lower()), None)
    return None


def work_folder(project, code, login):
    """Where one person's working scenes go in an asset or shot project:
    scenes\\<code>\\<login>, e.g. scenes\\rig\\e131988. The WORK_FOLDERS
    (model, rig, lookDev) and SHOT_WORK_FOLDERS (layout, anim, fx,
    lighting) are made ahead; any other department's (creature) is made
    when first saved to. Never scenes\\<login> on scratch: that's the
    person's publish folder on the H drive only (user, 2026-11-19: it
    "should not be appearing in this place")."""
    return os.path.join(project, "scenes", code, login)


def list_h_assets(h_root, film):
    """Every asset folder on the H drive for this film, as
    [(asset_type, asset), ...]. These folders are named from the ShotGrid
    assets (§3f), so this is the list of assets that can be published to."""
    assets_dir = os.path.join(h_root, film, "maya", "assets")
    found = []
    if not hfs.isdir(assets_dir):
        return found
    for asset_type in sorted(hfs.listdir(assets_dir)):
        type_dir = os.path.join(assets_dir, asset_type)
        if not hfs.isdir(type_dir):
            continue
        for asset in sorted(hfs.listdir(type_dir), key=str.lower):
            if hfs.isdir(os.path.join(type_dir, asset)):
                found.append((asset_type, asset))
    return found


def list_films(root):
    """Film folders (<FILM>_<TYPE>) under a drive root."""
    if not root or not hfs.isdir(root):
        return []
    return sorted(n for n in hfs.listdir(root)
                  if FILM_FOLDER_RE.match(n) and hfs.isdir(os.path.join(root, n)))


def list_shots(root, film):
    """[(sequence, shot), ...] from <root>/<film>/maya/sequences."""
    seq_dir = os.path.join(root, film, "maya", "sequences")
    shots = []
    if not hfs.isdir(seq_dir):
        return shots
    for seq in sorted(hfs.listdir(seq_dir)):
        seq_path = os.path.join(seq_dir, seq)
        if not hfs.isdir(seq_path):
            continue
        for shot in sorted(hfs.listdir(seq_path)):
            if hfs.isdir(os.path.join(seq_path, shot)):
                shots.append((seq, shot))
    return shots


def plan_publish(scene_path, h_root, scratch_root, code, target=None):
    """Work out where a publish would go, without touching anything.

    target: optional (asset_type, asset) to publish to a different asset
    than the one whose folder the scene is in. 'asset' in the result is
    the target; 'source_asset'/'asset_project' stay the scene's own."""
    h_root, scratch_root = resolve_root(h_root), resolve_root(scratch_root)
    check_roots(h_root, scratch_root)
    ctx = asset_context(scene_path)
    if ctx["ext"] not in SCENE_EXTS:
        raise PublishError("Only .ma / .mb scenes can be published.")
    if not _same_path(ctx["root"], scratch_root):
        where = "the H drive" if _same_path(ctx["root"], h_root) else ctx["root"]
        raise PublishError(
            "This scene isn't on your scratch drive (%s), it's on %s.\n"
            "Work from scratch and publish from there." % (scratch_root, where))

    ctx["source_asset"] = (ctx["asset_type"], ctx["asset"])
    if target and tuple(target) != ctx["source_asset"]:
        # Different asset: publish into its scenes folder.
        ctx["asset_type"], ctx["asset"] = target
        ctx["rel_folder"] = [ctx["film"], "maya", "assets",
                             target[0], target[1], "scenes"]
        if not hfs.isdir(os.path.join(h_root, *ctx["rel_folder"][:5])):
            raise PublishError("No folder for asset '%s' on the H drive." % target[1])
    ctx["is_source_asset"] = (ctx["asset_type"], ctx["asset"]) == ctx["source_asset"]

    # The publish goes in the person's own folder for its department:
    # <asset>\scenes\<code>\<login>\ (spec §4g), whatever the working
    # file's folder on scratch. Versions count across the old folder too.
    login = who()
    project = [ctx["film"], "maya", "assets", ctx["asset_type"], ctx["asset"]]
    h_folder = personal_folder(h_root, project, login, code)
    versions = person_versions(h_root, project, ctx["asset"], login, code)
    version = (versions[-1] + 1) if versions else 1
    name = published_name(ctx["asset"], login, code, version, ctx["ext"])
    ctx.update({
        "login": login,
        "code": code,
        "h_folder": h_folder,
        "version": version,
        "dest": os.path.join(h_folder, name),
    })
    return ctx


# ---------------------------------------------------------------------------
# Unassigned shaders (DECIDED 2026-10-19: no publish carries them, and Build
# clears them out of the way). Deliberately narrow so it's safe for rigs:
# only shading engines with no members, materials used by nothing else, and
# texture/utility nodes that feed only those. Never DAG nodes, anim curves
# or anything referenced. A fuller rig clean-up is its own job (OPEN).
# ---------------------------------------------------------------------------

_KEEP_SHADING = ("initialShadingGroup", "initialParticleSE", "lambert1",
                 "standardSurface1", "particleCloud1")
_DEFAULT_LISTS = ("defaultShaderList1", "defaultTextureList1",
                  "defaultRenderUtilityList1", "renderPartition", "lightLinker1")


def _shading_kind(node):
    classes = " ".join(cmds.getClassification(cmds.nodeType(node)) or [])
    return any(word in classes for word in ("shader", "texture", "utility"))


def _keepable(node):
    return (node in _KEEP_SHADING or ":" + node in _KEEP_SHADING
            or cmds.referenceQuery(node, isNodeReferenced=True)
            or cmds.lockNode(node, query=True, lock=True)[0])


def unused_shading_nodes(namespace=None):
    """Shading nodes nothing in the scene uses: shading groups with no
    members (plus their materialInfo), materials whose only shading groups
    are those (or that have none), and texture/utility nodes feeding only
    those. namespace limits it to nodes in that namespace (e.g. 'backpack')."""
    unused = set()
    for sg in cmds.ls(type="shadingEngine") or []:
        if _keepable(sg) or cmds.sets(sg, query=True):
            continue
        unused.add(sg)
        unused.update(cmds.listConnections(sg + ".message", type="materialInfo") or [])
    for material in cmds.ls(materials=True) or []:
        if _keepable(material):
            continue
        sgs = set(cmds.listConnections(material, source=False, destination=True,
                                       type="shadingEngine") or [])
        if sgs <= unused:
            unused.add(material)
    changed = True
    while changed:      # upstream nodes that feed only unused ones
        changed = False
        for node in list(unused):
            for up in set(cmds.listConnections(node, source=True, destination=False) or []):
                if up in unused or _keepable(up) or not _shading_kind(up):
                    continue
                downstream = [d for d in set(cmds.listConnections(up, source=False,
                                                                  destination=True) or [])
                              if d not in _DEFAULT_LISTS]
                if downstream and set(downstream) <= unused:
                    unused.add(up)
                    changed = True
    nodes = sorted(n for n in unused if cmds.objExists(n))
    if namespace:
        nodes = [n for n in nodes if n.lstrip(":").startswith(namespace + ":")]
    return nodes


def unknown_nodes():
    """Nodes from plug-ins that aren't loaded (Maya shows them as "unknown"),
    e.g. old Node Editor bookmarks, Redshift settings, editor tab info. Never
    part of an asset, and their data stops Maya writing a .ma at all ("This
    file contains unknown data..."). Referenced ones are left alone."""
    return [n for n in cmds.ls(type=["unknown", "unknownDag", "unknownTransform"]) or []
            if not cmds.referenceQuery(n, isNodeReferenced=True)
            and not cmds.lockNode(n, query=True, lock=True)[0]]


def _not_loaded(plugin):
    if plugin == "maya":
        return False
    try:
        return not cmds.pluginInfo(plugin, query=True, loaded=True)
    except RuntimeError:
        return True


def drop_unknown_requires(path):
    """Take `requires "<plugin>" ...;` lines for plug-ins that aren't loaded
    in this Maya (e.g. an old stereoCamera or Redshift) out of a published
    .ma, so opening the publish doesn't error "Plug-in ... was not found".
    Their nodes are already left out (they'd be unknown nodes), so nothing
    in the file needs them. Only the file's header is touched; the working
    scene is never changed (Maya can't undo removing a plug-in
    requirement). .mb files are left as they are. Returns what was taken out."""
    if not path.lower().endswith(".ma"):
        return []
    tmp = path + ".tmp"
    dropped, statement, header = [], [], True
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as src, \
            open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as out:
        for line in src:
            if header and (statement or line.startswith("requires")):
                statement.append(line)
                if line.rstrip().endswith(";"):
                    quoted = re.findall(r'"([^"]*)"', "".join(statement))
                    plugin = quoted[-2] if len(quoted) >= 2 else None
                    if plugin and _not_loaded(plugin):
                        dropped.append(plugin)
                    else:
                        out.writelines(statement)
                    statement = []
                continue
            if header and line.startswith(("createNode", "fileInfo", "currentUnit", "file ")):
                header = False
            out.write(line)
    os.replace(tmp, path)
    return sorted(set(dropped))


class _LeftOutForExport(object):
    """While inside, the nodes find() returns are deleted from the working
    scene so an export leaves them out; on the way out they're put back with
    Maya's undo. Nothing else undoable may happen inside. self.removed:
    what was left out."""

    what = "nodes"

    def __init__(self, find=None):
        self._find = find or (lambda: unused_shading_nodes() + unknown_nodes())

    def __enter__(self):
        self.removed = sorted(set(self._find()))
        self._undo_was_on = cmds.undoInfo(query=True, state=True)
        if self.removed:
            cmds.undoInfo(state=True)
            cmds.undoInfo(openChunk=True, chunkName="pipeLeaveOutUnusedShading")
            try:
                cmds.delete(self.removed)
            finally:
                cmds.undoInfo(closeChunk=True)
        return self

    def __exit__(self, *exc):
        if self.removed:
            cmds.undo()
            cmds.undoInfo(state=self._undo_was_on)
            missing = [n for n in self.removed if not cmds.objExists(n)]
            if missing:
                raise PublishError(
                    "The publish worked, but these %s weren't put back in your "
                    "scene: %s\nReopen your scene without saving to get them back."
                    % (self.what, ", ".join(missing)))
        return False


class _WithoutUnusedShading(_LeftOutForExport):
    """Whole-scene exports: unassigned shaders and unknown plug-in nodes
    left out (unused shaders DECIDED 2026-10-19)."""
    what = "unused shaders / unknown nodes"


class _WithoutUnknownData(_LeftOutForExport):
    """Model exports: unknown plug-in nodes left out (the model's own
    shaders travel with the copy, so only unknown nodes matter here)."""
    what = "unknown plug-in nodes"

    def __init__(self):
        super(_WithoutUnknownData, self).__init__(unknown_nodes)


# Texture placements that sit in the hierarchy (DAG nodes) and drive shaders.
PLACEMENT_TYPES = ("place3dTexture",)


class _CopiesDriveShaders(object):
    """Model and environment publishes export copies, but the copies share
    the originals' shaders, and those stay connected to the ORIGINAL
    placement nodes (a place3dTexture under the ground). Exporting the
    shader then takes the original along, with its parents: fieldA's
    environment|pipeTmp_landscape|snowLand_snowPlace landed outside the
    pipe group (user, 2026-10-30). While inside, each copied placement
    drives what its original drove; on the way out the originals are
    connected back, so the working scene ends exactly as it was.
    pairs: [(original root uuid, copy root uuid)]."""

    def __init__(self, pairs):
        self.pairs = pairs
        self.swapped = []       # (original plug, copy plug, destination plug)

    def __enter__(self):
        for orig_uuid, copy_uuid in self.pairs:
            orig, copy = cmds.ls(orig_uuid, long=True), cmds.ls(copy_uuid, long=True)
            if not (orig and copy):
                continue
            orig, copy = orig[0], copy[0]
            for node in cmds.listRelatives(orig, allDescendents=True, fullPath=True,
                                           type=PLACEMENT_TYPES) or []:
                twin = copy + node[len(orig):]
                if not cmds.objExists(twin):
                    continue        # left out of the copy (hidden, empty)
                links = cmds.listConnections(node, source=False, destination=True,
                                             plugs=True, connections=True) or []
                for src, dst in zip(links[::2], links[1::2]):
                    if dst.split(".")[0].startswith(copy + "|"):
                        continue
                    attr = src.split(".", 1)[1]
                    cmds.connectAttr("%s.%s" % (twin, attr), dst, force=True)
                    self.swapped.append((src, "%s.%s" % (twin, attr), dst))
        return self

    def __exit__(self, *exc):
        for src, _, dst in reversed(self.swapped):
            if cmds.objExists(src.split(".")[0]) and cmds.objExists(dst.split(".")[0]):
                cmds.connectAttr(src, dst, force=True)
        return False


def copy_to_h_drive(scene_path, plan):
    """Copy the saved scene file to plan['dest'] and make it read-only."""
    if not os.path.isfile(scene_path):
        raise PublishError("Scene file not found on disk: %s" % scene_path)
    if os.path.exists(plan["dest"]):
        # Can only happen if someone published in between plan and copy.
        raise PublishError("%s already exists — try again." % plan["dest"])
    if not os.path.isdir(plan["h_folder"]):
        os.makedirs(plan["h_folder"])
    shutil.copy2(scene_path, plan["dest"])
    _lock(plan["dest"])


def namespaced_nodes():
    """Nodes in the scene with a namespace that the publish can rename:
    not from a reference, not locked, not Maya's own defaults, and not an
    unassigned shader. Unassigned shaders are never published (DECIDED
    2026-10-19; user 2026-11-12: "if the shader is not connected to a mesh
    of some description it can be excluded from the publish"), so their
    names can't clash in a publish (fieldA's incameraGrass:fieldA:lambert3SG)."""
    unused = set(unused_shading_nodes())
    found = []
    for node in cmds.ls(recursive=True) or []:
        short = node.split("|")[-1]
        if ":" not in short.lstrip(":"):
            continue
        if node in unused:
            continue
        if cmds.referenceQuery(node, isNodeReferenced=True):
            continue
        if cmds.lockNode(node, query=True, lock=True)[0]:
            continue
        found.append(node)
    return found


class _NoNamespaces(object):
    """While inside, every renameable namespaced node has its namespace
    taken off (backpack:backPack_geo -> backPack_geo), so what gets
    exported has clean names. On the way out every name is put back, found
    by node UUID, so the working scene ends exactly as it was. Nothing is
    deleted or merged. self.namespaces: the namespaces that were removed.

    If a name is already taken, Maya quietly renames instead (head_rl4 ->
    head_rl5), which can cut a MetaHuman DNA node off with no error
    (review #7), so a clash puts every name back and refuses."""

    def __enter__(self):
        self.renamed = []
        self.namespaces = set()
        clashes = []
        # Work by UUID: renaming one node can change another's path.
        for uuid in cmds.ls(namespaced_nodes(), uuid=True):
            node = cmds.ls(uuid, long=True)[0]
            short = node.split("|")[-1]
            self.namespaces.add(short.rsplit(":", 1)[0].lstrip(":"))
            wanted = short.rsplit(":", 1)[1]
            got = cmds.rename(node, ":" + wanted, ignoreShape=True)
            self.renamed.append((uuid, short))
            if got.split("|")[-1].lstrip(":") != wanted:
                clashes.append((short.lstrip(":"), wanted, uuid))
        if clashes:
            self.__exit__()
            raise NamespaceClash([u for _, _, u in clashes],
                "Taking the namespaces off would give these the same name as something "
                "else in the scene, so Maya would rename them and connections could break:\n  %s"
                "\n\nRename one of each pair (or delete the one you don't need), then publish "
                "again." % "\n  ".join("%s -> %s (taken)" % c[:2] for c in clashes[:10]))
        return self

    def __exit__(self, *exc):
        for uuid, short in reversed(self.renamed):
            node = cmds.ls(uuid)
            if node:
                cmds.rename(node[0], ":" + short.lstrip(":"), ignoreShape=True)
        return False


def check_namespace_clashes():
    """Refuse up front (before ShotGrid, playblast or H) a scene whose
    namespaces can't come off cleanly: a dry run of _NoNamespaces."""
    with _NoNamespaces():
        pass


# The Fix button for namespace clashes (user, 2026-11-12: "can the pipe
# offer to correct the namespace clashes for the student?"). It changes
# the working scene, so the window shows this plan and asks first.
MANUAL_FIX_TYPES = ("embeddedNodeRL4",)     # MetaHuman DNA: linked by name (review #7)


def _flat_name(node):
    """tuft_002:fieldA:lambert_ground -> tuft_002_fieldA_lambert_ground,
    made unique if even that is taken."""
    base = node.split("|")[-1].lstrip(":").replace(":", "_")
    name, n = base, 2
    while cmds.ls(name) or cmds.ls("*:" + name, recursive=True):
        name, n = "%s_%d" % (base, n), n + 1
    return name


def plan_namespace_fix(uuids):
    """What the Fix button would do to the clashing nodes:
    {"delete": [...], "rename": [(node, new name)], "manual": [...]}.
    delete: animation curves driving nothing (left over from an import);
    they'd never be published. rename: anything in use, shaders on meshes
    included (those are published): the namespace folds into the name, so
    it's unique and still readable; the node it clashed with is never
    touched. manual: MetaHuman DNA nodes, left for the student."""
    fix = {"delete": [], "rename": [], "manual": []}
    taken = set()
    for node in cmds.ls(list(uuids), long=True) or []:
        if cmds.nodeType(node) in MANUAL_FIX_TYPES:
            fix["manual"].append(node)
        elif (cmds.ls(node, type="animCurve")
              and not cmds.listConnections(node, source=False, destination=True)):
            fix["delete"].append(node)
        else:
            name = _flat_name(node)
            while name in taken:
                name += "_2"
            taken.add(name)
            fix["rename"].append((node, name))
    return fix


def fix_namespace_clashes(fix):
    """Do plan_namespace_fix's plan in the working scene (one undo step),
    then remove namespaces it left empty. Returns the namespaces removed."""
    before = set(n.split("|")[-1].lstrip(":").rsplit(":", 1)[0]
                 for n in fix["delete"] + [n for n, _ in fix["rename"]])
    cmds.undoInfo(openChunk=True, chunkName="pipeFixNamespaceClashes")
    try:
        # By UUID: a rename can change another node's path.
        renames = [(cmds.ls(n, uuid=True)[0], name) for n, name in fix["rename"]
                   if cmds.objExists(n)]
        doomed = [n for n in fix["delete"] if cmds.objExists(n)]
        if doomed:
            cmds.lockNode(doomed, lock=False)
            cmds.delete(doomed)
        for uuid, name in renames:
            node = cmds.ls(uuid)
            if node:
                cmds.rename(node[0], ":" + name, ignoreShape=True)
        removed = []
        # Deepest first, so incameraGrass:fieldA goes before incameraGrass.
        for ns in sorted(before, key=lambda s: -s.count(":")):
            parts = ns.split(":")
            for depth in range(len(parts), 0, -1):
                name = ":".join(parts[:depth])
                if (cmds.namespace(exists=":" + name)
                        and not cmds.namespaceInfo(":" + name, listNamespace=True)
                        and name not in removed):
                    cmds.namespace(removeNamespace=":" + name)
                    removed.append(name)
    finally:
        cmds.undoInfo(closeChunk=True)
    return removed


# Every rig publish must contain this set, made by hand by the rigger: it
# names the geometry a shot publish caches (spec §4 "What an animation
# publish puts out" -> cache_SET).
CACHE_SET = "cache_SET"
RIG_CODE = "rig"
MODEL_CODE = "model"
# Not a department (see DEPARTMENTS): how Publish routes an environment
# asset's Modeling publish (sets, locators, .abc) to publishTool_env. The
# file, its stamp and ShotGrid say Modeling (model). Publishes stamped env
# were made before 2026-10-30; Build doesn't list them.
ENV_CODE = "env"
GEOMETRY_TYPES = ("mesh", "nurbsSurface", "subdiv")
# A Model publish freezes transforms and deletes history, which would wreck
# a rig (user, 2026-10-20), so it refuses anything carrying these.
RIG_NODE_TYPES = ("joint", "skinCluster", "blendShape", "ikHandle", "constraint")


def rig_parts(objects):
    """{node type: count} of rig nodes in what's being published (objects,
    their children and their history; empty = the whole scene)."""
    if objects:
        nodes = cmds.ls(objects, long=True) or []
        nodes += cmds.listRelatives(nodes, allDescendents=True, fullPath=True) or []
        if nodes:
            nodes += cmds.listHistory(nodes) or []
    else:
        nodes = cmds.ls() or []
    found = {}
    for node_type in RIG_NODE_TYPES:
        count = len(set(cmds.ls(nodes, type=node_type) or []))
        if count:
            found[node_type] = count
    return found


def check_not_a_rig(objects):
    """Refuse a Model publish of a rig: freezing and deleting history on
    the copy would break it."""
    found = rig_parts(objects)
    if found:
        raise PublishError(
            "This looks like a rig (%s). A Modeling publish freezes transforms and "
            "deletes history, which would break it.\nChoose Rigging in Department."
            % ", ".join("%d %s" % (n, t) for t, n in sorted(found.items())))


def check_rig_selection(objects):
    """A Rigging publish takes the rig's top group, selected by the rigger,
    and only what's inside it (user, 2026-10-30): anything outside the group
    stays behind, and the shaders and textures come with the meshes inside
    it. No whole-scene rig publish (review #6: stray lights, cameras and
    stand-ins went into every shot). Raises PublishError if the objects
    aren't exactly one group."""
    how = ("\n\nSelect your rig's top group in the Outliner (e.g. scout_rig) and add "
           "it again. Only what's inside that group is published; anything outside "
           "it stays in your scene.")
    if not objects:
        raise PublishError("Nothing is selected for the rig." + how)
    nodes = cmds.ls(objects, long=True) or []
    not_transforms = [n.split("|")[-1] for n in nodes
                      if not cmds.objectType(n, isAType="transform")]
    if not_transforms:
        raise PublishError("%s isn't a group." % ", ".join(not_transforms[:5]) + how)
    tops = [n for n in nodes if n not in nested_in(nodes)]
    if len(tops) != 1:
        raise PublishError("%d separate groups are selected for the rig (%s). A rig "
                           "publishes one top group."
                           % (len(tops), ", ".join(t.split("|")[-1] for t in tops[:5])) + how)


def _under(node, roots):
    """True if node is one of roots or below one of them."""
    path = (cmds.ls(node, long=True) or [""])[0]
    for root in roots:
        root_path = (cmds.ls(root, long=True) or [""])[0]
        if root_path and (path == root_path or path.startswith(root_path + "|")):
            return True
    return False


def cache_transforms(members):
    """The transforms a cache_SET's members stand for (long names, no
    repeats): a shape or a component counts as its transform. What a shot
    publish gives Alembic as roots, so the rig check and the shot cache
    read the set the same way."""
    found = []
    for node in cmds.ls(members, objectsOnly=True, long=True) or []:
        if cmds.objectType(node, isAType="shape"):
            node = (cmds.listRelatives(node, parent=True, fullPath=True) or [node])[0]
        if cmds.objectType(node, isAType="transform") and node not in found:
            found.append(node)
    return found


def nested_in(nodes):
    """The nodes (long names) that sit below another one of them."""
    return [n for n in nodes if any(n.startswith(o + "|") for o in nodes if o != n)]


def check_cache_set(objects):
    """A Rigging publish needs exactly one cache_SET (made by the rigger,
    never by the tool) holding geometry, all of it inside what's being
    published. Returns the set's name; raises PublishError explaining what
    to fix."""
    how = ("\n\nRig publishes need a %s: an object set listing the geometry that "
           "gets rendered, which is what a shot publish caches. Rig helpers (NURBS "
           "surfaces that drive joints, collision geometry...) stay out of it. Create "
           "it by hand (select the render geometry, Create > Sets > Set, name it %s), "
           "then publish again." % (CACHE_SET, CACHE_SET))
    sets = [s for s in cmds.ls(type="objectSet") or []
            if s.split(":")[-1] == CACHE_SET
            and not cmds.referenceQuery(s, isNodeReferenced=True)]
    if not sets:
        raise PublishError("This rig has no %s." % CACHE_SET + how)
    if len(sets) > 1:
        raise PublishError("This scene has more than one %s (%s). Keep just one."
                           % (CACHE_SET, ", ".join(sets)))
    cache_set = sets[0]
    members = cmds.sets(cache_set, query=True) or []
    if not members:
        raise PublishError("%s is empty. Add the geometry to cache to it." % cache_set + how)
    geometry = []
    for m in members:
        if cmds.nodeType(m) in GEOMETRY_TYPES:
            geometry.append(m)
        else:
            geometry += cmds.listRelatives(m, allDescendents=True, fullPath=True,
                                           type=GEOMETRY_TYPES) or []
    if not geometry:
        raise PublishError("%s has no geometry in it (only %s). Add the meshes to cache."
                           % (cache_set, ", ".join(members[:5])) + how)
    # Alembic can't take a group and something inside it as separate roots,
    # so a shot's cache of this rig would fail.
    nested = nested_in(cache_transforms(members))
    if nested:
        raise PublishError(
            "%s holds both groups and things inside them: %s\nA shot's cache can't take "
            "both. Keep the group or the meshes inside it in %s, not both."
            % (cache_set, ", ".join(n.split("|")[-1] for n in nested[:5]), CACHE_SET))
    if objects:
        outside = [m for m in members if not _under(m, objects)]
        if outside:
            raise PublishError(
                "%s holds things that aren't in this publish: %s\n"
                "Publish the whole rig (or include them), or take them out of the set."
                % (cache_set, ", ".join(outside[:5])))
    return cache_set


# ---------------------------------------------------------------------------
# Rig control sets (spec §4 "Rig sets: controls and render geo", DECIDED
# 2026-10-20): the rigger makes body_controls_SET (+ face_controls_SET, +
# any custom sets); a rig publish is refused without them. Sets can hold
# sets, so mGear's or Advanced Skeleton's own sets go inside. A MetaHuman
# face's controls count as face controls automatically. Publish gathers
# the pipe's sets into RMIT_publishSet (user, 2026-10-20). The names
# Publish recognises live in rig_rules.py.
# ---------------------------------------------------------------------------

PUBLISH_SET = "RMIT_publishSet"
# A character's sets (rig_rules.CHARACTER_CONTROL_SETS); other assets use
# rig_rules.OTHER_CONTROL_SETS (controls_SET). Names live in rig_rules.
BODY_CONTROLS_SET = "body_controls_SET"
FACE_CONTROLS_SET = "face_controls_SET"
CONTROLS_SET = "controls_SET"


def _short(node):
    return node.split("|")[-1].split(":")[-1]


def _own_sets(name):
    """Object sets called name (any namespace), not from a reference."""
    return [s for s in cmds.ls(type="objectSet") or []
            if _short(s) == name and not cmds.referenceQuery(s, isNodeReferenced=True)]


def set_tree(object_set):
    """object_set and every set nested inside it."""
    found, todo = [], [object_set]
    while todo:
        s = todo.pop()
        if s in found:
            continue
        found.append(s)
        todo += [m for m in cmds.sets(s, query=True) or [] if cmds.nodeType(m) == "objectSet"]
    return found


def set_controls(object_set):
    """The transforms in a set, following sets nested inside it (long names)."""
    controls = set()
    for s in set_tree(object_set):
        for m in cmds.sets(s, query=True) or []:
            if cmds.nodeType(m) == "transform" or cmds.nodeType(m) == "joint":
                controls.add(cmds.ls(m, long=True)[0])
    return sorted(controls)


def metahuman_face_controls():
    """None if the rig has no MetaHuman (no DNA node), else the face
    controls by rig_rules.METAHUMAN: CTRL_ transforms under the face GUI
    group, minus the board and utility nodes (long names; may be empty if
    MetaHuman renamed things)."""
    import rig_rules
    rules = rig_rules.METAHUMAN
    try:
        dna = cmds.ls(type=rules["dna_node_type"]) or []
    except RuntimeError:
        dna = []        # node type unknown: the plug-in isn't loaded
    if not dna:
        return None
    skip = set(rules["not_controls"])
    found = set()
    for group in cmds.ls(type="transform", long=True) or []:
        if _short(group) != rules["face_gui_group"]:
            continue
        for node in cmds.listRelatives(group, allDescendents=True, fullPath=True,
                                       type="transform") or []:
            short = _short(node)
            if short.startswith(rules["control_prefix"]) and short not in skip:
                found.add(node)
    return sorted(found)


def _known_set_hints(asset_type=None):
    """'rig1_controllers_grp: mGear's controllers set: ...' for sets other
    tools made that are in the scene, to say what goes where (in this
    asset type's set names)."""
    import fnmatch
    import rig_rules
    hints = []
    for s in cmds.ls(type="objectSet") or []:
        for pattern, _role, text in rig_rules.KNOWN_SETS:
            if fnmatch.fnmatchcase(_short(s), pattern):
                hints.append("%s: %s" % (s, rig_rules.known_set_text(text, asset_type)))
                break
    return ("\n\nFound in this scene:\n  " + "\n  ".join(hints)) if hints else ""


def _one_set(name, how):
    sets = _own_sets(name)
    if not sets:
        raise PublishError("This rig has no %s." % name + how)
    if len(sets) > 1:
        raise PublishError("This scene has more than one %s (%s). Keep just one."
                           % (name, ", ".join(sets)))
    return sets[0]


def check_control_sets(objects, asset_type=None):
    """A Rigging publish needs the rigger's control sets, named by the
    asset's type folder (rig_rules.control_sets_for): a character has
    body_controls_SET (+ face_controls_SET), anything else (environment,
    prop, vehicle...) one controls_SET and no face set (user, 2026-11-11).
    asset_type None = character. Returns {body, face, metahuman_missing,
    metahuman_count, sets} where body is the required controls set, face
    the face set or None, metahuman_missing are MetaHuman face controls not
    yet in the face set (Publish adds them to the published file only) and
    sets is every set to export with the rig. Raises PublishError
    explaining what to fix."""
    import rig_rules
    names = rig_rules.control_sets_for(asset_type)
    character = names["face"] is not None
    kind = asset_type or "character"
    a_kind = ("an " if kind[:1].lower() in "aeiou" else "a ") + kind
    tool = ("The Rig Sets button on the mpRig shelf checks these and can make them "
            "for you.")
    if character:
        how = ("\n\nRig publishes need control sets, made by hand:\n"
               "  %s   (body controls; required)\n  %s   (face controls; required "
               "for a MetaHuman, optional otherwise)\n"
               "Create > Sets > Set for each. Sets can hold sets, so you can put an existing "
               "set (e.g. mGear's rig_controllers_grp) inside instead of the controls. "
               "Publish puts them in %s itself. %s"
               % (names["body"], names["face"], PUBLISH_SET, tool))
    else:
        how = ("\n\n%s rig needs one controls set, made by hand:\n"
               "  %s   (all its controls; required)\n"
               "No face set and no body_ in the name: those are for characters. "
               "Create > Sets > Set. Sets can hold sets, so you can put an existing "
               "set (e.g. mGear's rig_controllers_grp) inside instead of the controls. "
               "Publish puts it in %s itself. %s"
               % (a_kind[0].upper() + a_kind[1:], names["body"], PUBLISH_SET, tool))
    how += _known_set_hints(asset_type)
    # The other kind's name: say so, rather than just "no controls set".
    other = rig_rules.OTHER_CONTROL_SETS if character else rig_rules.CHARACTER_CONTROL_SETS
    if not _own_sets(names["body"]) and _own_sets(other["body"]):
        raise PublishError(
            "This rig's controls are in %s, but %s rig uses %s. Rename the set to %s."
            % (other["body"], a_kind, names["body"], names["body"]) + how)
    body = _one_set(names["body"], how)
    if not set_controls(body):
        raise PublishError("%s has no controls in it." % body + how)
    if not character:
        sets = set_tree(body)
        if objects:
            outside = [c for c in set_controls(body) if not _under(c, objects)]
            if outside:
                raise PublishError(
                    "%s holds controls that aren't in this publish: %s\n"
                    "Publish the whole rig (or include them), or take them out of the set."
                    % (body, ", ".join(_short(c) for c in outside[:5])))
        return {"body": body, "face": None, "metahuman_missing": [],
                "metahuman_count": 0,
                "sets": [s for i, s in enumerate(sets) if s not in sets[:i]]}
    face = _own_sets(FACE_CONTROLS_SET)
    face = _one_set(FACE_CONTROLS_SET, how) if face else None
    metahuman = metahuman_face_controls()
    missing = []
    if metahuman is not None:
        import rig_rules
        rules = rig_rules.METAHUMAN
        if not metahuman:
            raise PublishError(
                "This rig has MetaHuman DNA (%s) but no %s face controls under %s. "
                "MetaHuman may have renamed them: put the face controls in %s yourself, "
                "or update rig_rules.py." % (rules["dna_node_type"], rules["control_prefix"],
                                             rules["face_gui_group"], FACE_CONTROLS_SET))
        if not face:
            raise PublishError("This is a MetaHuman rig, so it needs a %s (it can be "
                               "empty: Publish adds the MetaHuman face controls)."
                               % FACE_CONTROLS_SET + how)
        have = set(set_controls(face))
        missing = [c for c in metahuman if c not in have]
    elif face and not set_controls(face):
        raise PublishError("%s is empty. Add the face controls, or delete the set if "
                           "this rig has no face." % face + how)
    if objects:
        for s in (body, face):
            outside = [c for c in set_controls(s) if not _under(c, objects)] if s else []
            if outside:
                raise PublishError(
                    "%s holds controls that aren't in this publish: %s\n"
                    "Publish the whole rig (or include them), or take them out of the set."
                    % (s, ", ".join(_short(c) for c in outside[:5])))
        # The MetaHuman face controls Publish adds itself must be exported
        # too, or face_controls_SET comes out short (review #8).
        outside = [c for c in metahuman or [] if not _under(c, objects)]
        if outside:
            import rig_rules
            raise PublishError(
                "The MetaHuman face controls (%d, e.g. %s) aren't inside the group "
                "being published, so the face would publish without them.\n"
                "Put %s inside the rig's top group, or select a group that holds it."
                % (len(outside), ", ".join(_short(c) for c in outside[:3]),
                   rig_rules.METAHUMAN["face_gui_group"]))
    sets = set_tree(body) + (set_tree(face) if face else [])
    return {"body": body, "face": face,
            "metahuman_missing": missing,
            "metahuman_count": len(metahuman) if metahuman is not None else 0,
            "sets": [s for i, s in enumerate(sets) if s not in sets[:i]]}


class _PublishSet(object):
    """For the length of the export, RMIT_publishSet holds exactly the
    pipe's sets (cache_SET, body_controls_SET, face_controls_SET). Made by
    Publish (user, 2026-10-20); if the scene already has one, its members
    are swapped for the export and put back after, so the working scene
    ends as it was. Exported with the rig via plan["set_uuids"]."""

    def __init__(self, plan, members):
        self.plan, self.members = plan, [m for m in members if m]
        self.made, self.existing, self.before = None, None, []

    def __enter__(self):
        own = _own_sets(PUBLISH_SET)
        if own:
            self.existing = own[0]
            self.before = cmds.sets(self.existing, query=True) or []
            if self.before:
                cmds.sets(self.before, remove=self.existing)
            cmds.sets(self.members, add=self.existing)
            node = self.existing
        else:
            node = self.made = cmds.sets(self.members, name=PUBLISH_SET)
        self.plan["set_uuids"] = list(self.plan.get("set_uuids") or []) + \
            cmds.ls(node, uuid=True)
        return self

    def __exit__(self, *exc):
        if self.made and cmds.objExists(self.made):
            cmds.delete(self.made)
        if self.existing and cmds.objExists(self.existing):
            now = cmds.sets(self.existing, query=True) or []
            if now:
                cmds.sets(now, remove=self.existing)
            if self.before:
                cmds.sets(self.before, add=self.existing)
        return False


class _AddedToSet(object):
    """Add nodes to a set for the length of an export, then take them out
    again, so the working scene ends as it was (MetaHuman face controls
    into face_controls_SET for the published file only)."""

    def __init__(self, object_set, nodes):
        self.object_set, self.nodes = object_set, list(nodes or [])

    def __enter__(self):
        if self.object_set and self.nodes:
            cmds.sets(self.nodes, add=self.object_set)
        return self

    def __exit__(self, *exc):
        if self.object_set and self.nodes and cmds.objExists(self.object_set):
            cmds.sets(self.nodes, remove=self.object_set)
        return False


# A MetaHuman's face board (rig_rules.METAHUMAN face_gui_group) is built from
# meshes (frames, sliders, text) that render by default; a rig publish turns
# their render stats off so they never show in a render (user, 2026-11-24).
# Viewport display is untouched, so animators still see and pick the board.
NOT_RENDERABLE = ("primaryVisibility", "castsShadows", "receiveShadows",
                  "visibleInReflections", "visibleInRefractions",
                  "aiVisibleInDiffuseReflection", "aiVisibleInSpecularReflection",
                  "aiVisibleInDiffuseTransmission", "aiVisibleInSpecularTransmission",
                  "aiVisibleInVolume", "aiSelfShadows")


def metahuman_face_gui_geo(objects=None):
    """The renderable shapes (mesh, NURBS surface) under a MetaHuman's face
    GUI group, long names; only those inside objects when given."""
    import rig_rules
    found = set()
    for group in cmds.ls(type="transform", long=True) or []:
        if _short(group) != rig_rules.METAHUMAN["face_gui_group"]:
            continue
        if objects and not _under(group, objects):
            continue
        for kind in ("mesh", "nurbsSurface"):
            for shape in cmds.listRelatives(group, allDescendents=True, fullPath=True,
                                            type=kind) or []:
                if not cmds.getAttr(shape + ".intermediateObject"):
                    found.add(shape)
    return sorted(found)


class _NotRenderable(object):
    """Turn the shapes' render stats off for the length of the export, then
    put every value (and lock) back, so the working scene ends as it was.
    A stat driven by a connection is left alone and listed in skipped."""

    def __init__(self, shapes):
        self.shapes, self.before, self.skipped = list(shapes or []), [], []

    def __enter__(self):
        for shape in self.shapes:
            for attr in NOT_RENDERABLE:
                plug = "%s.%s" % (shape, attr)
                if not cmds.attributeQuery(attr, node=shape, exists=True):
                    continue
                if cmds.listConnections(plug, source=True, destination=False):
                    self.skipped.append(plug)
                    continue
                value, locked = cmds.getAttr(plug), cmds.getAttr(plug, lock=True)
                if not value:
                    continue
                self.before.append((plug, value, locked))
                self._set(plug, False, locked)
        return self

    @staticmethod
    def _set(plug, value, locked):
        if locked:
            cmds.setAttr(plug, lock=False)
        cmds.setAttr(plug, value)
        if locked:              # locked in the published file too
            cmds.setAttr(plug, lock=True)

    def __exit__(self, *exc):
        for plug, value, locked in self.before:
            if cmds.objExists(plug):
                self._set(plug, value, locked)
        return False


# ---------------------------------------------------------------------------
# Rig publish group (user, 2026-10-20): like the model and camera, the
# published rig sits in <asset>_rig_GRP (pipe icon, locked at the origin),
# whose stamp also lists the rig's textures, MetaHuman DNA files, plug-ins
# and control-set details. Made in the published file only: a rig can't be
# duplicated like a model, so its top nodes are parented under the group
# for the export and put back afterwards.
# ---------------------------------------------------------------------------

def required_plugins():
    """[name, version] of loaded plug-ins whose node types the scene uses
    (not counting referenced nodes): what the rig needs to work elsewhere."""
    found = []
    for plugin in sorted(cmds.pluginInfo(query=True, listPlugins=True) or []):
        types = cmds.pluginInfo(plugin, query=True, dependNode=True) or []
        if any(n for t in types for n in (cmds.ls(type=t) or [])
               if not cmds.referenceQuery(n, isNodeReferenced=True)):
            found.append([plugin, cmds.pluginInfo(plugin, query=True, version=True)])
    return found


class _RigGroup(object):
    """For the length of the export, parent the rig's top nodes (relative,
    so their own values don't change) under a stamped <asset>_rig_GRP;
    afterwards put them back where they were and delete the group. An
    existing node with the group's name steps aside meanwhile."""

    def __init__(self, plan, objects, info):
        self.plan, self.objects, self.info = plan, objects, info
        self.group, self.roots, self.aside = None, [], None

    def __enter__(self):
        name = pipe_group_name(self.plan["asset"], RIG_CODE)
        roots = cmds.ls(_model_roots(self.objects), uuid=True)
        if cmds.objExists(name):
            self.aside = cmds.ls(name, uuid=True)[0]
            cmds.rename(name, "pipeTmp_" + name)
        for uuid in roots:
            node = cmds.ls(uuid, long=True)[0]
            parent = cmds.listRelatives(node, parent=True, fullPath=True)
            self.roots.append((uuid, cmds.ls(parent[0], uuid=True)[0] if parent else None))
        group = make_pipe_group(name)
        self.group = cmds.ls(group, long=True)[0]
        try:
            cmds.parent(cmds.ls(roots, long=True), self.group, relative=True)
            self.group = cmds.ls(cmds.ls(group, uuid=True)[0], long=True)[0]
            _stamp(self.group, self.info)
            finish_pipe_group(self.group)
        except Exception:
            self._undo()
            raise
        return self

    def _undo(self):
        group_uuid = cmds.ls(self.group, uuid=True) if self.group and cmds.objExists(self.group) else []
        for uuid, parent in self.roots:
            node = cmds.ls(uuid, long=True)
            if not node:
                continue
            current = cmds.listRelatives(node[0], parent=True, fullPath=True)
            if parent:
                if not current or cmds.ls(current[0], uuid=True)[0] != parent:
                    cmds.parent(node[0], cmds.ls(parent, long=True)[0], relative=True)
            elif current:
                cmds.parent(node[0], world=True, relative=True)
        if group_uuid and cmds.ls(group_uuid):
            delete_pipe_group(cmds.ls(group_uuid)[0])   # the rig itself stays
        if self.aside and cmds.ls(self.aside):
            cmds.rename(cmds.ls(self.aside)[0], pipe_group_name(self.plan["asset"], RIG_CODE))

    def __exit__(self, *exc):
        self._undo()
        return False


def rig_group_info(plan, scene_path, files):
    """The rig group's stamp: the model group's fields plus the rig's
    textures, DNA files (portable paths, read by pipeEnv.fix_dna_paths),
    plug-ins and control-set details. Lists are JSON text."""
    import rig_rules
    sets = plan.get("control_sets") or {}
    return pipe_group_info(plan, scene_path) + [
        ("textures", json.dumps(files.stamp_textures)),
        ("dna", json.dumps(files.stamp_dna)),
        ("plugins", json.dumps(required_plugins())),
        ("rigRulesVersion", rig_rules.VERSION),
        ("metahumanFaceControls", sets.get("metahuman_count", 0)),
        ("faceControlsAdded", len(sets.get("metahuman_missing") or [])),
        ("faceGuiNotRenderable", plan.get("face_gui_not_renderable", 0)),
    ]


def export_rig_to_h_drive(objects, plan, scene_path, textures=(), dna=(), face_fill=(None, [])):
    """Rig publish: textures and DNA copied to the version's folder on the H
    drive, MetaHuman face controls added to face_controls_SET, the pipe's
    sets gathered in RMIT_publishSet, the rig in a stamped <asset>_rig_GRP,
    all in the published file only; the working scene ends as it was.
    objects empty = the whole scene."""
    import publishTool_textures as tex
    # DNA nodes go with a selected-objects export even if nothing selected
    # connects to them (a real one is wired to the joints anyway).
    plan["set_uuids"] = list(plan.get("set_uuids") or []) + [d["uuid"] for d in dna or []]
    sets = plan.get("control_sets") or {}
    pipe_sets = [plan.get("cache_set"), sets.get("body"), sets.get("face")]
    import publishTool_look as look
    gui = metahuman_face_gui_geo(objects)
    with _AddedToSet(*face_fill), _PublishSet(plan, pipe_sets), _NotRenderable(gui) as quiet, \
            tex.PublishedTextures(textures, plan, dna) as files:
        plan["face_gui_not_renderable"] = len(gui)
        if quiet.skipped:
            plan.setdefault("warnings", []).append(
                "MetaHuman face board: %d render setting(s) are driven by a connection, "
                "so Publish left them as they are (e.g. %s)." % (len(quiet.skipped), quiet.skipped[0]))
        with _RigGroup(plan, objects, rig_group_info(plan, scene_path, files)) as rig:
            # The look of what the rig caches (its cache_SET), for animation
            # caches (spec "Shaders on caches").
            cache_set = plan.get("cache_set")
            roots = (cache_transforms(cmds.sets(cache_set, query=True) or [])
                     if cache_set and cmds.objExists(cache_set) else [])
            looks = look.export_look(plan, roots) if roots else None
            if looks:
                _stamp(rig.group, [("look", os.path.basename(looks[0]))])
            try:
                export_to_h_drive([rig.group] if objects else [], plan)
            except Exception:
                look.remove(looks)      # no publish: no look left behind
                raise
    if files.stamp_dna:
        plan.setdefault("warnings", []).append(
            "MetaHuman DNA published: %s. Check head and body point at the right files."
            % ", ".join("%s -> %s" % (d["node"], d["file"]) for d in files.stamp_dna))


# Script nodes run code when a scene opens, which is how Maya scene viruses
# spread (spec §4 "Shot (animation) publish v0", item 8: on 2026-10-15 a
# student scene carried maya_secure_system). A published file reaches the
# shared H drive and every shot built from it, so publishing refuses any
# script node but Maya's own two, and those two only with ordinary MEL in
# them.
STANDARD_SCRIPT_NODES = ("uiConfigurationScriptNode", "sceneConfigurationScriptNode")
SUSPICIOUS_SCRIPT_TEXT = re.compile(
    r"python\s*\(|\bimport\s+\w|exec\s*\(|eval\s*\(|base64|b64decode|zlib|"
    r"userSetup|scriptJob|maya_secure_system|vaccine|leukocyte|fuckVirus",
    re.IGNORECASE)


def check_script_nodes():
    """Refuse a scene with a script node that isn't Maya's own (in this
    scene or in anything it references). Raises PublishError naming each
    node and how to get rid of it."""
    bad = []
    for node in cmds.ls(type="script") or []:
        short = node.split("|")[-1].split(":")[-1]
        code = "%s\n%s" % (cmds.getAttr(node + ".before") or "",
                           cmds.getAttr(node + ".after") or "")
        if short in STANDARD_SCRIPT_NODES and not SUSPICIOUS_SCRIPT_TEXT.search(code):
            continue
        where = ""
        if cmds.referenceQuery(node, isNodeReferenced=True):
            where = " (from the reference %s)" % os.path.basename(
                cmds.referenceQuery(node, filename=True, withoutCopyNumber=True))
        bad.append(node + where)
    if bad:
        raise PublishError(
            "This scene contains script nodes, which run code when the scene is "
            "opened, so it can't be published:\n  %s\n\n"
            "Scene viruses hide in script nodes, and a publish goes to the shared "
            "H drive and into everyone's shots. If you didn't add these on purpose, "
            "delete them (Windows > General Editors > Expression Editor > Select "
            "Filter > By Script Node Name), save, and publish again. If one comes "
            "from a reference, fix that file first. Ask your teacher if you're unsure."
            % "\n  ".join(bad))


def export_to_h_drive(objects, plan):
    """Export only the given objects (and their children) to plan['dest'].
    objects empty = the whole scene. Published files never carry a
    namespace (spec §3i); the working scene isn't changed."""
    missing = [o for o in objects if not cmds.objExists(o)]
    if missing:
        raise PublishError("Not in the scene any more: %s" % ", ".join(missing))
    if os.path.exists(plan["dest"]):
        raise PublishError("%s already exists — try again." % plan["dest"])
    if not os.path.isdir(plan["h_folder"]):
        os.makedirs(plan["h_folder"])
    file_type = "mayaAscii" if plan["ext"] == ".ma" else "mayaBinary"
    selection = cmds.ls(selection=True)
    uuids = cmds.ls(objects, uuid=True) if objects else []
    try:
        with _NoNamespaces() as clean:
            if objects:
                cmds.select(cmds.ls(uuids), replace=True)
                if plan.get("set_uuids"):
                    # The sets themselves, not just their members (a rig's
                    # cache_SET and control sets, nested ones included).
                    cmds.select(cmds.ls(plan["set_uuids"]), add=True, noExpand=True)
                cmds.file(plan["dest"], exportSelected=True, type=file_type,
                          constructionHistory=True, channels=True, constraints=True,
                          expressions=True, shader=True, preserveReferences=True,
                          force=True)
            else:
                # Whole scene: everything except unassigned shaders.
                with _WithoutUnusedShading() as unused:
                    cmds.file(plan["dest"], exportAll=True, type=file_type,
                              preserveReferences=True, force=True)
                plan["unused_shading_left_out"] = unused.removed
                drop_unknown_requires(plan["dest"])
    finally:
        cmds.select(selection, replace=True) if selection else cmds.select(clear=True)
    _lock(plan["dest"])
    plan["namespaces_removed"] = sorted(clean.namespaces)


# ---------------------------------------------------------------------------
# Pipe group (spec §4 item 6a "Model publish clean-up + pipe group",
# DECIDED 2026-10-19): every model publish is wrapped in <asset>_<code>_GRP,
# which carries the publish's identity. It replaces the publishInfo node.
# ---------------------------------------------------------------------------

PIPE_ATTR_PREFIX = "pipe_"
ID_ATTR = PIPE_ATTR_PREFIX + "sgAssetId"
# Outliner icon on every pipe group, so it reads as "from the pipe" (user,
# 2026-10-20). Just the file name: Maya finds it in the prefs icons folder
# the pipe installer copies to (shelfDev/mpPipe/icons). Missing icon = the
# normal container icon, nothing breaks. Only shown on a container, hence
# make_pipe_group.
PIPE_ICON = "iconPipeOutliner.png"
# The USD hierarchy's top group (modelTool_usd) is geo_USD, red in the
# Outliner, in the work scene only (user 2026-11-24): the model publish's
# copy is named geo, uncoloured, so it doesn't travel down the pipe.
USD_WORK_TOP, USD_TOP = "geo_USD", "geo"
GROUP_CHANNELS = ("translateX", "translateY", "translateZ", "rotateX", "rotateY",
                  "rotateZ", "scaleX", "scaleY", "scaleZ", "visibility")


def pipe_group_name(asset, code):
    return "%s_%s_GRP" % (asset, code)


def make_pipe_group(name):
    """An empty pipe group at the world root. A dagContainer (Maya's own
    "asset" node, no plug-in needed) rather than a plain group, because the
    Outliner only shows a custom iconName on a container (tested
    2026-10-20). It moves and parents like a group; children parented
    under it become its members, and stop being when parented out."""
    return cmds.container(type="dagContainer", name=name)


def delete_pipe_group(group):
    """Delete a pipe group but never its members: anything still inside is
    taken out of the container first (cmds.delete on a container would
    take its members with it)."""
    members = []
    if cmds.nodeType(group) == "dagContainer":
        members = cmds.container(group, query=True, nodeList=True) or []
    if members:
        cmds.container(group, edit=True, removeNode=members)
    cmds.delete(group)


def finish_pipe_group(group):
    """Every published asset's top group (user, 2026-10-20): the pipe icon
    in the Outliner, and locked at the world origin with its channels
    hidden so it can't be moved by accident. Only the group: what's inside
    it (the model's own transforms, a rig's controls) stays free."""
    cmds.setAttr(group + ".iconName", PIPE_ICON, type="string")
    for attr in GROUP_CHANNELS:
        plug = "%s.%s" % (group, attr)
        cmds.setAttr(plug, 1 if attr.startswith("scale") or attr == "visibility" else 0)
        cmds.setAttr(plug, lock=True, keyable=False, channelBox=False)


def is_pipe_group(node):
    return bool(cmds.objExists(node) and cmds.attributeQuery(ID_ATTR, node=node, exists=True))


def artist_name(login):
    """The person's name from ShotGrid, found by RMIT ID (sg_rmit_id) or
    login. "" if ShotGrid can't say; the publish doesn't depend on it."""
    try:
        sg = _shotgrid().get_connection()
        for field in ("sg_rmit_id", "login"):
            user = sg.find_one("HumanUser", [[field, "is", login]], ["name"])
            if user:
                return user["name"] or ""
    except Exception:
        pass
    return ""


def pipe_group_info(plan, scene_path):
    """What the pipe group records, in the order it's added."""
    return [
        ("sgAssetId", (plan.get("sg_asset") or {}).get("id") or 0),
        ("asset", plan["asset"]),
        ("assetType", plan["asset_type"]),
        ("department", plan["code"]),
        ("version", plan["version"]),
        ("artistId", plan["login"]),
        ("artistName", artist_name(plan["login"])),
        ("published", datetime.now().isoformat(timespec="seconds")),
        ("sourceScene", os.path.normpath(scene_path)),
    ]


def _stamp(group, info):
    for name, value in info:
        attr = PIPE_ATTR_PREFIX + name
        if isinstance(value, int):
            cmds.addAttr(group, longName=attr, attributeType="long")
            cmds.setAttr("%s.%s" % (group, attr), value)
        else:
            cmds.addAttr(group, longName=attr, dataType="string")
            cmds.setAttr("%s.%s" % (group, attr), value, type="string")
        cmds.setAttr("%s.%s" % (group, attr), lock=True)


def is_shot_camera_group(node):
    """A <shot>_cam_GRP Build brought in: its pipe stamp says cam."""
    attr = PIPE_ATTR_PREFIX + "department"
    return (cmds.attributeQuery(attr, node=node, exists=True)
            and cmds.getAttr("%s.%s" % (node, attr)) == "cam")


def _model_roots(objects):
    """The transforms a model publish takes: the given ones (nothing given
    = every top-level object except Maya's default cameras and shot
    cameras Build brought in, e.g. to check an environment's layout, user
    2026-11-12), without any that sit below another one, and with an
    existing pipe group swapped for its contents (republishing a scene
    built from a publish)."""
    if objects:
        nodes = cmds.ls(objects, long=True, type="transform") or []
    else:
        nodes = [n for n in cmds.ls(assemblies=True, long=True) or []
                 if not any(cmds.camera(s, query=True, startupCamera=True)
                            for s in cmds.listRelatives(n, shapes=True, fullPath=True,
                                                        type="camera") or [])
                 and not is_shot_camera_group(n)]
    roots = []
    for node in nodes:
        if is_pipe_group(node):
            roots += cmds.listRelatives(node, children=True, fullPath=True,
                                        type="transform") or []
        else:
            roots.append(node)
    roots = [r for r in roots if not any(r.startswith(o + "|") for o in roots if o != r)]
    if not roots:
        raise PublishError("There's nothing to publish: no objects in the scene/selection.")
    return roots


def _shown(node):
    """Is this one node switched on: its own visibility, LOD visibility,
    and any display layer it's in."""
    if not cmds.getAttr(node + ".visibility"):
        return False
    if cmds.attributeQuery("lodVisibility", node=node, exists=True) and \
            not cmds.getAttr(node + ".lodVisibility"):
        return False
    for layer in cmds.listConnections(node + ".drawOverride", source=True, destination=False,
                                      type="displayLayer") or []:
        if not cmds.getAttr(layer + ".visibility"):
            return False
    return True


def visible_in_scene(node):
    """Shown in the viewport: the node and every parent above it switched on."""
    path = (cmds.ls(node, long=True) or [""])[0]
    parts = path.split("|")
    return all(_shown("|".join(parts[:i])) for i in range(2, len(parts) + 1))


def hidden_inside(root):
    """Paths below root (e.g. '|door001') of transforms and geometry shapes
    that are hidden, so a model publish can leave them out (user,
    2026-10-19). Only the top-most hidden thing of a branch is listed."""
    found = []
    for node in sorted(cmds.listRelatives(root, allDescendents=True, fullPath=True) or [], key=len):
        if any(node.startswith(root + h + "|") for h in found):
            continue
        is_geo = cmds.nodeType(node) in GEOMETRY_TYPES
        if (cmds.nodeType(node) == "transform" or is_geo) and not _shown(node):
            if not (is_geo and cmds.getAttr(node + ".intermediateObject")):
                found.append(node[len(root):])
    return found


def _remove_empty_groups(nodes):
    """Delete transforms under (and including) nodes that hold no shape at
    all any more. Returns their short names."""
    removed = []
    candidates = []
    for node in cmds.ls(nodes, long=True) or []:
        candidates.append(node)
        candidates += cmds.listRelatives(node, allDescendents=True, fullPath=True,
                                         type="transform") or []
    for node in sorted(set(candidates), key=len, reverse=True):     # deepest first
        if cmds.objExists(node) and cmds.nodeType(node) == "transform" and \
                not cmds.listRelatives(node, allDescendents=True, type="shape"):
            removed.append(node.split("|")[-1])
            cmds.delete(node)
    return sorted(removed)


def export_model_to_h_drive(objects, plan, scene_path, textures=()):
    """Model publish: the published file holds a clean copy of the model,
    transforms frozen and history deleted, inside <asset>_model_GRP with
    the publish's identity stamped on it. Done on duplicates; the working
    scene ends exactly as it was (names, transforms, history, selection).
    objects empty = every top-level object. textures (from
    publishTool_textures.collect) are copied to the version's folder on
    the H drive like a rig's (user, 2026-10-28); none = an untextured
    model, published as before."""
    import publishTool_textures as tex
    missing = [o for o in objects if not cmds.objExists(o)]
    if missing:
        raise PublishError("Not in the scene any more: %s" % ", ".join(missing))
    if os.path.exists(plan["dest"]):
        raise PublishError("%s already exists — try again." % plan["dest"])
    if not os.path.isdir(plan["h_folder"]):
        os.makedirs(plan["h_folder"])
    # The copies share the originals' shaders, so pointing the file nodes
    # at the H drive copies for the export is enough.
    with tex.PublishedTextures(textures, plan) as files:
        info = pipe_group_info(plan, scene_path)
        if files.stamp_textures:
            info.append(("textures", json.dumps(files.stamp_textures)))
        _export_model(objects, plan, info)


def _export_model(objects, plan, info):
    file_type = "mayaAscii" if plan["ext"] == ".ma" else "mayaBinary"
    group_name = pipe_group_name(plan["asset"], plan["code"])
    selection = cmds.ls(selection=True)
    uuids = cmds.ls(objects, uuid=True) if objects else []
    moved, made = [], []      # (uuid, name) renamed out of the way; temp nodes
    try:
        with _NoNamespaces() as clean:
            try:
                # By UUID: renaming things out of the way changes paths.
                roots = cmds.ls(_model_roots(cmds.ls(uuids) if objects else []), uuid=True)
                # The copies take the originals' names, so the published
                # file reads the same as the scene; the originals step aside.
                for node in cmds.ls(group_name, long=True) or []:
                    moved.append((cmds.ls(node, uuid=True)[0], node.split("|")[-1]))
                    cmds.rename(node, "pipeTmp_" + node.split("|")[-1])
                # What's hidden is worked out on the originals (layers,
                # parents above the selection), then left out of the copies.
                hidden_roots = [cmds.ls(u, long=True)[0] for u in roots
                                if not visible_in_scene(cmds.ls(u, long=True)[0])]
                if hidden_roots and len(hidden_roots) == len(roots):
                    raise PublishError("Everything selected is hidden: %s"
                                       % ", ".join(r.split("|")[-1] for r in hidden_roots))
                roots = [u for u in roots if cmds.ls(u, long=True)[0] not in hidden_roots]
                left_out = [r.split("|")[-1] for r in hidden_roots]
                hidden = dict((u, hidden_inside(cmds.ls(u, long=True)[0])) for u in roots)
                copies, twins = [], []      # twins: (original, copy) for _CopiesDriveShaders
                if any(cmds.ls(u, long=True)[0] == "|" + USD_WORK_TOP for u in roots):
                    for node in cmds.ls("|" + USD_TOP, long=True) or []:
                        moved.append((cmds.ls(node, uuid=True)[0], USD_TOP))
                        cmds.rename(node, "pipeTmp_" + USD_TOP)
                for uuid in roots:
                    root = cmds.ls(uuid, long=True)[0]
                    short = root.split("|")[-1]
                    copy = cmds.duplicate(root, returnRootsOnly=True)[0]
                    made.append(cmds.ls(copy, uuid=True)[0])
                    moved.append((uuid, short))
                    cmds.rename(cmds.ls(uuid)[0], "pipeTmp_" + short)
                    work_top = root == "|" + USD_WORK_TOP
                    copy = cmds.rename(copy, USD_TOP if work_top else short)
                    if work_top:        # the scene's cue stays in the scene
                        cmds.setAttr(copy + ".useOutlinerColor", False)
                    if cmds.listRelatives(copy, parent=True):
                        copy = cmds.parent(copy, world=True)[0]
                    copy = cmds.ls(copy, long=True)[0]
                    for suffix in hidden[uuid]:
                        if cmds.objExists(copy + suffix):
                            cmds.delete(copy + suffix)
                            left_out.append(suffix.split("|")[-1])
                    copies.append(cmds.ls(copy, uuid=True)[0])
                    twins.append((uuid, copies[-1]))
                empties = _remove_empty_groups(cmds.ls(copies, long=True))
                copies = [u for u in copies if cmds.ls(u)]
                if not copies:
                    raise PublishError("Nothing left to publish: everything selected is "
                                       "hidden or an empty group.")
                plan["left_out"] = {"hidden": sorted(left_out), "empty": empties}
                copy_nodes = cmds.ls(copies, long=True)
                # Invalid / unused components (Mesh Cleanup) make Maya warn
                # "errors have occurred while reading this scene" on every
                # open of the publish. Cleaned on the copies only.
                meshes = [m for m in cmds.listRelatives(copy_nodes, allDescendents=True,
                                                        fullPath=True, type="mesh") or []
                          if not cmds.getAttr(m + ".intermediateObject")]
                for mesh in meshes:     # one at a time: one bad mesh mustn't stop the rest
                    try:
                        cmds.polyClean(mesh, cleanEdges=True, cleanVertices=True)
                    except RuntimeError:
                        pass        # nothing to clean / not cleanable: publish as is
                everything = copy_nodes + (cmds.listRelatives(
                    copy_nodes, allDescendents=True, fullPath=True) or [])
                cmds.delete(everything, constructionHistory=True)
                leftovers = [s for s in cmds.ls(everything, shapes=True, long=True) or []
                             if cmds.objExists(s) and cmds.getAttr(s + ".intermediateObject")]
                if leftovers:
                    cmds.delete(leftovers)     # e.g. "Orig" shapes from deformers
                cmds.makeIdentity(copy_nodes, apply=True, translate=True, rotate=True,
                                  scale=True, normal=0, preserveNormals=True)
                group = make_pipe_group(group_name)
                made.append(cmds.ls(group, uuid=True)[0])
                cmds.parent(cmds.ls(copies, long=True), group)
                # The model's look, for animation caches (spec "Shaders on
                # caches"): the copies share the originals' shaders, so only
                # what's assigned inside the group counts.
                import publishTool_look as look
                with _CopiesDriveShaders(twins):
                    looks = look.export_look(plan, [cmds.ls(group, long=True)[0]])
                    _stamp(group, info + ([("look", os.path.basename(looks[0]))]
                                          if looks else []))
                    finish_pipe_group(group)
                    cmds.select(group, replace=True)
                    # Unknown plug-in data (old editor bookmarks, Redshift...)
                    # never belongs to a model and stops a .ma being written.
                    try:
                        with _WithoutUnknownData() as unknown:
                            cmds.file(plan["dest"], exportSelected=True, type=file_type,
                                      constructionHistory=True, channels=True,
                                      constraints=True, expressions=True, shader=True,
                                      preserveReferences=True, force=True)
                        # ABC / USD / FBX / OBJ for other software, from the
                        # same copy (publishTool_outputs).
                        import publishTool_outputs as outputs
                        outputs.write(plan, [cmds.ls(group, long=True)[0]])
                    except Exception:
                        look.remove(looks)      # no publish: no look left behind
                        if os.path.exists(plan["dest"]):
                            os.chmod(plan["dest"], stat.S_IWRITE | stat.S_IREAD)
                            os.remove(plan["dest"])
                        raise
                plan["left_out"]["unknown"] = len(unknown.removed)
                plan["left_out"]["requires"] = drop_unknown_requires(plan["dest"])
            finally:
                # Copies and group gone, originals back to their names,
                # before the namespaces are put back.
                if cmds.ls(made):
                    cmds.delete(cmds.ls(made))
                for uuid, short in reversed(moved):
                    if cmds.ls(uuid):
                        cmds.rename(cmds.ls(uuid)[0], short)
    finally:
        cmds.select(selection, replace=True) if selection else cmds.select(clear=True)
    _lock(plan["dest"])
    plan["namespaces_removed"] = sorted(clean.namespaces)
    plan["pipe_group"] = group_name


def _lock(path):
    # "Locked" for now = read-only file attribute (spec §4: locking OPEN).
    os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


# ---------------------------------------------------------------------------
# Publish on scratch, then send to H (PIPE_RULES rule 14, 2026-11-30: "we
# don't want any work done on H drive. All work gets done on the scratch").
# The exporters write into a staging folder on scratch laid out like H;
# only when everything has been written are the finished files copied to
# H (added, never replacing anything) and locked. A failed publish leaves
# nothing on H, and the staging folder is removed either way, because
# scratch is small.
# ---------------------------------------------------------------------------

STAGING_FOLDER = "_pipePublishing"      # in the scratch root, beside the films
_STAGES = []                            # [(staging root, H root)] while staged


def _norm(path):
    return os.path.normcase(os.path.normpath(path))


def _reroot_value(value, old, new):
    if isinstance(value, str):
        n = _norm(value)
        if n == old or n.startswith(old + os.sep):
            return os.path.join(new, os.path.normpath(value)[len(old):].lstrip("\\/"))
        return value
    if isinstance(value, dict):
        for k in list(value):
            value[k] = _reroot_value(value[k], old, new)
        return value
    if isinstance(value, list):
        value[:] = [_reroot_value(v, old, new) for v in value]
        return value
    if isinstance(value, tuple):
        return tuple(_reroot_value(v, old, new) for v in value)
    return value


def reroot(plan, old_root, new_root):
    """Every path in plan (nested dicts and lists included, changed in
    place) under old_root moved to the same place under new_root."""
    return _reroot_value(plan, _norm(old_root), os.path.normpath(new_root))


def on_h(path):
    """The H-drive path of a path inside an active staging folder (or the
    path itself): for reading things that are on H, not in this publish,
    e.g. another asset's published textures."""
    for stage, h_root in reversed(_STAGES):
        n = _norm(path)
        if n == _norm(stage) or n.startswith(_norm(stage) + os.sep):
            return os.path.join(h_root, os.path.normpath(path)[len(os.path.normpath(stage)):]
                                .lstrip("\\/"))
    return path


def _discard(folder):
    if not os.path.isdir(folder):
        return
    for dirpath, _, names in os.walk(folder):
        for name in names:
            try:
                os.chmod(os.path.join(dirpath, name), stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
    shutil.rmtree(folder, ignore_errors=True)
    parent = os.path.dirname(folder)
    try:
        os.rmdir(parent)            # the _pipePublishing folder, once it's empty
    except OSError:
        pass


def send_to_h(stage, h_root, last=(), about=None):
    """Copy every file in stage to the same place under h_root and lock it.
    Adds only: if anything is already on H (someone published the same
    version at the same moment), nothing is copied. Files in last (H paths,
    e.g. the published scene) go last, so a version only shows up on H once
    its other files are there. Returns the H paths written. about: what
    the publish is, for its pipe stats record (hfs.Record)."""
    pairs = []
    for dirpath, _, names in os.walk(stage):
        for name in names:
            src = os.path.join(dirpath, name)
            pairs.append((src, os.path.join(h_root, os.path.relpath(src, stage))))
    final = set(_norm(p) for p in last)
    pairs.sort(key=lambda p: _norm(p[1]) in final)
    # Plain files or Google Drive (hfs): added only, each confirmed (on
    # Drive, Google's checksum) and locked; a half-sent publish is taken
    # back, never left on H.
    try:
        return hfs.send(pairs, stats=dict(about or {}, root=h_root, kind="publish"))
    except hfs.HError as e:
        raise PublishError(str(e))


class Staged(object):
    """with Staged(plan, h_root, scratch_root, last=[plan["dest"]]): the
    exporters inside write to a staging folder on scratch (plan's H paths
    point there while inside); on a clean exit the files go to H and the
    plan points at H again. plan['sent']: the H paths written."""

    def __init__(self, plan, h_root, scratch_root, last=()):
        self.plan, self.last = plan, list(last)
        self.h_root = os.path.normpath(resolve_root(h_root))
        self.scratch_root = resolve_root(scratch_root)
        self.stage = None

    def __enter__(self):
        parent = os.path.join(self.scratch_root, STAGING_FOLDER)
        if not os.path.isdir(parent):
            os.makedirs(parent)
        self.stage = tempfile.mkdtemp(prefix="publish-", dir=parent)
        reroot(self.plan, self.h_root, self.stage)
        _STAGES.append((self.stage, self.h_root))
        return self

    def __exit__(self, kind, value, tb):
        _STAGES.remove((self.stage, self.h_root))
        if kind is None and handoff.is_enabled():
            # Sent later, by handoff.finish (in the background, after the
            # ShotGrid details are worked out): the stage stays until then.
            # Rerooted first, so the stage's own path isn't rewritten.
            reroot(self.plan, self.stage, self.h_root)
            self.plan["_staged"] = {
                "stage": self.stage, "h_root": self.h_root, "last": self.last,
                "about": {k: self.plan[k] for k in ("login", "code", "version")
                          if k in self.plan}}
            return False
        try:
            if kind is None:
                self.plan["sent"] = send_to_h(
                    self.stage, self.h_root, self.last,
                    {k: self.plan[k] for k in ("login", "code", "version") if k in self.plan})
        finally:
            reroot(self.plan, self.stage, self.h_root)
            _discard(self.stage)
        return False


# ---------------------------------------------------------------------------
# ShotGrid — film folder -> Project (pipeline.json), asset folder -> Asset
# ---------------------------------------------------------------------------

def _match_key(name):
    """Folder names are camelCase versions of ShotGrid codes (§3f), so
    compare with case, spaces and punctuation stripped:
    'Backpack' == 'backpack', 'bakedBeans_Can' == 'bakedBeansCan'."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def load_film_config(h_root, film):
    path = os.path.join(h_root, film, FILM_CONFIG_NAME)
    try:
        return hfs.read_json(path)
    except (IOError, OSError, ValueError, hfs.HError):
        raise PublishError(
            "No %s found in the film folder on the H drive:\n%s\n"
            "It says which ShotGrid project this film belongs to."
            % (FILM_CONFIG_NAME, path))


def _shotgrid():
    try:
        import shotgridConnect
    except ImportError:
        raise PublishError("shotgridConnect isn't installed (it comes with shotSub).")
    # Signed in as yourself through pipingHot (user 2026-12-07), or the
    # pipe refuses: no tool works unless ShotGrid knows who you are.
    signed_in()
    if not shotgridConnect.has_known_identity():
        # Who you are is the pipe's login matched on ShotGrid (sg_rmit_id),
        # not typed into shotSub (user, 2026-12-01).
        try:
            login = who()
        except PublishError:
            login = "?"
        raise PublishError(
            "ShotGrid has no person with your RMIT ID (%s), so it doesn't know who you "
            "are.\nAsk your teacher to put %s in your ShotGrid user's RMIT ID field."
            % (login, login))
    return shotgridConnect


def find_shotgrid_asset(plan, h_root):
    """Return the ShotGrid Asset whose code matches the asset folder."""
    film_config = load_film_config(h_root, plan["film"])
    sgc = _shotgrid()
    sg = sgc.get_connection()
    project = {"type": "Project", "id": film_config["shotgrid_project_id"]}
    assets = sg.find("Asset", [["project", "is", project]], ["id", "code"])
    matches = [a for a in assets if _match_key(a["code"]) == _match_key(plan["asset"])]
    if not matches:
        raise PublishError(
            "No ShotGrid asset matches the folder '%s' in %s."
            % (plan["asset"], film_config.get("shotgrid_project_name", project)))
    if len(matches) > 1:
        raise PublishError(
            "More than one ShotGrid asset matches '%s': %s"
            % (plan["asset"], ", ".join(a["code"] for a in matches)))
    return matches[0]


# ---------------------------------------------------------------------------
# Playblast (shotSub-style JPEG frames, encoded + uploaded by shotgridConnect)
# ---------------------------------------------------------------------------

def _model_panel():
    panel = cmds.getPanel(withFocus=True)
    if panel and cmds.getPanel(typeOf=panel) == "modelPanel":
        return panel
    visible = [p for p in (cmds.getPanel(visiblePanels=True) or [])
               if cmds.getPanel(typeOf=p) == "modelPanel"]
    return visible[0] if visible else None


def playblast_frames(plan, frame_count, objects=None, camera=None):
    """Playblast frame_count frames from the playback start (None = the
    whole playback range) into
    <scene's asset project>/images/publish/<asset>/<login>_<code>_v###/ on
    scratch. If objects are given, only they are shown (isolate select). If
    camera is given, the playblast looks through it.
    Returns (folder, files).

    The folder's name is the ShotGrid Version's name after the entity
    (Shed_e131988_env_v002, like the file on H). Without the login, version
    numbers restarting for a new login (scout -> e131988) found and reused
    the old person's Versions, replacing their movies (2026-10-28)."""
    version_name = "%s_v%03d" % (plan["code"], plan["version"])
    if plan.get("login"):
        version_name = "%s_%s" % (plan["login"], version_name)
    folder = os.path.join(plan["asset_project"], "images", "publish",
                          plan["asset"], version_name)
    if os.path.isdir(folder):
        shutil.rmtree(folder)       # leftovers from a failed attempt
    os.makedirs(folder)

    start = int(cmds.playbackOptions(query=True, minTime=True))
    if frame_count is None:
        end = int(cmds.playbackOptions(query=True, maxTime=True))
    else:
        end = start + max(1, frame_count) - 1
    width = cmds.getAttr("defaultResolution.width")
    height = cmds.getAttr("defaultResolution.height")
    panel = _model_panel() if (objects or camera) else None
    selection = cmds.ls(selection=True)
    previous_camera = None
    isolated = False
    try:
        if panel and camera:
            previous_camera = cmds.modelPanel(panel, query=True, camera=True)
            cmds.modelPanel(panel, edit=True, camera=camera)
        elif panel:
            cmds.select(objects, replace=True)
            cmds.isolateSelect(panel, state=True)
            isolated = True
            cmds.isolateSelect(panel, addSelected=True)
        # Nothing selected while playblasting, so the ShotGrid movie doesn't
        # show the green selection highlight. Put back afterwards.
        cmds.select(clear=True)
        cmds.playblast(
            format="image", compression="jpg", quality=90, percent=100,
            filename=os.path.join(folder, "%s_%s" % (plan["asset"], version_name)),
            startTime=start, endTime=end,
            framePadding=4, sequenceTime=False, clearCache=True, viewer=False,
            showOrnaments=False, offScreen=True, forceOverwrite=True,
            widthHeight=[width, height])
        files = sorted(glob.glob(os.path.join(folder, "*.jpg")))
        if not files:
            raise PublishError("The playblast didn't produce any frames.")
        try:
            burn_in(files, burn_in_text(plan, camera))
        except Exception as e:      # a movie without burn-ins beats no publish
            cmds.warning("Publish: burn-ins not drawn: %s" % e)
    except Exception:
        # e.g. cancelled half way: no frames left on scratch.
        remove_frames(folder, plan["asset_project"])
        raise
    finally:
        if previous_camera:
            cmds.modelPanel(panel, edit=True, camera=previous_camera)
        elif isolated:
            cmds.isolateSelect(panel, state=False)
        cmds.select(selection, replace=True) if selection else cmds.select(clear=True)
    # The movie's frames, for its ShotGrid Version (record_movie_frames).
    plan["movie_range"] = [start, start + len(files) - 1]
    return folder, files


# Burn-ins on publish movies (user, 2026-10-20: "published shotsubs are
# missing burn ins"). Same layout as shotSub's: frame rate top left, name
# top middle (here the shot or asset name),
# frame number top right, focal length bottom left, artist bottom right.

def burn_in_text(plan, camera=None):
    """{corner: text} for a publish's burn-ins. Frame numbers are per file.
    Top middle is the shot or asset name, not the file name (user,
    2026-10-28)."""
    name = plan.get("asset") or os.path.splitext(os.path.basename(plan.get("dest") or ""))[0]
    login = plan.get("login") or ""
    artist = artist_name(login) if login else ""
    focal = ""
    shapes = []
    if camera:
        shapes = cmds.listRelatives(camera, shapes=True, type="camera") or []
    if shapes:
        focal = "%.0fmm" % cmds.getAttr(shapes[0] + ".focalLength")
    return {"top_left": "%g fps" % _scene_fps(),
            "top_middle": name,
            "bottom_left": focal,
            "bottom_right": ("%s (%s)" % (artist, login)) if artist else login}


def burn_in(files, text):
    """Draw text (from burn_in_text) onto each JPEG, plus its frame number
    top right, white with a drop shadow, as shotSub does. Needs Qt's
    application (there in Maya; headless callers make one)."""
    from PySide6 import QtCore, QtGui
    if QtGui.QGuiApplication.instance() is None:
        raise RuntimeError("no Qt application (headless Maya)")
    for path in files:
        image = QtGui.QImage(path)
        if image.isNull():
            continue
        width, height = image.width(), image.height()
        margin = max(36, int(width * 0.04))
        band = max(34, int(height * 0.055))
        inset = max(28, int(height * 0.04))
        top, bottom = inset, height - inset - band
        frame = re.search(r"\.(\d+)\.jpg$", path, re.IGNORECASE)
        quarter, half = int(width * 0.25), int(width * 0.5)
        middle = QtCore.Qt.AlignVCenter
        left, centre, right = (int(QtCore.Qt.AlignLeft | middle), int(QtCore.Qt.AlignHCenter | middle),
                               int(QtCore.Qt.AlignRight | middle))
        blocks = [
            (QtCore.QRect(margin, top, quarter - margin, band), text.get("top_left"), left),
            (QtCore.QRect(quarter, top, half, band), text.get("top_middle"), centre),
            (QtCore.QRect(width - quarter, top, quarter - margin, band),
             frame.group(1) if frame else "", right),
            (QtCore.QRect(margin, bottom, quarter - margin, band), text.get("bottom_left"), left),
            # Doesn't clip: "Name (login)" is often wider than a quarter.
            (QtCore.QRect(width - quarter, bottom, quarter - margin, band),
             text.get("bottom_right"),
             int(QtCore.Qt.AlignRight | middle | QtCore.Qt.TextDontClip)),
        ]
        painter = QtGui.QPainter(image)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.TextAntialiasing, True)
        font = QtGui.QFont("Arial", max(12, int(height * 0.022)))
        font.setBold(True)
        painter.setFont(font)
        for rect, words, align in blocks:
            if not words:
                continue
            painter.setPen(QtGui.QColor(0, 0, 0, 180))
            painter.drawText(rect.translated(2, 2), align, words)
            painter.setPen(QtGui.QColor(255, 255, 255, 230))
            painter.drawText(rect, align, words)
        painter.end()
        image.save(path, "JPG", 95)


# ---------------------------------------------------------------------------
# One-click publish
# ---------------------------------------------------------------------------

def scene_audio(start_frame):
    """(audio file, offset in seconds) for the publish movie, or (None, 0.0).

    Lip sync needs sound in the review movie (spec §4 "Final publish movie
    for the edit"), so it works the way shotSub does: the sound shown on
    Maya's time slider, offset so it lines up with the first playblast
    frame. Without the time slider (headless, later a farm), a scene with
    exactly one sound node uses that one."""
    node = None
    if not cmds.about(batch=True):
        try:
            import maya.mel as mel
            slider = mel.eval("$tmpVar=$gPlayBackSlider")
            node = cmds.timeControl(slider, query=True, sound=True) if slider else None
        except Exception:
            node = None
    if not node:
        sounds = cmds.ls(type="audio") or []
        node = sounds[0] if len(sounds) == 1 else None
    if not node:
        return None, 0.0
    path = cmds.getAttr(node + ".filename") or ""
    if path and not os.path.isabs(path):
        path = cmds.workspace(expandName=path)
    if not os.path.isfile(path):
        return None, 0.0
    offset_frames = cmds.getAttr(node + ".offset")
    return path, (offset_frames - start_frame) / _scene_fps()


# ---------------------------------------------------------------------------
# Approval (spec §3c, rule 2026-10-23): approval blocks no publish; it only
# triggers caches. A final publish is an iterative publish plus the
# department's caches, made when the newest Version on the Final task is
# Approved. Final isn't a state the shot keeps (user, 2026-10-28: "once a
# final publish has occurred it's not an ongoing set state"): each publish
# makes a new Version, Pending Review, so the one after it is iterative
# again unless that Version is approved too.
# ---------------------------------------------------------------------------

APPROVED = "apr"


def approved_tasks(sg_entity):
    """{task name (lower case): that Task} for every Task on the Shot whose
    newest linked Version is Approved. Versions with no task (shotSub's)
    don't count."""
    sg = _shotgrid().get_connection()
    versions = sg.find("Version", [["entity", "is", {"type": sg_entity.get("type", "Shot"),
                                                     "id": sg_entity["id"]}],
                                   ["sg_task", "is_not", None]],
                       ["sg_task", "sg_task.Task.content", "sg_status_list"],
                       order=[{"field_name": "created_at", "direction": "desc"},
                              {"field_name": "id", "direction": "desc"}])
    found, seen = {}, set()
    for v in versions:              # newest first: only each task's newest counts
        task = v.get("sg_task")
        if not task or task["id"] in seen:
            continue
        seen.add(task["id"])
        name = (v.get("sg_task.Task.content") or "").strip().lower()
        if name and v.get("sg_status_list") == APPROVED:
            found[name] = task
    return found


def task_on(sg_entity, name):
    """The Task called name (any case) on a Shot/Asset, or None."""
    sg = _shotgrid().get_connection()
    for task in sg.find("Task", [["entity", "is", {"type": sg_entity.get("type", "Shot"),
                                                   "id": sg_entity["id"]}]], ["content"]):
        if (task["content"] or "").strip().lower() == name.lower():
            return {"type": "Task", "id": task["id"], "content": task["content"]}
    return None


def newest_approved(sg_entity, task):
    """True when the newest Version on task (a Task on sg_entity) is
    Approved: the publish going on that task is a Final publish (user,
    2026-10-28). Shots: caches; assets and Layout: no caches, but a green
    thumbnail border, and whatever Final triggers later."""
    if not task:
        return False
    return any(t["id"] == task["id"] for t in approved_tasks(sg_entity).values())


# Each asset department's publishes go on a Task of this name on the
# ShotGrid Asset (user, 2026-10-28: department Tasks, like the shots'
# Final task). desktopDev/asset_tasks.py makes them.
ASSET_TASKS = {"model": "Model", "rig": "Rig", "creature": "Creature",
               "lookDev": "LookDev", "env": "Environment"}
# A shot's Task for each department (the Animation Template's shot tasks;
# Animation's is Final, as Publish uses). shotSub sends to these too
# (user, 2026-12-01: "we just need to know which department the sub
# belongs too").
SHOT_TASKS = {"layout": "Layout", "anim": "Final", "lighting": "Lighting", "fx": "VFX"}


def department_task(kind, department):
    """The ShotGrid Task name a department's work goes on, for a "shot" or
    an "asset", or None when that department has none there."""
    return (SHOT_TASKS if kind == "shot" else ASSET_TASKS).get(department)


def link_version_to_task(plan, task):
    """Point the publish's ShotGrid Version at its Task. Best effort: the
    publish itself is already done."""
    version = plan.get("sg_version")
    if not (version and task):
        return
    try:
        _shotgrid().get_connection().update(
            "Version", version["id"], {"sg_task": {"type": "Task", "id": task["id"]}})
    except Exception as e:
        plan.setdefault("warnings", []).append(
            "The ShotGrid Version wasn't linked to the %s task: %s" % (task.get("content"), e))


def upload_with_audio(sg, plan, audio_path, audio_offset, *args, **kwargs):
    """upload_playblast with the sound added when there is one. An older
    installed shotgridConnect (before shotSub's audio support) doesn't take
    audio: publish without it and warn, rather than failing the upload."""
    if audio_path:
        import inspect
        params = inspect.signature(sg.upload_playblast).parameters
        if "audio_path" in params:
            kwargs.update(audio_path=audio_path, audio_offset_seconds=audio_offset)
        else:
            plan.setdefault("warnings", []).append(
                "The ShotGrid movie has no sound: this machine's shotgridConnect is "
                "older than shotSub's audio support. Reinstall mpToolSet to fix.")
    # The movie made for review (review_before_publish) is the one uploaded.
    import inspect
    if plan.get("movie_path") and "movie_path" in inspect.signature(sg.upload_playblast).parameters:
        kwargs["movie_path"] = plan["movie_path"]
    version = sg.upload_playblast(*args, **kwargs)
    if plan.get("movie_range"):
        problem = record_movie_frames(sg, version, *plan["movie_range"])
        if problem:
            plan.setdefault("warnings", []).append(problem)
    upload_bordered_thumbnail(sg, plan, version, args[0], args[1], kwargs.get("files"))
    return version


# A movie's frames on its ShotGrid Version (user, 2026-12-14: "We aim to
# have every shot start at 1001 but not every shot will"). An EDL only
# says which frames of a movie the edit uses (frames 74-139 of it); the
# movie's first frame turns that into the shot's own frames (1075-1140),
# which renderSub, Set Range and the caches then use (pipingHot's edit
# publish, sg_edit.place_cuts).
def record_movie_frames(sgc, version, first, last):
    """Put a movie's first/last frame on its Version. Best effort: returns
    an error text or None."""
    if not (version and version.get("id")) or first is None or last is None:
        return None
    try:
        sg = sgc.get_connection() if hasattr(sgc, "get_connection") else sgc
        sg.update("Version", version["id"], movie_frame_fields(first, last))
    except Exception as e:      # noqa: BLE001 (the publish doesn't depend on it)
        return "The movie's frame range wasn't recorded on ShotGrid: %s" % e
    return None


def movie_frame_fields(first, last):
    first, last = int(first), int(last)
    return {"sg_first_frame": first, "sg_last_frame": last,
            "frame_count": last - first + 1, "frame_range": "%d-%d" % (first, last)}


# Publish thumbnail borders (user, 2026-10-28): a pipe publish's ShotGrid
# thumbnail gets a dark blue border when it's iterative and a bright green
# one when it's Final, so they stand out from plain shotSub Versions (no
# border). Only the thumbnail: the movie stays as it is (2026-12-13: a
# bordered movie would end up in the edits).
#
# ShotGrid replaces the thumbnail with a frame of the movie once it has
# processed it, about 40 s after the upload (event log, 2026-12-13: no
# border had ever stayed). So a background worker waits for that, then
# puts the bordered one back; nothing changes the thumbnail after it.
BORDER_ITERATIVE = (25, 45, 120)
BORDER_FINAL = (40, 230, 70)
MOVIE_WAIT_S = 600          # give up waiting for ShotGrid's movie after this
MOVIE_POLL_S = 5


def wait_for_movie(sg, version_id, wait=MOVIE_WAIT_S, step=MOVIE_POLL_S, sleep=time.sleep):
    """Wait until ShotGrid has processed the Version's movie (its status
    is no longer 0, "processing": 1 is done, below 0 failed). True when it
    has, or there's no movie or no telling; False if it took longer than
    wait seconds. A status not set yet gets 30 s to appear."""
    started = time.time()
    while True:
        try:
            v = sg.find_one("Version", [["id", "is", version_id]],
                            ["sg_uploaded_movie", "sg_uploaded_movie_transcoding_status"])
        except Exception:       # noqa: BLE001 (can't tell: don't wait)
            return True
        status = (v or {}).get("sg_uploaded_movie_transcoding_status")
        if not (v and v.get("sg_uploaded_movie")) or status not in (0, None) \
                or (status is None and time.time() - started >= 30):
            return True
        if time.time() - started >= wait:
            return False
        sleep(step)


def bordered_thumbnail(path, final):
    """A copy of the JPEG at path with a blue (iterative) or green (final)
    border, in a new temp folder. Returns the copy's path."""
    from PySide6 import QtGui
    image = QtGui.QImage(path)
    if image.isNull():
        raise RuntimeError("couldn't read %s" % path)
    width, height = image.width(), image.height()
    edge = max(8, int(min(width, height) * 0.05))
    colour = QtGui.QColor(*(BORDER_FINAL if final else BORDER_ITERATIVE))
    painter = QtGui.QPainter(image)
    for x, y, w, h in ((0, 0, width, edge), (0, height - edge, width, edge),
                       (0, 0, edge, height), (width - edge, 0, edge, height)):
        painter.fillRect(x, y, w, h, colour)
    painter.end()
    out = os.path.join(tempfile.mkdtemp(prefix="pipeThumb_"), os.path.basename(path))
    if not image.save(out, "JPG", 95):
        raise RuntimeError("couldn't write %s" % out)
    return out


def upload_bordered_thumbnail(sgc, plan, version, entity_type, entity_id, files):
    """Replace the thumbnail upload_playblast just set (its middle frame, on
    the Version and its Shot/Asset) with the same frame bordered. In a
    background worker it first waits for ShotGrid to process the movie,
    which would otherwise put its own thumbnail back over the border
    (wait_for_movie); in Maya it doesn't wait. Publishes without
    plan['final'] (shotSub never has one) are left alone; a failure is a
    warning, never a failed publish."""
    if "final" not in plan or not (version and files):
        return
    try:
        thumb = bordered_thumbnail(files[len(files) // 2], plan["final"])
        try:
            sg = sgc.get_connection()
            if handoff.in_worker() and not wait_for_movie(sg, version["id"]):
                plan.setdefault("warnings", []).append(
                    "ShotGrid hadn't finished the movie after %d minutes, so it may still "
                    "replace the bordered thumbnail." % (MOVIE_WAIT_S // 60))
            sg.upload_thumbnail("Version", version["id"], thumb)
            sg.upload_thumbnail(entity_type, entity_id, thumb)
        finally:
            shutil.rmtree(os.path.dirname(thumb), ignore_errors=True)
    except Exception as e:
        plan.setdefault("warnings", []).append(
            "The ShotGrid thumbnail has no %s border: %s"
            % ("Final (green)" if plan["final"] else "iterative (blue)", e))


def review_before_publish(plan, review, project, audio_path=None, audio_offset=0.0):
    """Make the movie straight after the playblast, before anything is
    written, and let the student watch it: review(movie_path or None, plan)
    returns True to publish. On cancel the frames are removed and
    PublishCancelled is raised. review=None (headless) skips the question;
    the movie is still made here and uploaded as it is."""
    plan["movie_path"] = None
    rvio = find_rvio()
    encode = getattr(_shotgrid(), "_encode_to_mp4", None)
    if rvio and encode:
        import inspect
        kwargs = {}
        if audio_path and "audio_path" in inspect.signature(encode).parameters:
            kwargs = dict(audio_path=audio_path, audio_offset_seconds=audio_offset)
        plan["movie_path"] = encode(plan["frames_folder"], _scene_fps(), rvio, **kwargs)
    if review and not review(plan["movie_path"], plan):
        remove_frames(plan["frames_folder"], project)
        raise PublishCancelled("Cancelled after watching the movie: nothing was published.")


def find_rv():
    """RV itself (to watch a movie), next to rvio. "" if not found."""
    rvio = find_rvio()
    if not rvio:
        return ""
    folder = os.path.dirname(rvio)
    for name in ("rv.exe", "rv", "RV"):
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate):
            return candidate
    return ""


def publish(scene_path, h_root, scratch_root, code, frame_count=2, notes="",
            objects=None, target=None, review=None, outputs=None, label=""):
    """Playblast -> watch the movie -> H drive -> ShotGrid Version on the Asset.

    objects: publish only these (exported); empty/None = the whole scene
    file. target: (asset_type, asset) to publish to a different asset than
    the scene's own folder. review: see review_before_publish. outputs:
    formats for other software (publishTool_outputs.FORMAT_KEYS), Modeling
    publishes only (environments included).

    Anything that can fail cleanly (ShotGrid lookup, playblast) happens
    before the H-drive write. Returns the plan dict plus 'sg_asset',
    'sg_version' and 'sg_error' (set if only the ShotGrid upload failed,
    after the H-drive write succeeded)."""
    h_root = resolve_root(h_root)
    check_script_nodes()
    check_namespace_clashes()
    environment = None
    if code == ENV_CODE:
        # From a shot's layout scene or an asset scene, to an environment
        # asset, by its sets (spec §4c).
        import publishTool_env as env
        import publishTool_textures as tex
        plan = env.plan_environment(scene_path, h_root, scratch_root, target)
        environment = env.check_environment(h_root, plan["film"])
        plan.setdefault("warnings", []).extend(environment["warnings"])
        # A missing picture stops the publish here, before anything is made.
        tex.collect(environment[env.LANDSCAPE] + environment[env.BUILDINGS]
                    + environment[env.SKY], image_planes=True)
    else:
        plan = plan_publish(scene_path, h_root, scratch_root, code, target=target)
    plan["objects"] = list(objects or [])
    import publishTool_outputs as out
    plan["outputs"] = [k for k in (outputs or []) if k in out.FORMAT_KEYS] \
        if code in (MODEL_CODE, ENV_CODE) else []
    out.check(plan["outputs"])      # an exporter that won't load stops it here
    face_fill = (None, [])
    textures, dna = [], []
    if code == MODEL_CODE:
        check_not_a_rig(plan["objects"])
        # The model's textures travel with it, found through its shaders
        # like the rig's (user, 2026-10-28); a missing one stops the
        # publish here. No textures is fine.
        import publishTool_textures as tex
        textures = tex.collect(_model_roots(plan["objects"]))
    if code == RIG_CODE:
        # Checked before anything is made or uploaded.
        import publishTool_textures as tex
        check_rig_selection(plan["objects"])
        plan["cache_set"] = check_cache_set(plan["objects"])
        plan["control_sets"] = check_control_sets(plan["objects"], plan.get("asset_type"))
        plan["set_uuids"] = cmds.ls([plan["cache_set"]] + plan["control_sets"]["sets"], uuid=True)
        face_fill = (plan["control_sets"]["face"], plan["control_sets"]["metahuman_missing"])
        # The rig's textures and MetaHuman DNA travel with it (spec §4
        # "Texture workflow through rigging"); a missing one stops the
        # publish here.
        textures = tex.collect(plan["objects"])
        dna = tex.collect_dna()
    plan["sg_asset"] = find_shotgrid_asset(plan, h_root)
    check_rv()
    shown = plan["objects"]
    if environment:
        shown = environment[env.LANDSCAPE] + environment[env.BUILDINGS] + environment[env.SKY]
    plan["frames_folder"], files = playblast_frames(plan, frame_count, shown)
    plan["audio"], audio_offset = scene_audio(int(cmds.playbackOptions(query=True, minTime=True)))
    review_before_publish(plan, review, plan["asset_project"], plan["audio"], audio_offset)

    plan["namespaces_removed"] = []
    try:
        # Made on scratch, then sent to H (PIPE_RULES rule 14).
        with Staged(plan, h_root, scratch_root, last=[plan["dest"]]):
            if environment:
                env.export_environment_to_h_drive(plan, scene_path, environment,
                                                  plan.setdefault("warnings", []))
            elif code == MODEL_CODE:
                # Always a clean copy in its pipe group (spec §4 item 6a).
                export_model_to_h_drive(plan["objects"], plan, scene_path, textures)
            elif code == RIG_CODE:
                # Always exported: in its pipe group, with textures and DNA.
                export_rig_to_h_drive(plan["objects"], plan, scene_path, textures, dna,
                                      face_fill)
            elif plan["objects"] or namespaced_nodes() or unused_shading_nodes():
                # Selected objects, or a whole scene that needs its namespaces
                # or unassigned shaders taken off: export. A clean whole scene
                # is copied as it is.
                export_to_h_drive(plan["objects"], plan)
            else:
                copy_to_h_drive(scene_path, plan)
    except Exception:
        # Nothing was published, so this attempt's frames are no use:
        # don't leave them on scratch.
        remove_frames(plan["frames_folder"], plan["asset_project"])
        raise
    if plan["namespaces_removed"]:
        plan.setdefault("warnings", []).append(
            "Namespace %s taken off in the published file (your scene is unchanged)."
            % ", ".join("'%s:'" % n for n in plan["namespaces_removed"]))
    if plan.get("unused_shading_left_out"):
        plan.setdefault("warnings", []).append(
            "Unused shaders / unknown plug-in nodes left out of the published file "
            "(your scene is unchanged): %d" % len(plan["unused_shading_left_out"]))
    left_out = plan.get("left_out") or {}
    if left_out.get("hidden"):
        plan.setdefault("warnings", []).append(
            "Hidden objects left out of the published file (your scene is unchanged): %s"
            % ", ".join(left_out["hidden"]))
    if left_out.get("empty"):
        plan.setdefault("warnings", []).append(
            "Empty groups left out: %s" % ", ".join(left_out["empty"]))
    if left_out.get("unknown"):
        plan.setdefault("warnings", []).append(
            "%d unknown plug-in node(s) left out (old editor/renderer data, not part "
            "of the model)." % left_out["unknown"])
    if left_out.get("requires"):
        plan.setdefault("warnings", []).append(
            "The published file no longer asks for plug-ins that aren't installed: %s"
            % ", ".join(left_out["requires"]))

    what = ("%d object(s): %s" % (len(plan["objects"]), ", ".join(plan["objects"]))
            if plan["objects"] else "whole scene")
    note = "Published %s v%03d to the H drive:\n%s\n(from %s, %s)" % (
        code, plan["version"], plan["dest"], os.path.basename(scene_path), what)
    if plan.get("textures"):
        note += "\nTextures: %d file(s), MetaHuman DNA: %d, in %s" % (
            plan["textures"]["files"], plan["textures"].get("dna", 0), plan["textures"]["folder"])
    if plan.get("face_gui_not_renderable"):
        note += "\nMetaHuman face board: %d mesh(es) set not to render (published file only)" % (
            plan["face_gui_not_renderable"])
    if plan.get("look"):
        note += "\nLook (for animation caches): %d shading group(s), %s" % (
            plan["look"]["shading_groups"], os.path.basename(plan["look"]["file"]))
    if plan.get("outputs_written"):
        note += "\nFor other software: %s, in %s" % (
            ", ".join(os.path.basename(p) for p in plan["outputs_written"]),
            out.folder_of(plan["dest"]))
    if code in (MODEL_CODE, ENV_CODE):
        # The asset remembers its formats for next time (user, 2026-10-30).
        try:
            out.remember(h_root, plan["film"], plan["asset_type"], plan["asset"],
                         plan["outputs"])
        except Exception as e:
            plan.setdefault("warnings", []).append(
                "Couldn't save this asset's output formats for next time: %s" % e)
    if notes.strip():
        # The student's own words first, the file details underneath.
        note = notes.strip() + "\n\n---\n" + note
    plan["sg_version"] = plan["sg_error"] = None
    rvio = find_rvio()
    plan["movie_warning"] = None if rvio else (
        "RV's rvio wasn't found on this machine, so ShotGrid got a thumbnail "
        "but no playable movie.")
    # The department's Task on the Asset; Final when its newest Version is
    # Approved (user, 2026-10-28). No Task yet: iterative, Version unlinked.
    plan["sg_task"], plan["final"] = None, False
    try:
        plan["sg_task"] = task_on(plan["sg_asset"], ASSET_TASKS.get(code, code))
        plan["final"] = newest_approved(plan["sg_asset"], plan["sg_task"])
    except Exception as e:
        plan.setdefault("warnings", []).append(
            "Couldn't check ShotGrid for a Final approval (published as iterative): %s" % e)
    # To H, then the ShotGrid Version: in the background from the Publish
    # window (handoff), here otherwise.
    return handoff.finish(plan, {
        "label": label, "entity_type": "Asset", "entity_id": plan["sg_asset"]["id"],
        "files": files, "notes": note, "fps": _scene_fps(), "audio_offset": audio_offset,
        "rvio": rvio, "project": plan["asset_project"],
        "task_warning": "The ShotGrid Asset has no %s task, so this publish can't be "
                        "approved for Final yet (staff: run desktopDev/asset_tasks.py)."
                        % ASSET_TASKS.get(code, code)})


def check_rv():
    """Refuse to publish while RV can't make movies (e.g. not signed in to
    ShotGrid): caught before the playblast and any H-drive write, so the
    student signs in and publishes again instead of ShotGrid silently
    getting a thumbnail only. No RV at all stays a warning, as before."""
    rvio = find_rvio()
    sgc = _shotgrid()
    if rvio and hasattr(sgc, "check_rvio"):
        problem = sgc.check_rvio(rvio)
        if problem:
            raise PublishError(problem)


def note_no_movie(plan):
    """If ShotGrid got no movie, say why in plan['movie_warning'] and
    return True."""
    problem = (plan.get("sg_version") or {}).get("movie_problem")
    if problem:
        plan["movie_warning"] = ("ShotGrid got a thumbnail only, no movie. %s\n"
                                 "The frames are kept in %s." % (problem, plan["frames_folder"]))
    return bool(problem)


def remove_frames(frames_folder, asset_project):
    """Delete a publish's local frames folder, then any parent folders it
    leaves empty, up to (not including) the asset project's images folder."""
    shutil.rmtree(frames_folder, ignore_errors=True)
    stop = os.path.normcase(os.path.join(asset_project, "images"))
    parent = os.path.dirname(frames_folder)
    while os.path.normcase(parent).startswith(stop + os.sep) and not os.listdir(parent):
        os.rmdir(parent)
        parent = os.path.dirname(parent)


def find_rvio():
    """RV's rvio, which shotgridConnect needs to encode the movie (it never
    looks for it itself). Same search order as shotSub's
    find_rv_executable(): SHOTSUB_RV_HOME, PATH, the Windows registry, then
    the usual install folders; newest RV wins. "" if not found."""
    exe = "rvio.exe" if os.name == "nt" else "rvio"
    env_home = os.environ.get("SHOTSUB_RV_HOME")
    if env_home:
        for candidate in (os.path.join(env_home, exe), os.path.join(env_home, "bin", exe)):
            if os.path.isfile(candidate):
                return candidate
    found = shutil.which("rvio")
    if found:
        return found

    candidates = []
    for install_root in _rv_install_roots_from_registry():
        for candidate in (os.path.join(install_root, exe),
                          os.path.join(install_root, "bin", exe)):
            if os.path.isfile(candidate):
                candidates.append(candidate)
    for pattern in (r"C:\Program Files\Autodesk\RV-*\bin\rvio.exe",
                    r"C:\Program Files\Shotgun\RV-*\bin\rvio.exe",
                    r"C:\Program Files\ShotGrid\RV-*\bin\rvio.exe",
                    "/Applications/RV*.app/Contents/MacOS/rvio",
                    "/Applications/Autodesk/RV-*.app/Contents/MacOS/rvio"):
        candidates.extend(glob.glob(pattern))
    if not candidates:
        return ""

    def version_key(path):
        m = re.search(r"RV-([\d.]+)", path)
        return tuple(int(p) for p in m.group(1).split(".") if p) if m else (0,)
    return sorted(candidates, key=version_key)[-1]


def _rv_install_roots_from_registry():
    try:
        import winreg
    except ImportError:
        return []
    roots = []
    for hive, key_path in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
        try:
            key = winreg.OpenKey(hive, key_path)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                sub = winreg.OpenKey(key, winreg.EnumKey(key, i))
                name = winreg.QueryValueEx(sub, "DisplayName")[0]
                if re.search(r"\bRV\b|Shotgun|ShotGrid|Flow Production Tracking", name, re.I):
                    location = winreg.QueryValueEx(sub, "InstallLocation")[0]
                    if location:
                        roots.append(location)
            except OSError:
                continue
    return roots


def _scene_fps():
    rates = {"film": 24, "pal": 25, "ntsc": 30, "game": 15,
             "show": 48, "palf": 50, "ntscf": 60}
    unit = cmds.currentUnit(query=True, time=True)
    if unit in rates:
        return rates[unit]
    m = re.match(r"^([\d.]+)fps$", unit)
    return float(m.group(1)) if m else 24
