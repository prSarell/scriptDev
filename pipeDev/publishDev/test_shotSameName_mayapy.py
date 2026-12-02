# Assignment shots are named by student number, so a student has an
# s1234567 in every assignment (pipingHot, user 2026-12-02). Publish,
# renderSub, Build and shotSub find the ShotGrid shot by its name AND the
# sequence folder it's in. Fake ShotGrid; no network.
# Run: mayapy test_shotSameName_mayapy.py
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maya.standalone
maya.standalone.initialize()
import publishTool_api as api
import publishTool_camera as cam
from publishTool_api import PublishError

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


SHOTS = [
    {"id": 1, "code": "s1234567", "sg_sequence": {"type": "Sequence", "id": 11, "name": "A1"}},
    {"id": 2, "code": "s1234567", "sg_sequence": {"type": "Sequence", "id": 12, "name": "A2"}},
    {"id": 3, "code": "SEQ010_010", "sg_sequence": {"type": "Sequence", "id": 13, "name": "SEQ010"}},
    {"id": 4, "code": "s7654321", "sg_sequence": None},
]


class FakeSG(object):
    def find(self, entity, filters, fields):
        return [dict(s) for s in SHOTS]


class FakeConnection(object):
    def get_connection(self):
        return FakeSG()


api._shotgrid = lambda: FakeConnection()
api.load_film_config = lambda h_root, film: {"shotgrid_project_id": 91,
                                             "shotgrid_project_name": "Test"}


def find(shot, seq=None):
    plan = {"film": "TST_CLA", "shot": shot}
    if seq is not None:
        plan["seq"] = seq
    return cam.find_shotgrid_shot(plan, "H")


check("A1/s1234567 is shot 1", find("s1234567", "A1")["id"] == 1)
check("A2/s1234567 is shot 2", find("s1234567", "A2")["id"] == 2)
check("sequence matched in any case", find("s1234567", "a2")["id"] == 2)
check("a film shot, its name alone is enough", find("SEQ010_010")["id"] == 3)
check("a film shot with its sequence", find("SEQ010_010", "SEQ010")["id"] == 3)
check("one match but no sequence on ShotGrid: still found", find("s7654321", "A1")["id"] == 4)
try:
    find("s1234567")
    refused = False
except PublishError as e:
    refused = "More than one" in str(e)
check("same name, no sequence given: refused (can't tell which)", refused)
try:
    find("s9999999", "A1")
    missing = False
except PublishError as e:
    missing = "No ShotGrid shot" in str(e)
check("unknown shot: refused", missing)

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
