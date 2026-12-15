"""
Pull shot movies from ShotGrid for the edit: pipingHot's Edit tab, without
the window (plain Python 3, no Qt, no Maya). User 2026-12-03: "pull movs
from shotgrid into the premier or da vinci folders for updating cuts and
edls".

Each shot's movie goes to scratch, under one name that never changes, so
the edit picks up a new one without relinking:
    <scratch>\\<film>\\premiere\\shotgridMovs\\<SHOT>.mp4   (or davinciResolve\\)
These are working copies and are replaced (ShotGrid keeps every version);
H is never written. Publish saves its own movie to the Premiere folder
under the same name. .pulled.json beside them records which ShotGrid
Version each one is, and its first frame (Version.sg_first_frame), which
the edit publish adds to the EDL's cut points (sg_edit.clip_starts).
"""

import json
import os
import re
import stat

EDITORS = (("Premiere", "premiere"), ("DaVinci Resolve", "davinciResolve"))
FOLDER = "shotgridMovs"
RECORD = ".pulled.json"
OMITTED = "omt"
# Most finished first (user 2026-12-03). ShotGrid Task -> department.
DEPARTMENTS = ("Lighting", "FX", "Animation", "Layout")
TASKS = {"Lighting": "Lighting", "VFX": "FX", "Final": "Animation", "Blocking": "Animation",
         "Layout": "Layout"}
OTHER = "Other"
MOST_FINISHED = "Most finished"
# A camera publish is on Animation's or Layout's Task, but isn't the shot.
_CAMERA = re.compile(r"_cam_v\d+$", re.IGNORECASE)

MISSING, OLD, CURRENT, NO_MOVIE = "missing", "out of date", "up to date", "no movie on ShotGrid"


def movie_folder(scratch, film, editor):
    return os.path.join(scratch, film, editor, FOLDER)


def department_of(version):
    if _CAMERA.search(version.get("code") or ""):
        return OTHER
    return TASKS.get((version.get("sg_task") or {}).get("name"), OTHER)


def covers(version, frames):
    """Whether a Version's movie holds these (first, last) shot frames, as
    far as ShotGrid says (a movie whose frames aren't known counts)."""
    if not frames:
        return True
    first, last = version.get("sg_first_frame"), version.get("sg_last_frame")
    return not ((first is not None and first > frames[0])
                or (last is not None and last < frames[1]))


def pick(versions, which=MOST_FINISHED, frames=None):
    """The Version to pull from one shot's: the newest of the most finished
    department with a movie, or the newest of one department. None if none.
    frames (first, last): prefer a movie that holds those frames of the shot
    (a cut's; 2026-12-14: SEQ010_170's 66-frame render of the wrong frames
    played one frame in RV's cut), else the same pick without."""
    if frames:
        found = pick([v for v in versions if covers(v, frames)], which)
        if found:
            return found

    def newest(department):
        rows = [v for v in versions if v.get("sg_uploaded_movie")
                and department_of(v) == department]
        return max(rows, key=lambda v: v["id"]) if rows else None
    for department in (DEPARTMENTS + (OTHER,) if which == MOST_FINISHED else (which,)):
        found = newest(department)
        if found:
            return found
    return None


def read_record(folder):
    try:
        with open(os.path.join(folder, RECORD), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_record(folder, record):
    path = os.path.join(folder, RECORD)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1, sort_keys=True)
    os.replace(path + ".part", path)


def file_name(shot, version):
    ext = os.path.splitext((version["sg_uploaded_movie"] or {}).get("name") or "")[1].lower()
    return shot + (ext if ext in (".mp4", ".mov") else ".mp4")


def _state(folder, record, shot, version):
    if not version:
        return NO_MOVIE
    path = os.path.join(folder, file_name(shot, version))
    if not os.path.isfile(path):
        return MISSING
    had = record.get(shot) or {}
    # The size too: Publish may have put another movie there since.
    if had.get("version") == version["id"] and had.get("size") == os.path.getsize(path):
        return CURRENT
    return OLD


def record_entry(folder, record, shot):
    """The record of the movie in the folder for this shot, if it's still
    the one recorded (same size), else None: {"version", "code", "size",
    "first"}."""
    had = record.get(shot)
    if not isinstance(had, dict):
        return None
    for ext in (".mp4", ".mov"):
        path = os.path.join(folder, shot + ext)
        if os.path.isfile(path) and had.get("size") == os.path.getsize(path):
            return had
    return None


def sequence_of(shot):
    """The shot's sequence on ShotGrid, else the start of its name
    (SEQ010_010 -> SEQ010)."""
    return (shot.get("sg_sequence") or {}).get("name") or shot["code"].rsplit("_", 1)[0]


def plan(sg, project_id, folder, which=MOST_FINISHED):
    """[{"shot", "sequence", "version", "department", "state"}] for every
    shot not omitted, by name."""
    project = {"type": "Project", "id": project_id}
    shots = sg.find("Shot", [["project", "is", project]], ["code", "sg_status_list", "sg_sequence"])
    versions = sg.find("Version", [["project", "is", project], ["entity", "type_is", "Shot"]],
                       ["code", "entity", "sg_task", "sg_uploaded_movie", "created_at",
                        "sg_first_frame"])
    by_shot = {}
    for v in versions:
        by_shot.setdefault(v["entity"]["id"], []).append(v)
    record, rows = read_record(folder), []
    for shot in sorted(shots, key=lambda s: s["code"]):
        if shot.get("sg_status_list") == OMITTED:
            continue
        version = pick(by_shot.get(shot["id"], []), which)
        rows.append({"shot": shot["code"], "sequence": sequence_of(shot), "version": version,
                     "department": department_of(version) if version else "",
                     "state": _state(folder, record, shot["code"], version)})
    return rows


def pull(sg, rows, folder, log=print):
    """Download the missing and out of date movies. A movie that's open in
    the edit software, or whose download fails, is reported and the rest
    carry on; a half download never replaces one. Returns
    ([shots pulled], [(shot, why)])."""
    os.makedirs(folder, exist_ok=True)
    pulled, failed = [], []
    for row in rows:
        if row["state"] not in (MISSING, OLD):
            continue
        shot, version = row["shot"], row["version"]
        dest = os.path.join(folder, file_name(shot, version))
        part = dest + ".part"
        try:
            sg.download_attachment(version["sg_uploaded_movie"], file_path=part)
            if not os.path.isfile(part) or not os.path.getsize(part):
                raise RuntimeError("nothing was downloaded")
            if os.path.exists(dest):
                os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
            os.replace(part, dest)
            record = read_record(folder)
            record[shot] = {"version": version["id"], "code": version["code"],
                            "size": os.path.getsize(dest),
                            "first": version.get("sg_first_frame")}
            _write_record(folder, record)
        except Exception as e:      # noqa: BLE001 (reported; the other shots carry on)
            why = ("it's open in another program: close it there and pull again"
                   if isinstance(e, PermissionError) else str(e) or type(e).__name__)
            failed.append((shot, why))
            log("%s: not pulled, %s" % (shot, why))
            try:
                os.remove(part)
            except OSError:
                pass
            continue
        pulled.append(shot)
        log("%s: %s" % (os.path.basename(dest), version["code"]))
    return pulled, failed
