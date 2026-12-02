"""
People on a film's ShotGrid project: pipingHot's People tab, without the
window (plain Python 3, no Qt, no Maya), so the student app can share it.

The rules (DESKTOP_TOOL.md "People", DECIDED 2026-12-01/02):
- Everyone's pipe login is their RMIT ID (s1234567 students, e131988
  staff), kept on the ShotGrid person as RMIT ID (HumanUser.sg_rmit_id).
  Students' is also in their ShotGrid login (s1234567@student.rmit.edu.au),
  so it's filled from that; staff's is typed in once.
- Report anyone it can't fill in, and anyone whose RMIT ID clashes.
- Never create ShotGrid people (that sends an invite and uses a seat:
  staff approve it on the site). A class list's students who aren't on
  ShotGrid yet are only listed.
- Adding someone to a project never changes their permission group (it's
  site-wide).
- Tell this computer who its user is when its OS user name isn't their RMIT
  ID: the pipe's settings file (pipeline_config.json in Maya's prefs),
  "shotgrid_as", which names their publishes too.
"""

import csv
import getpass
import json
import os
import re

STUDENT_ID = re.compile(r"^s\d{7}$", re.IGNORECASE)
RMIT_ID = re.compile(r"^[se]\d{5,8}$", re.IGNORECASE)
# A student number anywhere in a class-list cell: s1234567 or 1234567.
_CLASS_ID = re.compile(r"(?<![A-Za-z0-9])s?(\d{7})(?![0-9])", re.IGNORECASE)
_LOGIN_ID = re.compile(r"^(s\d{7})(?:@|$)", re.IGNORECASE)
USER_FIELDS = ["name", "login", "email", "sg_rmit_id", "permission_rule_set", "projects",
               "sg_status_list", "firstname", "lastname"]
# ShotGrid's own accounts, never real people on a film.
SYSTEM_LOGINS = re.compile(r"^shotgun_", re.IGNORECASE)


def normal_id(text):
    """'s1234567' / 'e131988' (lower case), or None if text isn't an RMIT ID."""
    text = (text or "").strip().lower()
    return text if RMIT_ID.match(text) else None


def student_id_of(user):
    """A student's RMIT ID from their ShotGrid login or email, or None."""
    for value in (user.get("login"), user.get("email")):
        m = _LOGIN_ID.match((value or "").strip())
        if m:
            return m.group(1).lower()
    return None


def is_staff(user):
    return not (student_id_of(user) or STUDENT_ID.match(user.get("sg_rmit_id") or ""))


# ---------------------------------------------------------------------------
# Reading ShotGrid
# ---------------------------------------------------------------------------

def site_people(sg):
    """Every active person on the site (not ShotGrid's own accounts),
    sorted by name."""
    users = sg.find("HumanUser", [["sg_status_list", "is", "act"]], USER_FIELDS)
    return sorted((u for u in users if not SYSTEM_LOGINS.match(u.get("login") or "")),
                  key=lambda u: (u.get("name") or "").lower())


def project_people_ids(sg, project_id):
    project = sg.find_one("Project", [["id", "is", project_id]], ["users"]) or {}
    return set(u["id"] for u in project.get("users") or [] if u.get("type") == "HumanUser")


def find_people(users, text):
    """The site people a typed RMIT ID, login, email or name means.
    An exact RMIT ID / login / email wins; otherwise every name containing
    the text. Never looks beyond the site: new people are added there."""
    text = (text or "").strip().lower()
    if not text:
        return []
    exact = [u for u in users if text in (
        normal_id(u.get("sg_rmit_id")), student_id_of(u),
        (u.get("login") or "").strip().lower(), (u.get("email") or "").strip().lower())]
    if exact:
        return exact
    return [u for u in users if text in (u.get("name") or "").lower()]


def on_project(user, project_id):
    return any(p.get("id") == project_id for p in user.get("projects") or [])


# ---------------------------------------------------------------------------
# RMIT IDs
# ---------------------------------------------------------------------------

def plan_rmit_ids(users, typed=None):
    """What RMIT IDs to fill in. typed: {user id: id typed by staff}.
    Returns {"fill": [(user, id, how)], "missing": [user], "clashes":
    {id: [user, ...]}, "bad": [(user, text)]}. An ID already on ShotGrid
    stays unless staff typed a different one."""
    typed = typed or {}
    fill, missing, bad, final = [], [], [], {}
    for user in users:
        current = normal_id(user.get("sg_rmit_id"))
        new, how = None, None
        if user["id"] in typed and (typed[user["id"]] or "").strip():
            new = normal_id(typed[user["id"]])
            if not new:
                bad.append((user, typed[user["id"]]))
                new = None
            how = "typed"
        if not new and not current:
            new, how = student_id_of(user), "from their ShotGrid login"
        if new and new != current:
            fill.append((user, new, how))
        final_id = new or current
        if final_id:
            final.setdefault(final_id, []).append(user)
        elif not (user["id"] in typed and typed[user["id"]]):
            missing.append(user)
    clashes = dict((k, v) for k, v in final.items() if len(v) > 1)
    return {"fill": fill, "missing": missing, "clashes": clashes, "bad": bad}


def apply_rmit_ids(sg, fill):
    """Write the planned RMIT IDs to ShotGrid. Returns how many."""
    if not fill:
        return 0
    sg.batch([{"request_type": "update", "entity_type": "HumanUser", "entity_id": user["id"],
               "data": {"sg_rmit_id": new}} for user, new, _ in fill])
    return len(fill)


# ---------------------------------------------------------------------------
# Who's on the project
# ---------------------------------------------------------------------------

def set_project_people(sg, project_id, add_ids=(), remove_ids=()):
    """Add and remove people on a Project's People list (Project.users),
    leaving everyone else as they are. Never creates people."""
    add_ids, remove_ids = sorted(set(add_ids)), sorted(set(remove_ids) - set(add_ids))
    for ids, mode in ((add_ids, "add"), (remove_ids, "remove")):
        if ids:
            sg.update("Project", project_id,
                      {"users": [{"type": "HumanUser", "id": i} for i in ids]},
                      multi_entity_update_modes={"users": mode})
    return len(add_ids), len(remove_ids)


# ---------------------------------------------------------------------------
# Class lists
# ---------------------------------------------------------------------------

_NAME_HEADERS = ("preferred name", "full name", "name", "student name")
_FIRST_HEADERS = ("first name", "given name", "preferred first name", "firstname")
_LAST_HEADERS = ("last name", "family name", "surname", "lastname")


def read_class_list(path):
    """[{"id": "s1234567", "name": ..., "email": ...}] from a class-list
    CSV: any column holding a student number (s1234567 or 1234567), names
    and emails from columns with those headers when there are some. Each
    student once."""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(f, dialect))
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]
    has_header = not any(_CLASS_ID.search(c) for c in rows[0])
    body = rows[1:] if has_header else rows

    def column(names):
        for name in names:
            if has_header and name in header:
                return header.index(name)
        return None
    name_col, first_col, last_col = (column(_NAME_HEADERS), column(_FIRST_HEADERS),
                                     column(_LAST_HEADERS))
    email_col = next((i for i, h in enumerate(header) if has_header and "email" in h), None)
    found, seen = [], set()
    for row in body:
        sid = None
        for cell in row:
            m = _CLASS_ID.search(cell or "")
            if m:
                sid = "s" + m.group(1)
                break
        if not sid or sid in seen:
            continue
        seen.add(sid)

        def cell(i):
            return row[i].strip() if i is not None and i < len(row) else ""
        name = cell(name_col) or " ".join(p for p in (cell(first_col), cell(last_col)) if p)
        found.append({"id": sid, "name": name, "email": cell(email_col)})
    return found


def match_class_list(students, users, project_id):
    """Match a class list to ShotGrid people. Returns {"matched": [(student,
    user)], "not_on_site": [student], "not_in_list": [user]} where
    not_in_list is the students on the project who aren't on the list
    (staff are never in it)."""
    by_id, by_email = {}, {}
    for user in users:
        for sid in (normal_id(user.get("sg_rmit_id")), student_id_of(user)):
            if sid:
                by_id.setdefault(sid, user)
        if user.get("email"):
            by_email[user["email"].strip().lower()] = user
    matched, not_on_site, ids = [], [], set()
    for student in students:
        user = by_id.get(student["id"]) or by_email.get((student.get("email") or "").lower())
        if user:
            matched.append((student, user))
            ids.add(user["id"])
        else:
            not_on_site.append(student)
    not_in_list = [u for u in users if on_project(u, project_id) and not is_staff(u)
                   and u["id"] not in ids]
    return {"matched": matched, "not_on_site": not_on_site, "not_in_list": not_in_list}


# ---------------------------------------------------------------------------
# This computer's user (the pipe's settings, shared with the Maya tools)
# ---------------------------------------------------------------------------

PIPE_SETTINGS = "pipeline_config.json"
MAYA_VERSIONS = ("2027", "2026", "2025")       # newest first: Maya 2027 only from 2026-11-23


def _maya_prefs_dirs():
    home = os.path.expanduser("~")
    for root in (os.path.join(home, "Documents", "maya"),
                 os.path.join(home, "Library", "Preferences", "Autodesk", "maya")):
        for version in MAYA_VERSIONS:
            yield os.path.join(root, version, "prefs")


def pipe_settings_path():
    """The pipe's settings file this computer uses: the newest Maya's, or
    ~/.mpPipe's on a computer without Maya."""
    dirs = [d for d in _maya_prefs_dirs() if os.path.isdir(d)]
    for d in dirs:
        if os.path.isfile(os.path.join(d, PIPE_SETTINGS)):
            return os.path.join(d, PIPE_SETTINGS)
    return os.path.join(dirs[0] if dirs else os.path.join(os.path.expanduser("~"), ".mpPipe"),
                        PIPE_SETTINGS)


def computer_login():
    """(this computer's RMIT ID or None, where it came from), the way the
    pipe works it out: publish_as, else shotgrid_as, else the OS user."""
    path = pipe_settings_path()
    if path and os.path.isfile(path):
        try:
            with open(path, "r") as f:
                config = json.load(f)
        except (OSError, ValueError):
            config = {}
        for key in ("publish_as", "shotgrid_as"):
            if normal_id(config.get(key)):
                return normal_id(config[key]), "pipe settings (%s)" % key
    user = normal_id(getpass.getuser())
    return (user, "this computer's user name") if user else (None, "")


def set_computer_login(login):
    """Save this computer's RMIT ID in the pipe's settings ("shotgrid_as").
    Returns the file it went in."""
    login = normal_id(login)
    if not login:
        raise ValueError("An RMIT ID is s1234567 (student) or e123456 (staff).")
    path = pipe_settings_path()
    config = {}
    if os.path.isfile(path):
        with open(path, "r") as f:
            config = json.load(f)
    config["shotgrid_as"] = login
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(config, f, indent=2)
    return path
