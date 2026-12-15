"""
H drive sync — first piece of the staff desktop tool (Class Project Setup
Tool, tech notes §14). Plain Python 3, no Maya: runs on Windows and macOS.

DECIDED 2026-10-19 (pipeDev/projectSwitcher_brief.md): staff create assets
and shots in ShotGrid as normal; when the desktop tool is opened it sees
what's in ShotGrid without a folder on the H drive and builds those
folders. It ONLY ADDS: an existing asset/shot folder is never written over
(overwriting is the user's call only, to be designed later).

    Shot   EAP_010_010 (Sequence EAP_010)  -> <H>/<FILM>/maya/sequences/EAP_010/EAP_010_010/
    Asset  scoutsHouse_landscape (Environment)
                                           -> <H>/<FILM>/maya/assets/environment/scoutsHouseLandscape/

Each new folder gets the same Maya project layout as the film's existing
assets/shots (folders + workspace.mel, no files), copied from one of them.

It also builds the show's Studio Library folders (spec §4b, DECIDED
2026-10-21): every character gets keyframe/mocap x face/body x
pose/motion folders, show-wide and in every shot, because any character
can turn up in any shot.

    <H>/<FILM>/maya/studioLibrary/show/scout/keyframe/face/pose/
    <H>/<FILM>/maya/studioLibrary/sequences/EAP_010/EAP_010_010/scout/mocap/body/motion/

And every asset's and shot's folder in every other software folder
(spec §3f: Substance Painter DECIDED 2026-11-19, every software
2026-11-30), mirroring maya/assets and maya/sequences, plus each software's
fixed folders (assets/<type>/, sequences/, and cuts/edl/shotgridMovs for
the edit software). They stay empty on the H drive: they're there so the
Project Tool's Update Scratch copies them down. Only Maya gets Maya
projects.

    <H>/<FILM>/substancePainter/assets/environment/hillShed/
    <H>/<FILM>/houdini/sequences/SEQ010/SEQ010_120/

Run (dry run first; --apply to build):
    python h_sync.py --h-root "G:/H" --film NWF_SHF
    python h_sync.py --h-root "/Volumes/T7/H" --film NWF_SHF --apply

Needs: Python 3.7+ and shotgun_api3 (ships with mpToolSet; on its own:
pip install git+https://github.com/shotgunsoftware/python-api.git).
ShotGrid credentials: a JSON file with site_url, script_name, api_key (see
find_config()). Never printed.
"""

import os
import re
import sys
import json
import shutil
import argparse

WORKSPACE = "workspace.mel"
FILM_CONFIG = "pipeline.json"
# The Maya project every new asset and shot gets when the film has none
# on H yet to copy (a new film): Maya's own default project, made once with
# sp_createAndSetDefaultProject (File > Project Window > New) and kept
# here, so the desktop tool never needs Maya (2026-12-02). Shots and assets
# share it; their scenes\<department>\ folders are added as WORK_FOLDERS /
# SHOT_WORK_FOLDERS.
BUILTIN_TEMPLATE = "<built-in Maya project>"
TEMPLATE_WORKSPACE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "mayaProjectTemplate", WORKSPACE)
TEMPLATE_FOLDERS = (
    "assets", "autosave", "cache", "cache/nCache", "cache/nCache/fluid", "cache/particles",
    "clips", "data", "images", "movies", "renderData", "renderData/depth", "renderData/fur",
    "renderData/fur/furAttrMap", "renderData/fur/furEqualMap", "renderData/fur/furFiles",
    "renderData/fur/furImages", "renderData/fur/furShadowMap", "renderData/iprImages",
    "renderData/shaders", "sceneAssembly", "scenes", "scenes/edits", "scripts", "sound",
    "sourceimages", "sourceimages/3dPaintTextures", "Time Editor", "Time Editor/Clip Exports")
# Project folder names: <CODE>_<TYPE> (spec §3f). A project is a class, a
# film or a major project (user 2026-12-02), picked first in New project.
# {code: (label, ShotGrid Project.sg_type)}; GSF (group short film) is
# still read in old names but no longer offered. MP as on the Maya shelves
# (was MAJ); WIL, PHD and RSH added 2026-12-07 (user: "WIL (rmit's student
# progrman interfacing with real world clients) PHD (for a PHD research
# project) RSH (any research project)").
PROJECT_TYPES = {"CLA": ("Class", "Class"), "SHF": ("Film", "Film"),
                 "MP": ("Major project", "Major Project"),
                 "WIL": ("WIL (client project)", "WIL"),
                 "PHD": ("PhD research", "PhD Research"),
                 "RSH": ("Research", "Research")}
FILM_TYPES = dict((code, label.lower()) for code, (label, _) in PROJECT_TYPES.items())
OLD_TYPES = {"GSF": "group short film"}


# What a project is made in (user 2026-12-02), set on pipingHot's first tab.
MEDIUMS = ("Stop-motion", "2D", "3D", "AI", "Mashup")


def film_medium(h_root, film):
    """The project's medium from its pipeline.json, or '' if not set."""
    try:
        with open(os.path.join(h_root, film, FILM_CONFIG), "r") as f:
            medium = json.load(f).get("medium") or ""
    except (OSError, ValueError):
        return ""
    return medium if medium in MEDIUMS else ""


def set_medium(h_root, film, medium):
    """The project's medium into its pipeline.json (its other settings kept)."""
    if medium and medium not in MEDIUMS:
        raise ValueError("The medium should be one of %s." % ", ".join(MEDIUMS))
    path = os.path.join(h_root, film, FILM_CONFIG)
    with open(path, "r") as f:
        config = json.load(f)
    if (config.get("medium") or "") == (medium or ""):
        return None
    if medium:
        config["medium"] = medium
    else:
        config.pop("medium", None)
    with open(path, "w") as f:
        json.dump(config, f, indent=2)
        f.write("\n")
    return path


def project_type(film):
    """'Class' / 'Film' / 'Major project' from a project folder's name, or ''."""
    code = film.rsplit("_", 1)[-1].upper() if "_" in film else ""
    if code in PROJECT_TYPES:
        return PROJECT_TYPES[code][0]
    return OLD_TYPES.get(code, "").capitalize()
CONFIG_NAMES = ("mpPipe_desktop.json", "shotSub_config.json")
# Shots that are cut references, not worked on (none get tasks either,
# shotgridTemplate_requirements.md): no folder.
REFERENCE_SHOT = re.compile(r"FULL_CUT$", re.IGNORECASE)
# A shot taken out of the film on ShotGrid (status Omit: a student off the
# class, or by staff): no folder is made; one it already has stays.
OMITTED = "omt"
# ShotGrid asset types that have a folder under maya/assets (spec §3f).
# Graphic (boards, guides) has no home yet.
NO_FOLDER_TYPES = ("Graphic",)
# The show's Studio Library (spec §4b): <maya>/studioLibrary/{show,
# sequences/<SEQ>/<SHOT>}/<character>/<kind>/<part>/<item>.
LIBRARY = "studioLibrary"
LIBRARY_TYPE = "Character"
LIBRARY_KINDS = ("keyframe", "mocap")
LIBRARY_PARTS = ("face", "body")
LIBRARY_ITEMS = ("pose", "motion")
# Every asset's scenes\model\, scenes\rig\ and scenes\lookDev\ working
# folders (each holds a folder per person), new and existing assets alike
# (user, 2026-10-28). Same as publishTool_api.WORK_FOLDERS (this script
# runs without Maya).
WORK_FOLDERS = ("model", "rig", "lookDev")
# And every shot's scenes\layout\, anim\, fx\ and lighting\ (user, 2026-10-28).
# Same as publishTool_api.SHOT_WORK_FOLDERS.
SHOT_WORK_FOLDERS = ("layout", "anim", "fx", "lighting")
# Every software folder gets the same big picture as maya: <film>/<app>/
# assets/<type>/<asset>/ and sequences/<SEQ>/<SHOT>/ for every asset and shot
# with a Maya folder (user, 2026-11-30: "we need the assets sequences folder
# structure in ever folder not just maya ... the same big picture structure
# for every piece of software"; spec §3f). Only Maya makes Maya projects; the
# others' folders stay empty, their contents up to each software. The
# approved reference is the clean NWF_SHF skeleton made 2026-11-30.
SUBSTANCE = "substancePainter"
APPS = ("afterEffects", "blender", "davinciResolve", "dragonframe", "houdini", "photoshop",
        "premiere", "substancePainter", "toonBoom", "tvPaint", "unreal")
# Asset type folders every software has, even before an asset of that type.
ASSET_TYPES = ("character", "environment", "prop", "vehicle")
# Folders some software has beside assets/ and sequences/ (spec §3f).
APP_EXTRAS = {"davinciResolve": ("cuts", "edl", "shotgridMovs"),
              "premiere": ("cuts", "edl", "shotgridMovs")}


def film_skeleton(h_root, film):
    """The film's fixed folders in every software folder (and maya's
    assets/<type>/, sequences/): those that don't exist yet."""
    want = [os.path.join(h_root, film, "maya", "assets", t) for t in ASSET_TYPES]
    want.append(os.path.join(h_root, film, "maya", "sequences"))
    for app in APPS:
        want += [os.path.join(h_root, film, app, "assets", t) for t in ASSET_TYPES]
        want.append(os.path.join(h_root, film, app, "sequences"))
        want += [os.path.join(h_root, film, app, x) for x in APP_EXTRAS.get(app, ())]
    return [f for f in want if not os.path.isdir(f)]


# ---------------------------------------------------------------------------
# Names: ShotGrid code -> folder name (spec §3f)
# ---------------------------------------------------------------------------

def asset_folder_name(code):
    """camelCase folder name for a ShotGrid asset code, as the NWF folders
    were made: "Scout's House" -> scoutsHouse, "AT-KS" -> ATKS,
    "bakedBeans_Can" -> bakedBeansCan, "scoutsHouse_landscape" ->
    scoutsHouseLandscape. Words split on spaces, _ and -; other punctuation
    dropped; the first word keeps its case if it's all capitals, otherwise
    starts lower case; later words start with a capital."""
    words = [re.sub(r"[^A-Za-z0-9]", "", w) for w in re.split(r"[\s_\-]+", code.strip())]
    words = [w for w in words if w]
    if not words:
        return ""
    first = words[0] if words[0].isupper() else words[0][0].lower() + words[0][1:]
    return first + "".join(w[0].upper() + w[1:] for w in words[1:])


def type_folder_name(asset_type):
    return re.sub(r"[^A-Za-z0-9]", "", asset_type or "").lower()


# ---------------------------------------------------------------------------
# ShotGrid
# ---------------------------------------------------------------------------

def find_config(explicit=None):
    """The credentials file: --config, else mpPipe_desktop.json next to this
    script or in ~/.mpPipe/, else Maya's shotSub_config.json (Windows/macOS
    prefs) for staff machines that already have shotSub set up."""
    candidates = [explicit] if explicit else []
    here = os.path.dirname(os.path.abspath(__file__))
    home = os.path.expanduser("~")
    candidates += [os.path.join(here, CONFIG_NAMES[0]),
                   os.path.join(home, ".mpPipe", CONFIG_NAMES[0])]
    for maya_dir in (os.path.join(home, "Documents", "maya"),                      # Windows
                     os.path.join(home, "Library", "Preferences", "Autodesk", "maya")):  # macOS
        # Newest Maya first: Maya 2027 only from 2026-11-23, and older
        # versions' prefs can still point at the old ShotGrid site.
        for version in ("2027", "2026", "2025"):
            candidates.append(os.path.join(maya_dir, version, "prefs", CONFIG_NAMES[1]))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    raise SystemExit("No ShotGrid settings file found. Put %s (site_url, script_name, "
                     "api_key) next to h_sync.py or in ~/.mpPipe/." % CONFIG_NAMES[0])


def _find_shotgun_api3():
    """Make shotgun_api3 importable: a copy next to this script, else the
    one mpToolSet installs into Maya's scripts folder (Windows / macOS)."""
    home = os.path.expanduser("~")
    for folder in (os.path.dirname(os.path.abspath(__file__)),
                   os.path.join(home, "Documents", "maya", "scripts"),
                   os.path.join(home, "Library", "Preferences", "Autodesk", "maya", "scripts")):
        if os.path.isdir(os.path.join(folder, "shotgun_api3")) and folder not in sys.path:
            sys.path.append(folder)


def connect(config_path=None):
    _find_shotgun_api3()
    try:
        import shotgun_api3
    except ImportError:
        raise SystemExit("shotgun_api3 isn't available. Put the shotgun_api3 folder next to "
                         "h_sync.py, or pip install it (see the top of this file).")
    with open(find_config(config_path), "r") as f:
        config = json.load(f)
    return shotgun_api3.Shotgun(config["site_url"], script_name=config["script_name"],
                                api_key=config["api_key"])


def shotgrid_contents(sg, project_id):
    """What ShotGrid says the film has: (shots, assets), as lists of dicts
    with "code" and "sequence" / "type"."""
    project = {"type": "Project", "id": project_id}
    shots = sg.find("Shot", [["project", "is", project]], ["code", "sg_sequence", "sg_status_list"])
    assets = sg.find("Asset", [["project", "is", project]], ["code", "sg_asset_type"])
    return ([{"code": s["code"], "sequence": (s.get("sg_sequence") or {}).get("name"),
              "omitted": s.get("sg_status_list") == OMITTED} for s in shots],
            [{"code": a["code"], "type": a.get("sg_asset_type")} for a in assets])


# ---------------------------------------------------------------------------
# The plan: what to build, what to leave
# ---------------------------------------------------------------------------

def _key(path):
    """Compare paths ignoring case and slash style. os.path.normcase only
    does that on Windows; macOS drives (APFS, SMB shares) are usually
    case-insensitive too, so do it explicitly."""
    return os.path.normpath(path).replace("\\", "/").lower()


def film_project_id(h_root, film):
    path = os.path.join(h_root, film, FILM_CONFIG)
    with open(path, "r") as f:
        return json.load(f)["shotgrid_project_id"]


def _built(h_root, film):
    """True if the film has anything on H beyond its pipeline.json (and
    pipingHot's own folder: a thumbnail doesn't make a project built)."""
    try:
        return any(n not in (FILM_CONFIG, PIPINGHOT_DIR)
                   for n in os.listdir(os.path.join(h_root, film)))
    except OSError:
        return False


# The project's thumbnail (dropped on the Project tab; user 2026-12-02): every
# one kept on H, numbered (add only), and the newest sent to ShotGrid.
PIPINGHOT_DIR = "_pipingHot"
THUMBNAIL_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp")


def thumbnail_dir(h_root, film):
    return os.path.join(h_root, film, PIPINGHOT_DIR, "thumbnails")


CLEARED = ".cleared"     # a numbered marker: the thumbnail was cleared (H is add only)


def _newest_thumbnail_file(h_root, film):
    folder = thumbnail_dir(h_root, film)
    try:
        found = [n for n in os.listdir(folder) if re.search(r"_v(\d+)\.\w+$", n)]
    except OSError:
        return None
    if not found:
        return None
    newest = max(found, key=lambda n: int(re.search(r"_v(\d+)\.\w+$", n).group(1)))
    return os.path.join(folder, newest)


def latest_thumbnail(h_root, film):
    """The project's thumbnail on H (the newest image), or None if it has
    none or the newest entry is a 'cleared' marker."""
    newest = _newest_thumbnail_file(h_root, film)
    return None if not newest or newest.endswith(CLEARED) else newest


def clear_thumbnail(h_root, film):
    """Mark the thumbnail cleared on H: adds <film>_thumbnail_v###.cleared
    (the images stay; nothing on H is deleted). None if there was none."""
    if not latest_thumbnail(h_root, film):
        return None
    newest = _newest_thumbnail_file(h_root, film)
    n = int(re.search(r"_v(\d+)\.\w+$", newest).group(1)) + 1
    path = os.path.join(thumbnail_dir(h_root, film), "%s_thumbnail_v%03d%s" % (film, n, CLEARED))
    with open(path, "w") as f:
        f.write("Thumbnail cleared in pipingHot.\n")
    return path


def save_thumbnail(h_root, film, source):
    """A copy of source on H as <film>_thumbnail_v###.<ext> (never replacing
    one). Returns its path."""
    ext = os.path.splitext(source)[1].lower()
    if ext not in THUMBNAIL_TYPES:
        raise RuntimeError("%s isn't an image (%s)." % (os.path.basename(source),
                                                         ", ".join(THUMBNAIL_TYPES)))
    folder = thumbnail_dir(h_root, film)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    newest = _newest_thumbnail_file(h_root, film)       # a 'cleared' marker counts
    n = int(re.search(r"_v(\d+)\.\w+$", newest).group(1)) + 1 if newest else 1
    path = os.path.join(folder, "%s_thumbnail_v%03d%s" % (film, n, ext))
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, "%s_thumbnail_v%03d%s" % (film, n, ext))
    shutil.copyfile(source, path)
    return path


def borrowed_from(h_root, film):
    """The films whose ShotGrid project this film is only borrowing, or [].
    A film never shows or builds another film's shots and assets (user
    2026-12-02: NUL_SHF showed NWF's). Of films sharing a project, the
    built ones own it; one with nothing on H but its pipeline.json borrows."""
    try:
        project_id = film_project_id(h_root, film)
    except (OSError, ValueError, KeyError):
        return []
    sharers = [f for f in films_by_project(h_root).get(project_id, []) if f != film]
    return [] if not sharers or _built(h_root, film) else sharers


def own_project_id(h_root, film):
    """film_project_id, refusing a project the film borrows from another."""
    others = borrowed_from(h_root, film)
    if others:
        raise RuntimeError(
            "%s is linked to %s's ShotGrid project, so it shows nothing until it has its own. "
            "On the Create tab, type its code and pick New ShotGrid project "
            "(it relinks %s)." % (film, ", ".join(others), film))
    return film_project_id(h_root, film)


def library_folders(maya_dir, shots, characters):
    """Every Studio Library end folder the show should have: for each
    character (folder name), show-wide and per (sequence, shot)."""
    places = [("show",)] + [("sequences", seq, shot) for seq, shot in shots]
    return [os.path.join(maya_dir, LIBRARY, *(place + (character, kind, part, item)))
            for place in places for character in characters
            for kind in LIBRARY_KINDS for part in LIBRARY_PARTS for item in LIBRARY_ITEMS]


def plan_sync(h_root, film, shots, assets):
    """{"build": [(kind, label, folder)], "skipped": [(label, why)],
        "not_in_shotgrid": [folder], "library": [folder],
        "characters": [name], "work": [folder], "apps": [folder],
        "skeleton": [folder]}.
    Only folders that don't exist yet are ever in "build", "library",
    "work", "apps" or "skeleton"."""
    maya_dir = os.path.join(h_root, film, "maya")
    build, skipped, expected = [], [], set()
    work = []           # working folders of every asset/shot that has/gets a folder
    apps = []           # every other software's folder for each asset/shot that has/gets one
    worked_on = []      # (sequence, shot) of every shot that has/gets a folder
    for shot in sorted(shots, key=lambda s: s["code"]):
        if REFERENCE_SHOT.search(shot["code"]):
            skipped.append((shot["code"], "cut reference shot, not worked on"))
            continue
        if not shot["sequence"]:
            skipped.append((shot["code"], "not in a sequence in ShotGrid"))
            continue
        folder = os.path.join(maya_dir, "sequences", shot["sequence"], shot["code"])
        expected.add(_key(folder))
        if shot.get("omitted"):
            skipped.append(("%s/%s" % (shot["sequence"], shot["code"]), "omitted on ShotGrid"))
            continue
        worked_on.append((shot["sequence"], shot["code"]))
        if not os.path.isdir(folder):
            build.append(("shot", shot["code"], folder))
        work += [os.path.join(folder, "scenes", w) for w in SHOT_WORK_FOLDERS
                 if not os.path.isdir(os.path.join(folder, "scenes", w))]
        apps += [f for f in (os.path.join(h_root, film, app, "sequences", shot["sequence"],
                                          shot["code"]) for app in APPS)
                 if not os.path.isdir(f)]
    for asset in sorted(assets, key=lambda a: a["code"].lower()):
        if not asset["type"]:
            # Can't tell which type folder it belongs in, so nothing is
            # built; but a folder of that name under any type is its own.
            name = asset_folder_name(asset["code"])
            assets_dir = os.path.join(maya_dir, "assets")
            existing = [os.path.join(assets_dir, t, name) for t in
                        (os.listdir(assets_dir) if os.path.isdir(assets_dir) else [])
                        if os.path.isdir(os.path.join(assets_dir, t, name))]
            expected.update(_key(p) for p in existing)
            skipped.append((asset["code"], "no asset type in ShotGrid" +
                            (" (has a folder: %s)" % ", ".join(existing) if existing
                             else ", so no folder can be made")))
            continue
        if asset["type"] in NO_FOLDER_TYPES:
            skipped.append((asset["code"], "%s assets have no folder yet" % asset["type"]))
            continue
        name = asset_folder_name(asset["code"])
        folder = os.path.join(maya_dir, "assets", type_folder_name(asset["type"]), name)
        expected.add(_key(folder))
        if not os.path.isdir(folder):
            build.append(("asset", "%s (%s)" % (asset["code"], asset["type"]), folder))
        work += [os.path.join(folder, "scenes", w) for w in WORK_FOLDERS
                 if not os.path.isdir(os.path.join(folder, "scenes", w))]
        apps += [f for f in (os.path.join(h_root, film, app, "assets",
                                          type_folder_name(asset["type"]), name) for app in APPS)
                 if not os.path.isdir(f)]
    # Folders on the H drive that ShotGrid doesn't have (renamed/removed, or
    # made by hand): reported, never touched.
    not_in_shotgrid = []
    for kind, depth in (("sequences", 2), ("assets", 2)):
        top = os.path.join(maya_dir, kind)
        if not os.path.isdir(top):
            continue
        for group in sorted(os.listdir(top)):
            gdir = os.path.join(top, group)
            if not os.path.isdir(gdir):
                continue
            for name in sorted(os.listdir(gdir)):
                path = os.path.join(gdir, name)
                if os.path.isdir(path) and _key(path) not in expected:
                    not_in_shotgrid.append(path)
    characters = sorted(set(asset_folder_name(a["code"]) for a in assets
                            if (a["type"] or "").lower() == LIBRARY_TYPE.lower()), key=str.lower)
    library = [f for f in library_folders(maya_dir, worked_on, characters)
               if not os.path.isdir(f)]
    return {"build": build, "skipped": skipped, "not_in_shotgrid": not_in_shotgrid,
            "library": library, "characters": characters, "work": work,
            "apps": apps, "skeleton": film_skeleton(h_root, film)}


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------

def template_project(h_root, film, kind):
    """An existing asset (or shot) project to copy the layout from, so a
    film keeps its own layout; else BUILTIN_TEMPLATE (a new film); else
    None (the built-in template's files are missing)."""
    top = os.path.join(h_root, film, "maya", "assets" if kind == "asset" else "sequences")
    if os.path.isdir(top):
        for group in sorted(os.listdir(top)):
            for name in sorted(os.listdir(os.path.join(top, group))
                               if os.path.isdir(os.path.join(top, group)) else []):
                path = os.path.join(top, group, name)
                if os.path.isfile(os.path.join(path, WORKSPACE)):
                    return path
    return BUILTIN_TEMPLATE if os.path.isfile(TEMPLATE_WORKSPACE) else None


def build_project(template, folder):
    """Make folder with the template's Maya project layout: its folders and
    workspace.mel only (no files, no one's personal scenes/<login>/).
    Refuses if folder exists: nothing is ever written over."""
    if os.path.exists(folder):
        raise RuntimeError("%s already exists: not touched." % folder)
    if template == BUILTIN_TEMPLATE:
        os.makedirs(folder)
        for rel in TEMPLATE_FOLDERS:
            os.makedirs(os.path.join(folder, *rel.split("/")), exist_ok=True)
        shutil.copyfile(TEMPLATE_WORKSPACE, os.path.join(folder, WORKSPACE))
        return 1 + len(TEMPLATE_FOLDERS)
    made = 0
    for dirpath, dirnames, filenames in os.walk(template):
        rel = os.path.relpath(dirpath, template)
        parts = [] if rel == "." else rel.split(os.sep)
        # Not people's or departments' folders in scenes\; Maya's own
        # scenes\edits (workspace offlineEdit rule) is part of the layout.
        if len(parts) >= 2 and parts[0] == "scenes" and parts[1] != "edits":
            continue
        os.makedirs(os.path.join(folder, *parts))
        made += 1
    shutil.copyfile(os.path.join(template, WORKSPACE), os.path.join(folder, WORKSPACE))
    return made


def apply_sync(h_root, film, plan, log=print):
    templates = {}
    built = []
    for kind, label, folder in plan["build"]:
        if kind not in templates:
            templates[kind] = template_project(h_root, film, kind)
        if not templates[kind]:
            log("  can't build %s: no existing %s project on the H drive to copy the "
                "layout from" % (label, kind))
            continue
        try:
            build_project(templates[kind], folder)
            built.append(folder)
            log("  built  %s  ->  %s" % (label, folder))
        except (RuntimeError, OSError) as e:
            log("  skipped %s: %s" % (label, e))
    made = 0
    for folder in plan.get("library") or []:
        try:
            os.makedirs(folder, exist_ok=True)      # only adds; nothing inside is touched
            made += 1
        except OSError as e:
            log("  skipped Studio Library folder %s: %s" % (folder, e))
    if made:
        log("  built  %d Studio Library folder(s)" % made)
    made = 0
    for folder in plan.get("work") or []:
        # After the asset/shot itself is built; skipped if it couldn't be.
        if not os.path.isdir(os.path.dirname(os.path.dirname(folder))):
            continue
        try:
            os.makedirs(folder, exist_ok=True)
            made += 1
        except OSError as e:
            log("  skipped %s: %s" % (folder, e))
    if made:
        log("  built  %d working folder(s)" % made)
    made = 0
    for folder in plan.get("skeleton") or []:
        try:
            os.makedirs(folder, exist_ok=True)
            made += 1
        except OSError as e:
            log("  skipped %s: %s" % (folder, e))
    if made:
        log("  built  %d film structure folder(s)" % made)
    made = 0
    for folder in plan.get("apps") or []:
        # Only for an asset/shot whose Maya folder exists (built above or
        # before). <film>/<app>/<rest> -> <film>/maya/<rest>.
        rel = os.path.relpath(folder, os.path.join(h_root, film)).split(os.sep)
        maya_folder = os.path.join(h_root, film, "maya", *rel[1:])
        if not os.path.isdir(maya_folder):
            continue
        try:
            os.makedirs(folder, exist_ok=True)
            made += 1
        except OSError as e:
            log("  skipped %s: %s" % (folder, e))
    if made:
        log("  built  %d folder(s) for the other software" % made)
    return built


def report(plan, log=print):
    log("New in ShotGrid, no folder on the H drive yet (%d):" % len(plan["build"]))
    for kind, label, folder in plan["build"]:
        log("  %-5s %s  ->  %s" % (kind, label, folder))
    if plan["skipped"]:
        log("Not given a folder (%d):" % len(plan["skipped"]))
        for label, why in plan["skipped"]:
            log("  %s: %s" % (label, why))
    if plan["not_in_shotgrid"]:
        log("On the H drive but not in ShotGrid (left alone) (%d):" % len(plan["not_in_shotgrid"]))
        for path in plan["not_in_shotgrid"]:
            log("  %s" % path)
    if plan.get("library"):
        log("Studio Library folders to add (%d), for characters: %s"
            % (len(plan["library"]), ", ".join(plan["characters"])))
    if plan.get("work"):
        log("Working folders to add (%d): assets' scenes\\%s; shots' scenes\\%s"
            % (len(plan["work"]), ", ".join(WORK_FOLDERS), ", ".join(SHOT_WORK_FOLDERS)))
    if plan.get("skeleton"):
        log("Film structure folders to add (%d): assets\\<type>, sequences (and cuts, edl, "
            "shotgridMovs for the edit software) in every software folder"
            % len(plan["skeleton"]))
    if plan.get("apps"):
        log("Other software's asset and shot folders to add (%d): <app>\\assets\\<type>\\"
            "<asset>, <app>\\sequences\\<SEQ>\\<SHOT> for %s"
            % (len(plan["apps"]), ", ".join(APPS)))


def shotgrid_projects(sg):
    """Every active ShotGrid project, newest first: [{id, name}] (templates
    left out), for picking a new film's project."""
    found = sg.find("Project", [["is_template", "is", False], ["archived", "is", False]],
                    ["name"], order=[{"field_name": "id", "direction": "desc"}])
    return [{"id": p["id"], "name": p["name"]} for p in found]


def film_folder_name(code, film_type):
    """The film folder for a short code and type: ("nwf", "SHF") -> NWF_SHF.
    Raises ValueError with a message for the user if either is wrong."""
    code = (code or "").strip().upper()
    if not re.match(r"^[A-Z0-9]{2,8}$", code):
        raise ValueError("The project code should be 2 to 8 letters or numbers, e.g. NWF.")
    if film_type not in FILM_TYPES:
        raise ValueError("The project type should be one of %s." % ", ".join(FILM_TYPES))
    return "%s_%s" % (code, film_type)


def new_film(h_root, film, project_id, project_name="", relink=False):
    """Start a film on H: its folder and pipeline.json, linking it to its
    ShotGrid project. Only adds: refuses if the film already has a
    pipeline.json, unless relink (a film linked to the wrong project: only
    the project link changes; the rest, its design included, stays).
    Returns the pipeline.json path. h_sync then builds the rest
    (film_skeleton, every asset and shot)."""
    folder = os.path.join(h_root, film)
    path = os.path.join(folder, FILM_CONFIG)
    data = {"film": film}
    if os.path.exists(path):
        if not relink:
            raise RuntimeError("%s already has a %s: not touched." % (film, FILM_CONFIG))
        with open(path, "r") as f:
            data = json.load(f)
        data.pop("shotgrid_project_name", None)
    if not os.path.isdir(h_root):
        raise RuntimeError("Can't find the H drive at %s." % h_root)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    data["shotgrid_project_id"] = int(project_id)
    if project_name:
        data["shotgrid_project_name"] = project_name
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    return path


def films_by_project(h_root):
    """{ShotGrid project id: [films on H linked to it]}. A project holds one
    film: two films on one project would share every shot and asset."""
    linked = {}
    for film in films_on(h_root):
        try:
            linked.setdefault(film_project_id(h_root, film), []).append(film)
        except (OSError, ValueError, KeyError):
            pass
    return linked


def create_project(sg, name, kind=None, log=print, fields=None):
    """A new ShotGrid project for a new film / class: {id, name}. Refuses a
    name a project (archived ones included) already has. Projects use no
    seats; people are added on pipingHot's People tab. kind (a
    PROJECT_TYPES code) sets the project's Type on ShotGrid, adding Class /
    Film / Major Project to the site's list once; if ShotGrid won't, the
    project is made without it (the folder name holds the type anyway).
    fields: more Project fields to set (pipingHot: its Creator and Owners)."""
    name = (name or "").strip()
    if not name:
        raise RuntimeError("Give the new ShotGrid project a name.")
    if sg.find("Project", [["name", "is", name]], ["name"]):
        raise RuntimeError("ShotGrid already has a project called %s: pick it instead, or "
                           "choose another name." % name)
    data = dict(fields or {}, name=name)
    sg_type = PROJECT_TYPES.get(kind, (None, None))[1]
    if sg_type:
        try:
            props = sg.schema_field_read("Project", "sg_type")["sg_type"]["properties"]
            values = list(props.get("valid_values", {}).get("value") or [])
            if sg_type not in values:
                sg.schema_field_update("Project", "sg_type", {"valid_values": values + [sg_type]})
                log("ShotGrid: Project Type now has %s" % sg_type)
            data["sg_type"] = sg_type
        except Exception as e:      # noqa: BLE001 (the project still gets made)
            log("ShotGrid wouldn't add %s to its Project Type list (%s): made without a Type."
                % (sg_type, e))
    made = sg.create("Project", data)
    return {"id": made["id"], "name": name}


def films_on(h_root):
    """Film folders on the H drive that know their ShotGrid project."""
    return sorted(n for n in os.listdir(h_root)
                  if os.path.isfile(os.path.join(h_root, n, FILM_CONFIG)))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build H-drive folders for new ShotGrid "
                                                 "assets and shots. Never overwrites.")
    parser.add_argument("--h-root", required=True, help="folder holding the film folders")
    parser.add_argument("--film", help="film folder, e.g. NWF_SHF (default: every film)")
    parser.add_argument("--config", help="ShotGrid settings JSON")
    parser.add_argument("--apply", action="store_true", help="build them (default: just list)")
    parser.add_argument("--ask", action="store_true",
                        help="list, then ask whether to build (for the double-click launchers)")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.h_root):
        raise SystemExit("Can't find the H drive at %s. Is it connected?" % args.h_root)
    films = [args.film] if args.film else films_on(args.h_root)
    if not films:
        raise SystemExit("No film folders with a %s in %s." % (FILM_CONFIG, args.h_root))
    sg = connect(args.config)
    plans = []
    for film in films:
        print("\n=== %s ===" % film)
        shots, assets = shotgrid_contents(sg, film_project_id(args.h_root, film))
        plan = plan_sync(args.h_root, film, shots, assets)
        report(plan)
        plans.append((film, plan))
    total = sum(len(p["build"]) + len(p.get("library") or []) + len(p.get("work") or [])
                + len(p.get("apps") or []) + len(p.get("skeleton") or []) for _, p in plans)
    print("")
    if not total:
        print("Nothing new: the H drive already has a folder for everything in ShotGrid.")
        return
    build = args.apply
    if args.ask and not build:
        build = input("Build these %d folder(s) now? (y/n) " % total).strip().lower() in ("y", "yes")
    if build:
        print("Building...")
        for film, plan in plans:
            apply_sync(args.h_root, film, plan)
        print("Done.")
    else:
        print("Nothing built." if args.ask else "(Dry run: nothing built. Add --apply to build.)")


if __name__ == "__main__":
    main()
