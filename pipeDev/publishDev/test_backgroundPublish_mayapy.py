r"""Headless test: Publish hands the upload to a background process
(publishTool_handoff, user 2026-12-11: "I am spending way to much time
waiting for publishes vs actually working").

    "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" pipeDev/publishDev/test_backgroundPublish_mayapy.py

H and scratch are throwaway folders in %TEMP%; ShotGrid is the test
sign-in's site (test.invalid) or a stand-in.

Checks: with the hand-off on, nothing reaches H while Maya waits; a real
background mayapy sends the files (scene last), removes the staging folder
and leaves a result; its version number is taken while it's on its way;
the ShotGrid step runs only after H; a send that fails publishes nothing.
"""
import os, sys, time, json, pickle, shutil, tempfile

import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(DEV, "publishDev"), os.path.join(DEV, "buildDev"),
                os.path.join(DEV, "storageDev")]
base = tempfile.mkdtemp(prefix="bgpub_")
os.environ["PIPE_PUBLISH_JOBS"] = os.path.join(base, "jobs")
import publishTool_api as api
import publishTool_camera as pcam
import publishTool_handoff as handoff
import pipeEnv

S, H = os.path.join(base, "S"), os.path.join(base, "H")
FILM = "NWF_SHF"
for root in (S, H):
    os.makedirs(os.path.join(root, FILM, "maya", "sequences", "SEQ010", "SEQ010_120", "scenes"))
    open(os.path.join(root, FILM, "maya", "sequences", "SEQ010", "SEQ010_120",
                      "workspace.mel"), "w").close()
with open(os.path.join(H, FILM, "pipeline.json"), "w") as f:
    f.write('{"shotgrid_project_id": 91}')
_cfg = os.path.join(base, "pipeline_config.json")
api._config_path = lambda: _cfg
api.set_root(api.SCRATCH, S)
api.save_config(dict(api.load_config(), h_drive_root=H, publish_as="scout"))
api.artist_name = lambda login: "Scout Test"
os.environ.pop(pipeEnv.VAR, None)
shot = os.path.join(S, FILM, "maya", "sequences", "SEQ010", "SEQ010_120")
results = []


def check(name, ok):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name)


def layout_scene():
    cmds.file(new=True, force=True)
    cmds.playbackOptions(minTime=1, maxTime=10)
    tr = cmds.rename(cmds.camera()[0], "layoutCam")
    cmds.setKeyframe(tr + ".tx", time=1, value=0)
    cmds.setKeyframe(tr + ".tx", time=10, value=10)
    scene = os.path.join(shot, "scenes", "layout.ma")
    cmds.file(rename=scene)
    cmds.file(save=True, type="mayaAscii")
    return cmds.ls(tr, long=True)[0], scene


def made(camera, scene):
    """A camera publish made with the hand-off on, up to handoff.finish."""
    plan = pcam.plan_camera(scene, H, S, camera=camera)
    plan["sg_shot"] = {"type": "Shot", "id": 2560, "code": "SEQ010_120"}
    plan["sg_task"] = None
    plan["frames_folder"] = os.path.join(shot, "images", "publish", "v%03d" % plan["version"])
    os.makedirs(plan["frames_folder"])
    open(os.path.join(plan["frames_folder"], "f.0001.jpg"), "w").close()
    plan["audio"] = plan["movie_warning"] = None
    with handoff.enabled():
        with api.Staged(plan, H, S, last=[plan["dest"]]):
            pcam.export_camera(camera, plan, 1, 10, scene, ())
    return plan


def tail(plan, label):
    return {"label": label, "entity_type": "Shot", "entity_id": 2560,
            "files": [os.path.join(plan["frames_folder"], "f.0001.jpg")], "notes": "n",
            "fps": 24, "audio_offset": 0.0, "rvio": "", "project": shot}


staging = os.path.join(S, api.STAGING_FOLDER)
cam, scene = layout_scene()
plan = made(cam, scene)
check("hand-off on: nothing on H when the files are made",
      not os.path.exists(plan["dest"]) and plan["version"] == 1)
check("... they wait in the staging folder on scratch",
      plan.get("_staged") and os.path.isdir(plan["_staged"]["stage"])
      and plan["_staged"]["stage"].startswith(staging))
check("... and the plan points at H again", plan["dest"].startswith(H))

# 1. A real background process (mayapy), as the Publish window starts it.
stage1 = plan["_staged"]["stage"]
with handoff.enabled():
    out = handoff.finish(plan, tail(plan, "SEQ010_120 cam"))
job = out.get("queued")
check("finish hands it off and returns at once", job and "sent" not in out)
cam, scene = layout_scene()
nxt = pcam.plan_camera(scene, H, S, camera=cam)
check("publishing again while it's on its way gets the next version", nxt["version"] == 2)

done, waited = None, 0
while done is None and waited < 180:
    time.sleep(1)
    waited += 1
    done = handoff.result(job)
print("    background result after %ds: %s" % (waited, json.dumps(done)[:600] if done else None))
check("the background publish leaves a result", done is not None)
check("... the files are on H, scene included", os.path.isfile(plan["dest"])
      and os.path.isfile(plan["keys_dest"]))
check("... the staging folder is gone", not os.path.isdir(stage1))
check("... ShotGrid (test.invalid) failed after H, and it says the files are saved",
      done and not done["ok"] and "saved to the H drive" in done["failures"][0])
check("... and nothing is pending any more", handoff.pending_names(
    os.path.dirname(plan["dest"])) == [])
handoff.forget(job)
check("forget tidies the job's files", not [n for n in os.listdir(handoff.jobs_dir())
                                            if n.startswith(job)])

# 2. The ShotGrid step, in-process with a stand-in ShotGrid.
calls = []


class FakeConn(object):
    def update(self, *a):
        calls.append(("update",) + a)


class FakeSG(object):
    def upload_playblast(self, entity_type, entity_id, folder, files=None, notes=None, fps=None,
                         rvio_path=None, machine_diagnostic=None):
        calls.append(("upload", entity_type, entity_id, os.path.exists(nxt_plan["dest"])))
        return {"type": "Version", "id": 77}

    def get_connection(self):
        return FakeConn()


api._shotgrid = lambda: FakeSG()
nxt_plan = made(cam, scene)
nxt_plan["sg_task"] = {"type": "Task", "id": 9, "content": "Layout"}
pkl_base = os.path.join(handoff.jobs_dir(), "Ptest-ok")
staged = nxt_plan.pop("_staged")
with open(pkl_base + ".pkl", "wb") as f:
    pickle.dump({"plan": nxt_plan, "tail": tail(nxt_plan, "v2"), "staged": staged}, f)
with open(pkl_base + ".job.json", "w") as f:
    json.dump({"id": "Ptest-ok", "label": "v2", "status": "queued", "h_paths": [nxt_plan["dest"]],
               "pid": os.getpid(), "updated": time.time()}, f)
check("a queued job holds its version", nxt_plan["version"] == 2 and pcam.plan_camera(
    scene, H, S, camera=cam)["version"] == 3)
res = handoff.run_job(pkl_base + ".pkl")
check("the job sends, then makes the Version (the scene was on H first)",
      calls and calls[0][0] == "upload" and calls[0][3] is True)
check("... links it to its task", ("update", "Version", 77, {"sg_task": {"type": "Task", "id": 9}})
      in calls)
check("... and says it's published", res["ok"] and "published v002" in res["lines"][0])
check("... the frames are cleared", not os.path.isdir(nxt_plan["frames_folder"]))

# 3. A send that fails publishes nothing (someone took the version first).
p3 = made(cam, scene)
staged = p3.pop("_staged")
os.makedirs(os.path.dirname(p3["keys_dest"]), exist_ok=True)
open(p3["keys_dest"], "w").close()           # already on H
pkl_base = os.path.join(handoff.jobs_dir(), "Ptest-fail")
with open(pkl_base + ".pkl", "wb") as f:
    pickle.dump({"plan": p3, "tail": tail(p3, "v3"), "staged": staged}, f)
calls[:] = []
res = handoff.run_job(pkl_base + ".pkl")
check("a failed send: nothing published, and it says so",
      not res["ok"] and "nothing published" in res["lines"][0] and not calls
      and not os.path.exists(p3["dest"]))
check("... its staging folder and frames are cleared",
      not os.path.isdir(staged["stage"]) and not os.path.isdir(p3["frames_folder"]))

# 4. Hand-off off (headless, tests): publishes inline as before.
calls[:] = []
p4 = pcam.plan_camera(scene, H, S, camera=cam)
with api.Staged(p4, H, S, last=[p4["dest"]]):
    pcam.export_camera(cam, p4, 1, 10, scene, ())
check("hand-off off: Staged sends straight away", os.path.isfile(p4["dest"])
      and "_staged" not in p4)

shutil.rmtree(base, ignore_errors=True)
passed = sum(ok for _, ok in results)
print("\n%d/%d passed" % (passed, len(results)))
sys.exit(0 if passed == len(results) else 1)
