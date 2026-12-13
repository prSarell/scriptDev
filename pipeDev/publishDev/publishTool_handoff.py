"""
publishTool_handoff.py: Publish gives Maya back as soon as the files are
made (user, 2026-12-11: "I am spending way to much time waiting for
publishes vs actually working").

Everything that needs Maya happens in Maya as before: the checks, the
playblast, watching the movie, exporting the files into the staging folder
on scratch. Then, instead of waiting while they go to H and ShotGrid, the
publish is handed to a background process (mayapy, without Maya) that:

    1. sends the staging folder to H (hfs.send: added and locked, the scene
       last; a failure takes back everything sent, so nothing half-sent
       stays on H; Scout lists its progress like a render),
    2. then, and only then, makes the ShotGrid Version (movie, bordered
       thumbnail, task link; Animation: the shot's roll and the edit's
       movie copy),
    3. clears the frames and the staging folder, and leaves a result that
       Maya shows when it's done.

"Done" still means on H for everyone (pipeDev/CLAUDE.md 3): Publish says
the files are on their way, Scout and the message at the end say when
they're there. The process doesn't belong to Maya, so closing Maya doesn't
stop it.

Until a handed-off publish is on H, its version number is taken
(pending_names): publishing again straight away gets the next one.

Headless callers and tests publish as before (inline): only the Publish
window turns the hand-off on (enabled()).

Other tools hand off the same way with queue_call (2026-12-13, shotSub's
ShotGrid upload: "any publish process that can be better handled by a
background process ... will be worth fixing"): a "module.function" and its
keyword arguments, run in the background; it returns the result dict
({"ok", "lines", "failures", "warnings", ...}).
"""

import os
import sys
import json
import time
import pickle
import shutil
import traceback
import subprocess

JOBS = "publishJobs"            # beside Scout's renders and uploads
_STATE = {"enabled": False, "worker": False}
QUEUED, SENDING, DONE, FAILED = "queued", "sending", "done", "failed"


class enabled(object):
    """with enabled(): publishes inside hand off to the background."""

    def __enter__(self):
        self.was = _STATE["enabled"]
        _STATE["enabled"] = True
        return self

    def __exit__(self, *exc):
        _STATE["enabled"] = self.was
        return False


def is_enabled():
    return _STATE["enabled"]


def mark_worker():
    """This process is a background worker (this one, or Scout's): it may
    wait on ShotGrid without holding anyone up."""
    _STATE["worker"] = True


def in_worker():
    return _STATE["worker"]


def jobs_dir():
    """%LOCALAPPDATA%\\scout\\publishJobs (PIPE_PUBLISH_JOBS for tests)."""
    if os.environ.get("PIPE_PUBLISH_JOBS"):
        return os.environ["PIPE_PUBLISH_JOBS"]
    import hfs
    return os.path.join(os.path.dirname(hfs.uploads_dir()), JOBS)


def _write_json(path, data):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # query limited
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259            # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


# ---------------------------------------------------------------------------
# Version numbers taken by publishes still on their way
# ---------------------------------------------------------------------------

def pending():
    """The manifests of handed-off publishes not yet finished on this
    machine. One whose process has gone (crashed, machine restarted) no
    longer holds anything after a minute."""
    folder = jobs_dir()
    found = []
    if not os.path.isdir(folder):
        return found
    for name in os.listdir(folder):
        if not name.endswith(".job.json"):
            continue
        data = _read_json(os.path.join(folder, name))
        if not data or data.get("status") in (DONE, FAILED):
            continue
        if data.get("pid") and not _alive(data["pid"]) \
                and time.time() - data.get("updated", 0) > 60:
            continue
        found.append(data)
    return found


def pending_names(folder):
    """File names a pending publish will add to folder on H (so their
    version numbers are taken)."""
    target = os.path.normcase(os.path.normpath(folder))
    names = []
    for job in pending():
        for path in job.get("h_paths") or ():
            if os.path.normcase(os.path.dirname(os.path.normpath(path))) == target:
                names.append(os.path.basename(path))
    return names


# ---------------------------------------------------------------------------
# After the files are made: hand off, or finish here
# ---------------------------------------------------------------------------

def finish(plan, tail):
    """The end of every Maya publish (asset, camera, anim, lighting), once
    the files are made in the staging folder (api.Staged).

    tail: what the ShotGrid step needs, worked out in Maya:
        label, entity_type, entity_id, files, notes, fps, audio_offset,
        rvio, project (whose images folder holds the frames),
        task_warning (said when there's no task to link to),
        after ("module.function" run with the plan once ShotGrid has it).

    Handed off (the Publish window): returns the plan with plan['queued']
    (the job's id) and nothing sent yet. Otherwise sends and finishes here,
    as before."""
    staged = plan.pop("_staged", None)
    if staged and is_enabled():
        try:
            plan["queued"] = queue(plan, tail, staged)
            return plan
        except Exception as e:      # noqa: BLE001 (can't hand off: publish here, as before)
            plan.setdefault("warnings", []).append(
                "Publish couldn't run in the background, so Maya waited for it: %s" % e)
    if staged:
        send_staged(plan, staged, tail.get("project"))
    return run_tail(plan, tail)


def send_staged(plan, staged, project=None):
    """Send a staging folder to H, then remove it. On a failure nothing
    stays on H (hfs.send takes it back), the frames go too, and
    PublishError says so."""
    import publishTool_api as api
    try:
        plan["sent"] = api.send_to_h(staged["stage"], staged["h_root"], staged["last"],
                                     staged["about"])
    except Exception:
        if project and plan.get("frames_folder"):
            api.remove_frames(plan["frames_folder"], project)
        raise
    finally:
        api._discard(staged["stage"])
    return plan["sent"]


def run_tail(plan, tail):
    """The ShotGrid Version, once the files are on H. A failure here is
    plan['sg_error']: the files are already published."""
    import publishTool_api as api
    plan["sg_version"] = plan["sg_error"] = None
    try:
        plan["sg_version"] = api.upload_with_audio(
            api._shotgrid(), plan, plan.get("audio"), tail.get("audio_offset", 0.0),
            tail["entity_type"], tail["entity_id"], plan["frames_folder"],
            files=tail.get("files"), notes=tail.get("notes", ""), fps=tail.get("fps", 24),
            rvio_path=tail.get("rvio"), machine_diagnostic=plan.get("movie_warning"))
    except Exception as e:     # files already on the H drive; report, don't lose them
        plan["sg_error"] = str(e)
        return plan
    if plan.get("sg_task"):
        api.link_version_to_task(plan, plan["sg_task"])
    elif tail.get("task_warning"):
        plan.setdefault("warnings", []).append(tail["task_warning"])
    if tail.get("after"):
        module, func = tail["after"].rsplit(".", 1)
        __import__(module)
        getattr(sys.modules[module], func)(plan)
    if not api.note_no_movie(plan):
        # ShotGrid has the movie now: the frames on scratch aren't needed.
        api.remove_frames(plan["frames_folder"], tail["project"])
    return plan


def describe(plan, label):
    """What the Publish window says about one publish: (lines, failures,
    warnings, ok). Shared by Maya (inline) and the background process."""
    lines, failures, warnings, ok = [], [], [], True
    version = "v%03d (%s)" % (plan["version"], plan["login"])
    if plan.get("camera_plan"):
        version += ", camera v%03d" % plan["camera_plan"]["version"]
    if plan.get("sg_error"):
        lines.append("%s: %s saved to the H drive, but the ShotGrid upload failed:\n  %s"
                     % (label, version, plan["sg_error"]))
        failures.append("%s — %s saved to the H drive, but the ShotGrid upload failed:\n%s"
                        % (label, version, plan["sg_error"]))
        ok = False
    else:
        entity = plan.get("sg_asset") or plan.get("sg_shot") or {}
        lines.append("%s: published %s to the H drive and ShotGrid (%s)"
                     % (label, version, entity.get("code", "")))
    for warning in plan.get("warnings") or []:
        lines.append("  " + warning)
    if plan.get("movie_warning"):
        lines.append("  " + plan["movie_warning"])
        warnings.append("%s — %s is published, but:\n%s" % (label, version, plan["movie_warning"]))
        ok = False
    return lines, failures, warnings, ok


# ---------------------------------------------------------------------------
# The hand-off (in Maya)
# ---------------------------------------------------------------------------

def find_mayapy():
    """mayapy beside this Maya (or $MAYAPY), "" if there isn't one."""
    exe = "mayapy.exe" if os.name == "nt" else "mayapy"
    candidates = [os.environ.get("MAYAPY", ""),
                  os.path.join(os.path.dirname(sys.executable), exe)]
    if os.environ.get("MAYA_LOCATION"):
        candidates.append(os.path.join(os.environ["MAYA_LOCATION"], "bin", exe))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return ""


def queue(plan, tail, staged):
    """Save the job and start its process. Returns the job's id."""
    mayapy = find_mayapy()
    if not mayapy:
        raise RuntimeError("mayapy wasn't found beside Maya")
    folder = jobs_dir()
    if not os.path.isdir(folder):
        os.makedirs(folder)
    job_id = "P%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), os.urandom(2).hex())
    base = os.path.join(folder, job_id)
    h_paths = []
    for dirpath, _, names in os.walk(staged["stage"]):
        for name in names:
            src = os.path.join(dirpath, name)
            h_paths.append(os.path.join(staged["h_root"], os.path.relpath(src, staged["stage"])))
    payload = {"plan": plan, "tail": tail, "staged": staged, "sys_path": list(sys.path),
               "env": _worker_env()}
    data = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)    # fails before any file
    with open(base + ".pkl", "wb") as f:
        f.write(data)
    manifest = {"id": job_id, "label": tail.get("label", ""), "status": QUEUED,
                "version": plan.get("version"), "login": plan.get("login"),
                "h_paths": h_paths, "pid": None, "updated": time.time(),
                "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _write_json(base + ".job.json", manifest)
    try:
        manifest["pid"] = _spawn(mayapy, base)
    except Exception:
        for ext in (".pkl", ".job.json"):
            try:
                os.remove(base + ext)
            except OSError:
                pass
        raise
    manifest["updated"] = time.time()
    _write_json(base + ".job.json", manifest)
    return job_id


def queue_call(label, call, kwargs, kind="call"):
    """Run call ("module.function") with kwargs in the background, as a
    publish is. kind names the tool (its window reports its own jobs:
    unreported(kind)). Returns the job's id."""
    mayapy = find_mayapy()
    if not mayapy:
        raise RuntimeError("mayapy wasn't found beside Maya")
    folder = jobs_dir()
    if not os.path.isdir(folder):
        os.makedirs(folder)
    job_id = "C%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), os.urandom(2).hex())
    base = os.path.join(folder, job_id)
    data = pickle.dumps({"call": call, "kwargs": kwargs, "sys_path": list(sys.path),
                         "env": _worker_env()}, protocol=pickle.HIGHEST_PROTOCOL)
    with open(base + ".pkl", "wb") as f:
        f.write(data)
    manifest = {"id": job_id, "label": label, "kind": kind, "status": QUEUED, "h_paths": [],
                "pid": None, "updated": time.time(),
                "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _write_json(base + ".job.json", manifest)
    try:
        manifest["pid"] = _spawn(mayapy, base)
    except Exception:
        for ext in (".pkl", ".job.json"):
            try:
                os.remove(base + ext)
            except OSError:
                pass
        raise
    manifest["updated"] = time.time()
    _write_json(base + ".job.json", manifest)
    return job_id


def call(name, kwargs):
    """Run "module.function"(**kwargs): the job queue_call saved."""
    module, func = name.rsplit(".", 1)
    __import__(module)
    return getattr(sys.modules[module], func)(**kwargs)


def _worker_env():
    """What the process needs from this Maya: where the Google Drive
    sign-in is (Maya's prefs, which mayapy can't ask for)."""
    env = {}
    try:
        import gdrive
        env["PIPE_GDRIVE_DIR"] = gdrive.settings_dir()
    except Exception:       # noqa: BLE001 (no cloud H on this machine)
        pass
    return env


def _spawn(mayapy, base):
    env = dict(os.environ, MAYA_SKIP_USERSETUP_PY="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONHOME", None)
    log = open(base + ".log", "w", encoding="utf-8")
    args = [mayapy, os.path.abspath(__file__).replace(".pyc", ".py"), base + ".pkl"]
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
                  cwd=os.path.dirname(base), close_fds=True)
    try:
        if os.name == "nt":
            # Its own process, no window, and not closed with Maya.
            flags = 0x08000000 | 0x00000200          # CREATE_NO_WINDOW | NEW_PROCESS_GROUP
            try:
                proc = subprocess.Popen(args, creationflags=flags | 0x01000000, **kwargs)
            except OSError:                          # Maya's job doesn't allow breakaway
                proc = subprocess.Popen(args, creationflags=flags, **kwargs)
        else:
            proc = subprocess.Popen(args, start_new_session=True, **kwargs)
    finally:
        log.close()
    return proc.pid


# ---------------------------------------------------------------------------
# Finished publishes (Maya asks; the Publish window's watcher)
# ---------------------------------------------------------------------------

def result(job_id):
    """The finished job's result dict, or None while it's still going
    (a job whose process died says so)."""
    base = os.path.join(jobs_dir(), job_id)
    done = _read_json(base + ".result.json")
    if done:
        return done
    manifest = _read_json(base + ".job.json")
    if manifest and manifest.get("pid") and not _alive(manifest["pid"]) \
            and time.time() - manifest.get("updated", 0) > 10:
        # Gone without a result: read its log for why.
        log = ""
        try:
            with open(base + ".log", encoding="utf-8", errors="replace") as f:
                log = f.read()[-1500:]
        except OSError:
            pass
        text = ("%s: the background publish stopped without finishing. Check Build for what "
                "reached H, then publish again.\n%s" % (manifest.get("label", job_id), log))
        return {"id": job_id, "label": manifest.get("label", ""), "ok": False,
                "lines": [text], "failures": [text], "warnings": []}
    return None if manifest else {"id": job_id, "ok": False, "lines": [], "failures": [],
                                  "warnings": [], "gone": True}


def unreported(kind="publish"):
    """[(job id, label)] of this kind of job on this machine that Maya
    hasn't shown yet (the Publish window's: kind "publish")."""
    folder = jobs_dir()
    if not os.path.isdir(folder):
        return []
    found = []
    for name in sorted(os.listdir(folder)):
        if name.endswith(".job.json"):
            data = _read_json(os.path.join(folder, name)) or {}
            if data.get("kind", "publish") == kind:
                found.append((name[:-len(".job.json")], data.get("label", "")))
    return found


def forget(job_id):
    """Tidy a finished job's files (its result has been shown)."""
    base = os.path.join(jobs_dir(), job_id)
    for ext in (".result.json", ".job.json", ".pkl", ".log"):
        try:
            os.remove(base + ext)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# The background process (mayapy publishTool_handoff.py <job>.pkl)
# ---------------------------------------------------------------------------

def run_job(pkl):
    mark_worker()
    base = pkl[:-len(".pkl")]
    manifest = _read_json(base + ".job.json") or {}
    manifest.update(pid=os.getpid(), status=SENDING, updated=time.time())
    _write_json(base + ".job.json", manifest)
    label = manifest.get("label", "")
    outcome = {"id": os.path.basename(base), "label": label}
    try:
        with open(pkl, "rb") as f:
            payload = pickle.load(f)
        if payload.get("call"):
            outcome.update(ok=False, lines=[], failures=[], warnings=[])
            outcome.update(call(payload["call"], payload.get("kwargs") or {}) or {})
        else:
            outcome.update(_publish(payload, label))
    except Exception:       # noqa: BLE001 (always leave a result for Maya)
        text = "%s: the background publish failed:\n%s" % (label, traceback.format_exc())
        outcome.update(ok=False, lines=[text], failures=[text], warnings=[])
    outcome["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write_json(base + ".result.json", outcome)
    manifest.update(status=DONE if outcome.get("ok") else FAILED, updated=time.time())
    _write_json(base + ".job.json", manifest)
    try:
        os.remove(pkl)
    except OSError:
        pass
    print("\n".join(outcome.get("lines") or []))
    return outcome


def _publish(payload, label):
    """A Publish window job: send to H, then ShotGrid."""
    plan, tail, staged = payload["plan"], payload["tail"], payload["staged"]
    try:
        send_staged(plan, staged, tail.get("project"))
    except Exception as e:
        text = "%s: FAILED — nothing published:\n  %s" % (label, e)
        return dict(ok=False, lines=[text], warnings=[],
                    failures=["%s — nothing published:\n%s" % (label, e)])
    run_tail(plan, tail)
    lines, failures, warnings, ok = describe(plan, label)
    return dict(ok=ok, lines=lines, failures=failures, warnings=warnings)


def _main(pkl):
    # The paths and settings Maya had, before the pipe is imported.
    with open(pkl, "rb") as f:
        payload = pickle.load(f)
    for path in reversed(payload.get("sys_path") or []):
        if path and path not in sys.path:
            sys.path.insert(0, path)
    os.environ.update(payload.get("env") or {})
    # The thumbnail border is drawn with Qt: it needs an application.
    try:
        from PySide6 import QtGui
        if QtGui.QGuiApplication.instance() is None:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            _main.app = QtGui.QGuiApplication([])
    except Exception:       # noqa: BLE001 (no border; never a failed publish)
        pass
    import publishTool_handoff as handoff     # the pipe's copy, as Maya imports it
    outcome = handoff.run_job(pkl)
    sys.exit(0 if outcome.get("ok") else 1)


if __name__ == "__main__":
    _main(sys.argv[1])
