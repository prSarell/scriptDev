# RMIT IDs (user 2026-12-09): someone signed in without one types their own
# on pipingHot's sign-in screen (sg_people.claim_rmit_id), once; People
# warns before changing one that has publishes (sg_people.has_publishes).
# A fake ShotGrid, so nothing touches the real site. Run with any Python 3:
#     python test_rmit_id.py
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sg_people
from fake_shotgun import FakeShotgun

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError as e:
        return str(e)
    return None


sg = FakeShotgun()
chris = sg.add("HumanUser", name="Chris Staff", login="chris.staff@rmit.edu.au",
               email="chris.staff@rmit.edu.au", sg_rmit_id=None)
pat = sg.add("HumanUser", name="Pat Lead", login="pat@rmit.edu.au", email="pat@rmit.edu.au",
             sg_rmit_id="e131988")
sam = sg.add("HumanUser", name="Sam Student", login="s1234567@student.rmit.edu.au",
             email="s1234567@student.rmit.edu.au", sg_rmit_id=None)


def rmit(user):
    return sg.find_one("HumanUser", [["id", "is", user["id"]]], ["sg_rmit_id"])["sg_rmit_id"]


# -- claiming your own RMIT ID ----------------------------------------------
check("not an RMIT ID: refused", refused(sg_people.claim_rmit_id, sg, chris["id"], "chris"))
check("someone else's RMIT ID: refused, naming them",
      "Pat Lead" in (refused(sg_people.claim_rmit_id, sg, chris["id"], "e131988") or ""))
check("nothing saved after a refusal", not rmit(chris))
check("a student can't claim a number their login contradicts",
      "s1234567" in (refused(sg_people.claim_rmit_id, sg, sam["id"], "s7654321") or ""))
check("staff claim theirs: saved, cleaned",
      sg_people.claim_rmit_id(sg, chris["id"], " E222333 ") == "e222333"
      and rmit(chris) == "e222333")
check("only once: changing it is a teacher's job on People",
      "People" in (refused(sg_people.claim_rmit_id, sg, chris["id"], "e999999") or "")
      and rmit(chris) == "e222333")
check("a person who already has one can't claim another",
      refused(sg_people.claim_rmit_id, sg, pat["id"], "e444555") and rmit(pat) == "e131988")

# -- has anyone published under it? ------------------------------------------
sg.add("Version", code="backpack_e131988_model_v003")
sg.add("Version", code="SEQ010_120_s1234567_anim_v001")
check("publishes found by the login in the Version name",
      sg_people.has_publishes(sg, "e131988") and sg_people.has_publishes(sg, "S1234567"))
check("no publishes: none found", not sg_people.has_publishes(sg, "e222333"))
check("only a whole login matches (e13198 isn't e131988)",
      not sg_people.has_publishes(sg, "e13198"))
check("not an RMIT ID: no publishes, no search", not sg_people.has_publishes(sg, ""))

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
