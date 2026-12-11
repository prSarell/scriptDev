"""
People on a film's ShotGrid project: pipingHot's People tab, without the
window (plain Python 3, no Qt, no Maya), so the student app can share it.

The rules (DESKTOP_TOOL.md "People", DECIDED 2026-12-01/02):
- Everyone's pipe login is their RMIT ID (s1234567 students, e131988
  staff), kept on the ShotGrid person as RMIT ID (HumanUser.sg_rmit_id).
  Students' is also in their ShotGrid login (s1234567@student.rmit.edu.au),
  so it's filled from that; staff's is typed in once.
- Report anyone it can't fill in, and anyone whose RMIT ID clashes.
- pipingHot never creates people on the ShotGrid site. The dsc site signs
  people in with Autodesk accounts, so no API key may ("User promotion to
  active is permitted only for Identity Users", tried 2026-12-03). A class
  list makes a CSV of who isn't on ShotGrid yet, saved where staff choose,
  and staff upload it on the site's People page by hand (as on the old nfw
  site). User 2026-12-03: "it just needs to be able to create a csv
  document from an exel document that shotgrid will read and export it to
  a place a staff member can upload manually."
- Students are always added as Artists (user 2026-12-07: "Students are
  always added as artists by default"): a student added to a project is
  set to the Artist permission group, and the project's owners can set
  any student's group on the People tab at any time ("The project owner
  can reset the students permissions via pipingHot at any time"). A group
  is site-wide on ShotGrid, so it follows the student to every project.
  Admin is never offered (an admin can change every project in
  pipingHot); staff's groups are left to the site.
- Who you are comes only from the ShotGrid sign-in (sg_signin) and your
  RMIT ID on ShotGrid: no per-computer setting or OS user name (user
  2026-12-09). Someone signed in without one types it in pipingHot's
  sign-in screen (claim_rmit_id), once.
- An RMIT ID names every publish its person makes, so changing one that
  has publishes splits their work across two folders: People warns first
  (has_publishes, user 2026-12-09).
"""

import csv
import json
import os
import re

STUDENT_ID = re.compile(r"^s\d{7}$", re.IGNORECASE)
RMIT_ID = re.compile(r"^[se]\d{5,8}$", re.IGNORECASE)
# An RMIT ID anywhere in a class-list cell: a student's s1234567 or
# 1234567, or staff's e131988 (the e is needed: staff lists, 2026-12-03).
_CLASS_ID = re.compile(r"(?<![A-Za-z0-9])(?:(e\d{5,8})|s?(\d{7}))(?![0-9])", re.IGNORECASE)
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


def is_student(user):
    return not is_staff(user)


ARTIST = "Artist"
NOT_OFFERED = ("Admin",)        # an admin can change every project in pipingHot


def permission_groups(sg):
    """The people permission groups pipingHot offers for students:
    [{"type", "id", "name"}], Artist first, Admin left out."""
    found = sg.find("PermissionRuleSet", [["entity_type", "is", "HumanUser"]], ["display_name"])
    groups = [{"type": "PermissionRuleSet", "id": g["id"], "name": g.get("display_name") or ""}
              for g in found if (g.get("display_name") or "") not in NOT_OFFERED]
    return sorted(groups, key=lambda g: (g["name"] != ARTIST, g["name"].lower()))


def group_name(user):
    return (user.get("permission_rule_set") or {}).get("name") or ""


def plan_groups(users, add_ids, chosen, groups):
    """Permission groups to set: {user id: group}. chosen: {user id:
    group} picked on the People tab (students only). Students being added
    who nobody picked a group for become Artists."""
    artist = next((g for g in groups if g["name"] == ARTIST), None)
    by_id = dict((u["id"], u) for u in users)
    out = {}
    for uid, group in (chosen or {}).items():
        user = by_id.get(uid)
        if user and is_student(user) and group["name"] not in NOT_OFFERED                 and group["name"] != group_name(user):
            out[uid] = group
    for uid in add_ids:
        user = by_id.get(uid)
        if artist and user and is_student(user) and uid not in (chosen or {})                 and group_name(user) != ARTIST:
            out[uid] = artist
    return out


def set_groups(sg, groups):
    """Set people's permission groups: {user id: group}."""
    if groups:
        sg.batch([{"request_type": "update", "entity_type": "HumanUser", "entity_id": uid,
                   "data": {"permission_rule_set": {"type": "PermissionRuleSet",
                                                    "id": g["id"]}}}
                  for uid, g in sorted(groups.items())])
    return len(groups)


def student_email(rmit_id):
    """A student's RMIT email from their ID; staff (e...) have no guessable one."""
    return STUDENT_EMAIL % rmit_id if STUDENT_ID.match(rmit_id or "") else ""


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
    the text. Never looks beyond the site."""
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


STUDENT_EMAIL = "%s@student.rmit.edu.au"


# ---------------------------------------------------------------------------
# Class lists
# ---------------------------------------------------------------------------

_NAME_HEADERS = ("preferred name", "full name", "name", "student name")
_FIRST_HEADERS = ("first name", "given name", "preferred first name", "firstname")
_LAST_HEADERS = ("last name", "family name", "surname", "lastname")


CLASS_LIST_TYPES = (".xlsx", ".xlsm", ".csv", ".txt")


def read_class_list(path):
    """[{"id": "s1234567", "name", "first", "last", "email"}] from a class
    list: an Excel workbook (every sheet) or a CSV (user 2026-12-03: drop
    spreadsheets on People). Any column holding a student number (s1234567
    or 1234567); names and emails from columns with those headers when
    there are some. Each student once. sheet_csv.SheetError for an old
    .xls or a workbook it can't open."""
    if os.path.splitext(path)[1].lower() in (".xlsx", ".xlsm", ".xls"):
        import sheet_csv
        sheets = [[[sheet_csv.cell(v) for v in row] for row in rows]
                  for _, rows in sheet_csv.read_book(path)]
    else:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            sheets = [list(csv.reader(f, dialect))]
    found, seen = [], set()
    for rows in sheets:
        found.extend(_class_rows(rows, seen))
    return found


def _class_rows(rows, seen):
    rows = [[(c or "").strip() for c in row] for row in rows]
    # The header is the last row above the first student naming a column
    # (a title or empty rows may sit above it); none: no header.
    first_student = next((i for i, row in enumerate(rows)
                          if any(_CLASS_ID.search(c) for c in row)), None)
    if first_student is None:
        return []
    known = _NAME_HEADERS + _FIRST_HEADERS + _LAST_HEADERS
    header_at = next((i for i in range(first_student - 1, -1, -1)
                      if any(c.lower() in known or "email" in c.lower() or "student" in c.lower()
                             for c in rows[i])), None)
    has_header = header_at is not None
    header = [h.lower() for h in rows[header_at]] if has_header else []
    body = rows[first_student:]

    def column(names):
        for name in names:
            if has_header and name in header:
                return header.index(name)
        return None
    name_col, first_col, last_col = (column(_NAME_HEADERS), column(_FIRST_HEADERS),
                                     column(_LAST_HEADERS))
    email_col = next((i for i, h in enumerate(header) if has_header and "email" in h), None)
    found = []
    for row in body:
        sid = None
        for c in row:
            m = _CLASS_ID.search(c)
            if m:
                sid = m.group(1).lower() if m.group(1) else "s" + m.group(2)
                break
        if not sid or sid in seen:
            continue
        seen.add(sid)

        def cell(i):
            return row[i] if i is not None and i < len(row) else ""
        first, last = cell(first_col), cell(last_col)
        name = cell(name_col) or " ".join(p for p in (first, last) if p)
        if name and not (first or last):
            first, _, last = name.rpartition(" ") if " " in name else (name, "", "")
        found.append({"id": sid, "name": name, "first": first, "last": last,
                      "email": cell(email_col)})
    return found


# ShotGrid's own names for a person's fields (its People Import matches them).
PEOPLE_CSV_HEADER = ("First Name", "Last Name", "Email", "RMIT ID", "Permission Group")


def people_csv_name(source):
    """The suggested name of a class list's CSV: <list>_for_shotgrid.csv."""
    return os.path.splitext(os.path.basename(source))[0] + "_for_shotgrid.csv"


def new_people_csv(students, path):
    """Write a CSV for ShotGrid's People Import of the people on a class
    list who aren't on ShotGrid yet, to path (staff choose where; they
    upload it on the site, each one an invite and a seat). A student with
    no email on the list gets their RMIT student address; students are
    Artists, staff's group is left for whoever uploads it. Returns path,
    or None if there's no one."""
    if not students:
        return None
    import sheet_csv
    rows = [(s.get("first", ""), s.get("last", ""),
             s.get("email") or student_email(s["id"]), s["id"],
             "Artist" if STUDENT_ID.match(s["id"]) else "")
            for s in students]
    return sheet_csv.write_csv(path, PEOPLE_CSV_HEADER, rows)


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


def has_publishes(sg, rmit_id):
    """True if anyone has published under this RMIT ID: every publish
    makes a ShotGrid Version named <name>_<login>_<dept>_v###."""
    rmit_id = normal_id(rmit_id)
    return bool(rmit_id and sg.find_one("Version", [["code", "contains", "_%s_" % rmit_id]],
                                        ["id"]))


def claim_rmit_id(sg, user_id, rmit_id):
    """Put a person's own RMIT ID on their ShotGrid person, from pipingHot's
    sign-in screen. Only while theirs is empty (changing one is staff's job
    on People) and nobody else has it. Returns the ID; ValueError says why
    not."""
    new = normal_id(rmit_id)
    if not new:
        raise ValueError("An RMIT ID is s1234567 (student) or e123456 (staff).")
    me = sg.find_one("HumanUser", [["id", "is", user_id]], ["sg_rmit_id", "login", "email"])
    if not me:
        raise ValueError("ShotGrid can't find you.")
    if normal_id(me.get("sg_rmit_id")):
        raise ValueError("Your ShotGrid person already has RMIT ID %s. Ask a teacher to change "
                         "it on pipingHot's People tab." % me["sg_rmit_id"])
    student = student_id_of(me)
    if student and student != new:
        raise ValueError("Your ShotGrid login says your RMIT ID is %s." % student)
    other = sg.find_one("HumanUser", [["sg_rmit_id", "is", new], ["id", "is_not", user_id]],
                        ["name"])
    if other:
        raise ValueError("%s already has RMIT ID %s on ShotGrid. Check it, or ask a teacher."
                         % (other["name"], new))
    sg.update("HumanUser", user_id, {"sg_rmit_id": new})
    return new
