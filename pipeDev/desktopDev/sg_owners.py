"""
Who may change a project (user 2026-12-07: "Only the person who created
the project can add shots sequences and assets", and a staff member
sharing a class "can add another person with the same permissions as
themselves").

A project's owners are kept on its ShotGrid Project: Creator (whoever made
it on pipingHot's Create tab, from their sign-in) and Owners (the creator
plus anyone an owner adds). ShotGrid's own created_by can't say: pipingHot
makes projects with the pipe's script key, so every project reads
"created by rmitPipe 1.0".

- Owners and ShotGrid admins (permission group Admin) may make shots,
  assets and sequences (Shots tab and the Design's Apply), make Tasks,
  publish an EDL, and change the People tab (class list, people on the
  project, RMIT IDs).
- Any owner may add an owner (same permissions as themselves).
- Only the creator (or an admin) may take an owner off; the creator can't
  be taken off, so a project always keeps an owner.
- A project with no owner yet: only an admin may change it, and the first
  owner an admin adds becomes its creator.

Who you are comes from the ShotGrid sign-in (sg_signin), never from a
settings file or the Windows login. pipingHot still writes with the
script key, so these rules hold in pipingHot only; ShotGrid's own web
pages follow the site's permission groups.
"""

import sg_signin

CREATOR_FIELD = "sg_creator"
OWNERS_FIELD = "sg_owners"
ADMIN_GROUP = "Admin"
FIELDS = ((CREATOR_FIELD, "entity", "Creator"), (OWNERS_FIELD, "multi_entity", "Owners"))


class NotOwner(RuntimeError):
    pass


def ensure_fields(sg, log=print):
    """Project's Creator and Owners fields on the site, made once."""
    have = sg.schema_field_read("Project")
    for code, kind, name in FIELDS:
        if code not in have:
            sg.schema_field_create("Project", kind, name, {"valid_types": ["HumanUser"]})
            log("ShotGrid: Projects now have a %s field." % name)


def _person(link):
    return {"type": "HumanUser", "id": link["id"], "name": link.get("name") or ""}


def project_owners(sg, project_id):
    """{"name", "creator": person or None, "owners": [people], creator first}."""
    p = sg.find_one("Project", [["id", "is", project_id]],
                    ["name", CREATOR_FIELD, OWNERS_FIELD]) or {}
    creator = p.get(CREATOR_FIELD)
    owners, seen = [], set()
    for link in ([creator] if creator else []) + list(p.get(OWNERS_FIELD) or []):
        if link and link.get("type") == "HumanUser" and link["id"] not in seen:
            seen.add(link["id"])
            owners.append(_person(link))
    return {"name": p.get("name") or "project %s" % project_id,
            "creator": _person(creator) if creator else None, "owners": owners}


def me(sg):
    """The signed-in person: {id, name, admin}. NotSignedIn if nobody is."""
    session = sg_signin.require()
    user = sg.find_one("HumanUser", [["id", "is", session["id"]]],
                       ["name", "permission_rule_set"]) or {}
    group = (user.get("permission_rule_set") or {}).get("name") or ""
    return {"id": session["id"], "name": user.get("name") or session.get("name") or "",
            "admin": group == ADMIN_GROUP}


def standing(sg, project_id):
    """What the signed-in person may do on the project: {me, owners,
    creator, is_owner, is_creator, can_change, can_remove}."""
    who = me(sg)
    info = project_owners(sg, project_id)
    ids = [o["id"] for o in info["owners"]]
    is_creator = bool(info["creator"]) and info["creator"]["id"] == who["id"]
    return dict(info, me=who, is_owner=who["id"] in ids, is_creator=is_creator,
                can_change=who["admin"] or who["id"] in ids,
                can_remove=who["admin"] or is_creator)


def _names(owners):
    return ", ".join(o["name"] for o in owners) or "nobody yet"


def require_owner(sg, project_id, what):
    """Refuses (NotOwner, saying who to ask) unless the signed-in person
    owns the project or is a ShotGrid admin. what: "make shots"..."""
    s = standing(sg, project_id)
    if s["can_change"]:
        return s
    if not s["owners"]:
        raise NotOwner("Only a ShotGrid admin can %s on %s: it has no owner yet. Ask an admin "
                       "to add one on the Project tab." % (what, s["name"]))
    raise NotOwner("Only %s's owners (%s) or a ShotGrid admin can %s.\nAsk an owner to add "
                   "you as an owner on the Project tab." % (s["name"], _names(s["owners"]), what))


def add_owner(sg, project_id, person, log=print):
    """Make person ({id, name}) an owner. Owners and admins only; the first
    owner of a project without one becomes its creator."""
    s = require_owner(sg, project_id, "add owners")
    if person["id"] in [o["id"] for o in s["owners"]]:
        log("%s is already an owner of %s." % (person["name"], s["name"]))
        return
    link = {"type": "HumanUser", "id": person["id"]}
    data = {OWNERS_FIELD: [link]}
    if not s["creator"]:
        data[CREATOR_FIELD] = link
    sg.update("Project", project_id, data, multi_entity_update_modes={OWNERS_FIELD: "add"})
    log("%s is now an owner of %s%s." % (person["name"], s["name"],
                                         "" if s["creator"] else " (its creator)"))


def remove_owner(sg, project_id, person, log=print):
    """Take person off the owners. The creator (or an admin) only; the
    creator stays."""
    s = standing(sg, project_id)
    if not s["can_remove"]:
        raise NotOwner("Only %s's creator (%s) or a ShotGrid admin can take owners off."
                       % (s["name"], (s["creator"] or {}).get("name") or "nobody yet"))
    if s["creator"] and person["id"] == s["creator"]["id"]:
        raise NotOwner("%s created %s, so they stay an owner." % (person["name"], s["name"]))
    if person["id"] not in [o["id"] for o in s["owners"]]:
        log("%s isn't an owner of %s." % (person["name"], s["name"]))
        return
    sg.update("Project", project_id, {OWNERS_FIELD: [{"type": "HumanUser", "id": person["id"]}]},
              multi_entity_update_modes={OWNERS_FIELD: "remove"})
    log("%s is no longer an owner of %s." % (person["name"], s["name"]))


def new_project_fields(sg):
    """Creator and Owners for a project the signed-in person is making."""
    who = me(sg)
    link = {"type": "HumanUser", "id": who["id"]}
    return {CREATOR_FIELD: link, OWNERS_FIELD: [link]}
