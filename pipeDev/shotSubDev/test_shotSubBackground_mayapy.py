r"""Headless test: shotSub's ShotGrid upload runs in the background (user,
2026-12-13: "any publish process that can be better handled by a
background process ... will be worth fixing, in shotsub").

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/shotSubDev/test_shotSubBackground_mayapy.py

publishTool_handoff.queue_call runs shotSub.upload_version in its own
mayapy; Maya watches for the result. ShotGrid is the test sign-in's site
(test.invalid, so a real upload fails) or a stand-in. Throwaway folders in
%TEMP%.
"""
import os, sys, json, time, shutil, tempfile

import maya.standalone
maya.standalone.initialize()

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEV = os.path.join(ROOT, "pipeDev")
sys.path[:0] = [os.path.join(ROOT, "shelfDev", "mpAnim", "tools"),
                os.path.join(DEV, "publishDev"), os.path.join(DEV, "storageDev"),
                os.path.join(DEV, "buildDev")]
base = tempfile.mkdtemp(prefix="ssbg_")
os.environ["PIPE_PUBLISH_JOBS"] = os.path.join(base, "jobs")
import publishTool_handoff as handoff
import shotSub
import shotgridConnect

results = []


def check(name, ok):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name)


said = []


class FakeCmds(object):
    def __getattr__(self, name):
        import maya.cmds as real
        return getattr(real, name)

    def inViewMessage(self, **k):
        said.append(("message", k.get("amg")))

    def confirmDialog(self, **k):
        said.append(("dialog", k.get("message")))

    def window(self, *a, **k):
        return False


shotSub.cmds = FakeCmds()
log_path = os.path.join(base, "publish_log.json")
upload = dict(entity_type="Shot", entity_id=7, version_folder=os.path.join(base, "SEQ010_010_v003"),
              files=[], movie_path=None, thumbnail_path=None, notes="blocking", fps=24)

# --- in this process, with a stand-in ShotGrid -----------------------------------
real_upload = shotgridConnect.upload_playblast
sent = []
shotgridConnect.upload_playblast = lambda **k: sent.append(k) or {"id": 55}
out = shotSub.upload_version(log_path, "SEQ010_010_v003", upload, task_label="Animation")
check("upload_version: ShotGrid gets the upload as shotSub built it",
      sent and sent[0]["entity_id"] == 7 and sent[0]["notes"] == "blocking")
check("... and says it's published, for the task",
      out["ok"] and out["sg_version_id"] == 55 and "Animation" in out["lines"][0])
log = json.load(open(log_path))
check("... and records it in the shot's publish log itself (Maya may be closed)",
      log.get("SEQ010_010_v003", {}).get("sg_version_id") == 55)

shotgridConnect.upload_playblast = lambda **k: {"id": 56, "movie_problem": "rvio missing"}
out = shotSub.upload_version(log_path, "SEQ010_010_v004", upload)
check("a movie problem comes back as a warning", out["ok"] and "rvio missing" in out["warnings"][0])


def boom(**k):
    raise RuntimeError("ShotGrid is down")
shotgridConnect.upload_playblast = boom
out = shotSub.upload_version(log_path, "SEQ010_010_v005", upload)
check("a failed upload: not ok, says why, not marked published",
      not out["ok"] and "ShotGrid is down" in out["failures"][0]
      and "SEQ010_010_v005" not in json.load(open(log_path)))
shotgridConnect.upload_playblast = real_upload

# --- reporting ---------------------------------------------------------------------
said[:] = []
shotSub._report({"ok": True, "lines": ["v003 published to ShotGrid."], "warnings": []})
check("a clean one: a message, no dialog", said and said[0][0] == "message")
said[:] = []
shotSub._report({"ok": False, "lines": ["failed"], "failures": ["failed"], "warnings": []})
check("a failure: a dialog", said and said[0][0] == "dialog")

# --- a real background mayapy -------------------------------------------------------
t = time.time()
job_id = handoff.queue_call("shotSub SEQ010_010_v006", "shotSub.upload_version",
                            dict(log_path=log_path, version_name="SEQ010_010_v006", upload=upload),
                            kind=shotSub.JOB_KIND)
check("queue_call hands it off straight away", time.time() - t < 5)
check("it's shotSub's job, not the Publish window's",
      job_id in [j for j, _ in handoff.unreported(shotSub.JOB_KIND)]
      and job_id not in [j for j, _ in handoff.unreported()])
shotSub._watch(job_id, "SEQ010_010_v006")
said[:] = []
deadline = time.time() + 240
while shotSub._JOBS and time.time() < deadline:
    shotSub._check_jobs()
    time.sleep(1)
check("the watcher sees it finish and reports it",
      not shotSub._JOBS and said)
check("... the test site isn't a real ShotGrid, so it failed, with a dialog saying so",
      said and said[0][0] == "dialog" and "SEQ010_010_v006" in (said[0][1] or ""))
check("... not marked published", "SEQ010_010_v006" not in json.load(open(log_path)))
check("... and its job files are tidied", not [n for n in os.listdir(handoff.jobs_dir())
                                                if n.startswith(job_id)])

shutil.rmtree(base, ignore_errors=True)
print("%d/%d passed" % (sum(results), len(results)))
os._exit(0 if all(results) else 1)
