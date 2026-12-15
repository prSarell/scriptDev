"""
renderSub publishes in the background (user, 2026-12-13: a 2,839-frame
render held Maya for 7 hours on Drive). Publish hands the version to
Scout's worker and returns at once; Maya reports when it's done.

A stand-in worker (a real mayapy that writes the result file a little
later) keeps the real H drive and ShotGrid out of it; test_scout covers the
real worker.

    mayapy test_renderSubBackground_mayapy.py
"""

import os
import sys
import json
import time
import shutil
import tempfile
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
for sub in ("lightingDev", "publishDev", "scoutDev", "storageDev", "pipeEnvDev", "cameraDev",
            "projectDev", "buildDev"):
    if os.path.isdir(os.path.join(PIPE, sub)):
        sys.path.insert(0, os.path.join(PIPE, sub))
os.environ["SCOUT_HOME"] = tempfile.mkdtemp(prefix="rsbg_scout_")

import maya.standalone
maya.standalone.initialize()

import renderSub_ui as ui
import scout_api

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


said, shown = [], []


class FakeCmds(object):
    """renderSub_ui's cmds calls that need Maya's window, recorded instead."""
    def __getattr__(self, name):
        import maya.cmds as real
        return getattr(real, name)

    def scrollField(self, *a, **k):
        shown.append(("notes", k.get("text")))

    def text(self, *a, **k):
        shown.append(("status", k.get("label")))

    def inViewMessage(self, *a, **k):
        shown.append(("message", k.get("amg")))

    def window(self, *a, **k):
        return False


ui.cmds = FakeCmds()
ui._say = lambda message: said.append(message)

# A stand-in worker: waits, then writes the result file (and leaves a log).
fake_py = os.path.join(os.environ["SCOUT_HOME"], "fake_worker.py")
with open(fake_py, "w") as f:
    f.write("import sys, json, time\n"
            "time.sleep(float(sys.argv[2]))\n"
            "json.dump(json.loads(sys.argv[3]), open(sys.argv[1], 'w'))\n")
started = []


def fake_start(maya, action, folder, notes="", movie_only=False, delay=4.0, out=None):
    work = os.path.join(scout_api.home(), "work")
    os.makedirs(work, exist_ok=True)
    result = os.path.join(work, "%d.json" % len(started))
    open(result[:-5] + ".log", "w").write("worker output\n")
    out = out or {"ok": True, "message": "%s published" % os.path.basename(folder)}
    proc = subprocess.Popen([sys.executable, fake_py, result, str(delay), json.dumps(out)])
    started.append((maya, action, folder, notes, movie_only))
    return proc, result


class FakeWindow(object):
    w = {"notes": "notes", "status": "status"}
    refreshed = 0

    def refresh(self):
        FakeWindow.refreshed += 1


scratch = tempfile.mkdtemp(prefix="rsbg_scratch_")
folder = os.path.join(scratch, "e131988_render_v001")
os.makedirs(folder)
json.dump({"maya": "2027", "version": "e131988_render_v001"},
          open(os.path.join(folder, "render.json"), "w"))
scout_api.start_worker = fake_start
win = FakeWindow()

# --- Publish gives Maya back at once ------------------------------------------
t = time.time()
ui.RenderSubUI.publish_version(win, folder, "my notes")
check("publish returns straight away (the worker does the sending)", time.time() - t < 2.0)
check("the worker gets the version's folder, notes and Maya version",
      started and started[0][2] == folder and started[0][3] == "my notes"
      and started[0][0] == "2027" and started[0][1] == scout_api.PUBLISH)
check("Maya says it's on its way, and clears the notes box",
      any(k == "message" and "background" in (v or "") for k, v in shown)
      and ("notes", "") in shown)
check("while it runs, it's publishing", ui.publishing(folder))

# --- a second Publish of the same version is refused -------------------------
ui_cls = ui.RenderSubUI
ui_cls.publish_version(win, folder, "again")
check("a second Publish of it is refused while the first runs",
      len(started) == 1 and said and "already on its way" in said[-1])

# --- in the Render Queue: refused --------------------------------------------
real_folders = ui._QUEUE.folders
ui._QUEUE.folders = lambda: [os.path.join(scratch, "queued_v002")]
ui_cls.publish_version(win, os.path.join(scratch, "queued_v002"), "")
check("a version still in the Render Queue is refused", "Render Queue" in said[-1])
ui._QUEUE.folders = real_folders

# --- the timer reports it when it's done -------------------------------------
check("not reported before it's done", ui._check_publishes() is None and ui._PUBLISHING)
deadline = time.time() + 60
while ui.publishing(folder) and time.time() < deadline:
    time.sleep(0.5)
shown[:] = []
n_said = len(said)
ui._check_publishes()
check("done: Maya says it's on H and ShotGrid, no dialog for a clean one",
      any(k == "message" and "H drive and ShotGrid" in (v or "") for k, v in shown)
      and len(said) == n_said and not ui._PUBLISHING)
work = os.path.join(scout_api.home(), "work")
check("a clean one's result and log are cleared", not os.listdir(work))

# --- a failure gets a dialog and keeps its log --------------------------------
scout_api.start_worker = lambda maya, action, f, notes="", movie_only=False: fake_start(
    maya, action, f, notes, delay=0.5,
    out={"ok": False, "message": "Copying the publish to the H drive failed"})
ui_cls.publish_version(win, folder, "")
deadline = time.time() + 60
while ui.publishing(folder) and time.time() < deadline:
    time.sleep(0.5)
ui._check_publishes()
check("a failure is shown in a dialog", said and "H drive failed" in said[-1])
check("... and its log stays for a look", any(n.endswith(".log") for n in os.listdir(work)))

# --- a worker that dies without a result says so ------------------------------
def dies(maya, action, f, notes="", movie_only=False):
    work_ = os.path.join(scout_api.home(), "work")
    return subprocess.Popen([sys.executable, "-c", "raise SystemExit(3)"]), \
        os.path.join(work_, "never.json")
scout_api.start_worker = dies
ui_cls.publish_version(win, folder, "")
deadline = time.time() + 60
while ui.publishing(folder) and time.time() < deadline:
    time.sleep(0.5)
ui._check_publishes()
check("a worker that stops without a result: Maya says so, pointing at Scout",
      "stopped without saying why" in said[-1] and "Scout" in said[-1])

# --- movie only goes to the worker, and Maya says ShotGrid only ---------------
scout_api.start_worker = lambda maya, action, f, notes="", movie_only=False: fake_start(
    maya, action, f, notes, movie_only, delay=0.5,
    out={"ok": True, "movie_only": True, "message": "movie went to ShotGrid"})
shown[:] = []
ui_cls.publish_version(win, folder, "", True)
check("movie only is passed to the worker", started[-1][4] is True)
check("... Maya says it's on its way to ShotGrid (movie only)",
      any(k == "message" and "background" in (v or "") for k, v in shown))
deadline = time.time() + 60
while ui.publishing(folder) and time.time() < deadline:
    time.sleep(0.5)
shown[:] = []
ui._check_publishes()
check("... and when it's done, that it's on ShotGrid (movie only)",
      any(k == "message" and "movie only" in (v or "") for k, v in shown))

# --- the timer keeps running while a publish is out ---------------------------
check("the tick checks publishes (renderSub's timer stays on for them)",
      "_check_publishes()" in open(ui.__file__.replace(".pyc", ".py")).read())

shutil.rmtree(scratch, ignore_errors=True)
shutil.rmtree(os.environ["SCOUT_HOME"], ignore_errors=True)
print("%d/%d passed" % (sum(ok), len(ok)))
os._exit(0 if all(ok) else 1)
