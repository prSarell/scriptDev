# Project owners (sg_owners): who may change a project in pipingHot.
# A fake ShotGrid and a fake sign-in, so nothing touches the real site.
# Run with any Python 3:
#     python test_sg_owners.py
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sg_signin
import sg_owners
import desktop_tabs
import h_sync
from fake_shotgun import FakeShotgun

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


def refused(fn, *args):
    """The refusal's message, or None if fn went ahead."""
    try:
        fn(*args)
    except (sg_owners.NotOwner, sg_signin.NotSignedIn) as e:
        return str(e)
    return None


sg = FakeShotgun()
admin_group = sg.add("PermissionRuleSet", name="Admin")
staff_group = sg.add("PermissionRuleSet", name="Manager")
pat = sg.add("HumanUser", name="Pat Lead", permission_rule_set={"type": "PermissionRuleSet",
                                                                "id": staff_group["id"]})
jo = sg.add("HumanUser", name="Jo Teacher", permission_rule_set={"type": "PermissionRuleSet",
                                                                 "id": staff_group["id"]})
sam = sg.add("HumanUser", name="Sam Student", permission_rule_set={"type": "PermissionRuleSet",
                                                                   "id": staff_group["id"]})
ada = sg.add("HumanUser", name="Ada Admin", permission_rule_set={"type": "PermissionRuleSet",
                                                                 "id": admin_group["id"]})
signed = {"who": None}


def as_(user):
    signed["who"] = user


def fake_require():
    if not signed["who"]:
        raise sg_signin.NotSignedIn("You're not signed in to ShotGrid.")
    return {"id": signed["who"]["id"], "name": signed["who"]["name"]}


sg_signin.require = fake_require
h_sync.connect = lambda *a, **k: sg


def link(u):
    return {"type": "HumanUser", "id": u["id"]}


# Making a project: the person signed in is its creator and first owner
sg_owners.ensure_fields(sg, log=lambda m: None)
check("fields made once: Creator and Owners on Project",
      set(sg.schema_field_read("Project")) >= {"sg_creator", "sg_owners"})
before = len(sg.writes)
sg_owners.ensure_fields(sg, log=lambda m: None)
check("fields not made twice", len(sg.writes) == before)

as_(None)
check("not signed in: can't make a project",
      refused(sg_owners.new_project_fields, sg) is not None)
as_(pat)
made = h_sync.create_project(sg, "Class A", fields=sg_owners.new_project_fields(sg))
pid = made["id"]
info = sg_owners.project_owners(sg, pid)
check("new project: creator and only owner is whoever made it",
      info["creator"]["id"] == pat["id"] and [o["id"] for o in info["owners"]] == [pat["id"]])

# Owners change the project; others are refused and told who to ask
check("creator may make shots", refused(sg_owners.require_owner, sg, pid, "make shots") is None)
as_(jo)
msg = refused(sg_owners.require_owner, sg, pid, "make shots")
check("someone else is refused, told the owners and how to be added",
      msg and "Pat Lead" in msg and "add you" in msg)
as_(None)
check("not signed in: refused", refused(sg_owners.require_owner, sg, pid, "make shots"))
as_(ada)
check("a ShotGrid admin may change any project",
      refused(sg_owners.require_owner, sg, pid, "make shots") is None)

# The tabs' ShotGrid work checks before writing
as_(sam)
writes = len(sg.writes)
for label, fn, args in (
        ("make shots", desktop_tabs.make_shots, (pid, "SEQ010", ["SH010"], None, print)),
        ("make assets", desktop_tabs.make_assets, (pid, "Character", ["bob"], None, print)),
        ("make Tasks", desktop_tabs.make_missing_tasks, (pid, [], [], print)),
        ("save people", desktop_tabs.save_people, (pid, [jo["id"]], [], [], {}, None, None, print)),
        ("publish an edit", desktop_tabs.publish_edit,
         (pid, None, None, "s1", None, [], 24, None, "t", False, None, None, print)),
        ("class list", desktop_tabs.check_owner, (pid, "read a class list onto it", print))):
    check("not an owner: %s refused" % label, refused(fn, *args))
check("not an owner: nothing written to ShotGrid", len(sg.writes) == writes)

# Any owner adds an owner, who then has the same say
as_(jo)
check("a non-owner can't add owners",
      refused(sg_owners.add_owner, sg, pid, jo, lambda m: None))
as_(pat)
sg_owners.add_owner(sg, pid, jo, log=lambda m: None)
as_(jo)
check("added owner may make shots", refused(sg_owners.require_owner, sg, pid, "x") is None)
sg_owners.add_owner(sg, pid, sam, log=lambda m: None)
check("added owner may add owners too",
      [o["id"] for o in sg_owners.project_owners(sg, pid)["owners"]] ==
      [pat["id"], jo["id"], sam["id"]])
s = sg_owners.standing(sg, pid)
check("added owner: may change, may not take owners off",
      s["can_change"] and s["is_owner"] and not s["is_creator"] and not s["can_remove"])

# Only the creator (or an admin) takes owners off; the creator stays
check("added owner can't take an owner off",
      refused(sg_owners.remove_owner, sg, pid, sam, lambda m: None))
as_(pat)
check("the creator can't be taken off",
      refused(sg_owners.remove_owner, sg, pid, pat, lambda m: None))
sg_owners.remove_owner(sg, pid, sam, log=lambda m: None)
check("creator takes an owner off",
      [o["id"] for o in sg_owners.project_owners(sg, pid)["owners"]] == [pat["id"], jo["id"]])
as_(sam)
check("taken off: refused again", refused(sg_owners.require_owner, sg, pid, "make shots"))
as_(ada)
sg_owners.remove_owner(sg, pid, jo, log=lambda m: None)
check("an admin takes an owner off",
      [o["id"] for o in sg_owners.project_owners(sg, pid)["owners"]] == [pat["id"]])

# A project from before owners: admins only, the first owner becomes its creator
old = sg.add("Project", name="Old film")
as_(pat)
msg = refused(sg_owners.require_owner, sg, old["id"], "make shots")
check("no owner yet: only an admin, says so", msg and "no owner yet" in msg)
check("no owner yet: a non-admin can't claim it",
      refused(sg_owners.add_owner, sg, old["id"], pat, lambda m: None))
as_(ada)
sg_owners.add_owner(sg, old["id"], jo, log=lambda m: None)
info = sg_owners.project_owners(sg, old["id"])
check("admin's first owner becomes the creator",
      info["creator"]["id"] == jo["id"] and [o["id"] for o in info["owners"]] == [jo["id"]])

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
