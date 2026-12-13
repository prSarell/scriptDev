# Publish thumbnail borders (user, 2026-10-28): dark blue = iterative,
# bright green = Final, none for shotSub. Asset publishes are Final when the
# newest Version on the department's Task is Approved. ShotGrid is faked.
# Run: mayapy test_thumbnailBorder_mayapy.py
import sys, os, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "desktopDev")]
import maya.standalone; maya.standalone.initialize()
from PySide6 import QtGui
import publishTool_api as api

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="thumbborder_")
frames = []
for i in range(3):
    image = QtGui.QImage(400, 200, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor(128, 128, 128))
    path = os.path.join(base, "shot.%04d.jpg" % (i + 1))
    image.save(path, "JPG", 95)
    frames.append(path)


def near(colour, rgb, slack=24):         # JPEG isn't exact
    return all(abs(a - b) <= slack for a, b in zip((colour.red(), colour.green(), colour.blue()), rgb))


# -- the border ------------------------------------------------------------
for final, rgb, label in ((False, api.BORDER_ITERATIVE, "iterative: dark blue"),
                          (True, api.BORDER_FINAL, "final: bright green")):
    out = api.bordered_thumbnail(frames[1], final)
    image = QtGui.QImage(out)
    check(label + " border on all four edges",
          all(near(image.pixelColor(x, y), rgb) for x, y in ((2, 100), (397, 100), (200, 2), (200, 197))))
    check(label + ": the picture inside is untouched", near(image.pixelColor(200, 100), (128, 128, 128)))
check("the frame itself is untouched", near(QtGui.QImage(frames[1]).pixelColor(2, 100), (128, 128, 128)))

# -- the upload ------------------------------------------------------------
uploads = []


class FakeSG(object):
    def upload_thumbnail(self, entity_type, entity_id, path):
        uploads.append((entity_type, entity_id, os.path.isfile(path),
                        near(QtGui.QImage(path).pixelColor(2, 100), api.BORDER_FINAL)))


class FakeConnect(object):
    @staticmethod
    def get_connection():
        return FakeSG()


plan = {"final": True}
api.upload_bordered_thumbnail(FakeConnect(), plan, {"id": 99}, "Shot", 1736, frames)
check("Final: the green middle frame goes on the Version and the Shot",
      uploads == [("Version", 99, True, True), ("Shot", 1736, True, True)])
del uploads[:]
api.upload_bordered_thumbnail(FakeConnect(), {}, {"id": 99}, "Shot", 1736, frames)
check("no 'final' in the plan (shotSub's kind of upload): left alone", uploads == [])


class BrokenSG(FakeSG):
    def upload_thumbnail(self, *args):
        raise RuntimeError("site down")


plan = {"final": False}
api.upload_bordered_thumbnail(type("C", (), {"get_connection": staticmethod(BrokenSG)})(),
                              plan, {"id": 99}, "Asset", 1577, frames)
check("an upload failure is a warning, not a failed publish",
      any("iterative (blue)" in w and "site down" in w for w in plan["warnings"]))

# -- what's Final ----------------------------------------------------------
RIG = {"type": "Task", "id": 7, "content": "Rig"}
approved = {}
api.approved_tasks = lambda entity: approved
asset = {"type": "Asset", "id": 1544}
check("no task: never Final", not api.newest_approved(asset, None))
check("task's newest Version not approved: iterative", not api.newest_approved(asset, RIG))
approved = {"rig": RIG}
check("task's newest Version approved: Final", api.newest_approved(asset, RIG))
check("another task's approval doesn't count",
      not api.newest_approved(asset, {"type": "Task", "id": 8, "content": "Model"}))
check("every asset department has a task name",
      all(code in api.ASSET_TASKS for code in ("model", "rig", "creature", "lookDev", "env")))

# -- the staff script that makes the asset Tasks ---------------------------
import asset_tasks
assets = [{"id": 1, "code": "Scout", "sg_asset_type": "Character"},
          {"id": 2, "code": "Shed", "sg_asset_type": "Environment"},
          {"id": 3, "code": "Style Guide", "sg_asset_type": "Graphic"},
          {"id": 4, "code": "Farm Equipment", "sg_asset_type": None}]
existing = [{"content": "model", "entity": {"type": "Asset", "id": 1}},
            {"content": "Model and Texture", "entity": {"type": "Asset", "id": 2}}]
todo = [(a["code"], name) for a, name in asset_tasks.plan_tasks(assets, existing)]
check("asset_tasks: only what's missing, any case; Graphic / no type get none", todo == [
    ("Scout", "Rig"), ("Scout", "Creature"), ("Scout", "LookDev"),
    ("Shed", "Model"), ("Shed", "Environment"), ("Shed", "LookDev")])
check("asset_tasks: names match publishTool_api.ASSET_TASKS",
      set(n for names in asset_tasks.TASKS_BY_TYPE.values() for n in names)
      == set(api.ASSET_TASKS.values()))
check("asset_tasks: every task has a Step", all(n in asset_tasks.STEP_OF for n in api.ASSET_TASKS.values()))
# -- ShotGrid puts its own thumbnail back once it has processed the movie
# (2026-12-13: no border ever stayed), so a background worker waits first.
import publishTool_handoff as handoff


class Movie(object):
    """find_one answers: the movie's processing status, one per call."""
    def __init__(self, statuses, movie=True):
        self.statuses, self.movie, self.asked, self.log = list(statuses), movie, 0, []

    def find_one(self, *a):
        self.asked += 1
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        self.log.append(("status", status))
        if isinstance(status, Exception):
            raise status
        return {"sg_uploaded_movie": {"name": "m.mp4"} if self.movie else None,
                "sg_uploaded_movie_transcoding_status": status}

    def upload_thumbnail(self, entity_type, entity_id, path):
        self.log.append(("thumb", entity_type))


nap = lambda s: None
m = Movie([0, 0, 1])
check("wait_for_movie: waits while it's processing, done at 1",
      api.wait_for_movie(m, 99, step=0, sleep=nap) and m.asked == 3)
check("... a failed processing (below 0): no wait", api.wait_for_movie(Movie([-1]), 99, sleep=nap))
check("... no movie: no wait", api.wait_for_movie(Movie([0], movie=False), 99, sleep=nap))
check("... can't ask ShotGrid: no wait", api.wait_for_movie(Movie([RuntimeError("x")]), 99, sleep=nap))
m = Movie([None, None, 1])
check("... a status not set yet is waited for (a short while)",
      api.wait_for_movie(m, 99, step=0, sleep=nap) and m.asked == 3)
check("... still processing when time's up: False",
      api.wait_for_movie(Movie([0]), 99, wait=0.2, step=0.05) is False)

m = Movie([0, 0, 1])
plan = {"final": False}
api.upload_bordered_thumbnail(type("C", (), {"get_connection": staticmethod(lambda: m)})(),
                              plan, {"id": 99}, "Shot", 1736, frames)
check("in Maya: the border goes up straight away (no waiting)",
      m.log and m.log[0] == ("thumb", "Version") and m.asked == 0)
handoff.mark_worker()
m = Movie([0, 0, 1])
api.upload_bordered_thumbnail(type("C", (), {"get_connection": staticmethod(lambda: m)})(),
                              plan, {"id": 99}, "Shot", 1736, frames)
check("in a background worker: the border goes up after ShotGrid has processed the movie",
      m.log == [("status", 0), ("status", 0), ("status", 1), ("thumb", "Version"), ("thumb", "Shot")])
handoff._STATE["worker"] = False

print("%d/%d passed" % (sum(ok), len(ok)))
sys.stdout.flush()
os._exit(0 if all(ok) else 1)
