# Scout's controls for uploads to H (user, 2026-12-13: "we need to be able
# to" kill, pause or restart publishes; "when you kill an upload you get a
# pop up asking if you want to keep or delete the uploaded frames"). Real
# sends to a plain-file H, slowed down so there's time to press the buttons;
# the workers are stand-ins. Run: mayapy test_scoutUploadControls_mayapy.py
import sys, os, json, glob, time, shutil, tempfile, threading
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.normpath(os.path.join(HERE, sub)) for sub in
                ("", "../lightingDev", "../publishDev", "../buildDev", "../storageDev")]
os.environ["SCOUT_HOME"] = tempfile.mkdtemp(prefix="scout_controls_")
# No maya.standalone: Scout runs outside Maya.
import scout_api as api
import scout_worker
rs = api.rs
hfs = rs.hfs
ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

tmp = tempfile.mkdtemp(prefix="scout_controls_h_")
H = os.path.join(tmp, "H")
film = os.path.join(tmp, "scratch", "NWF_SHF")
render = os.path.join(film, "maya", "sequences", "SEQ010", "SEQ010_010", "images", "lighting",
                      "e1", "e1_render_v001")
os.makedirs(render)
rs.write_info(render, {"version": "e1_render_v001", "maya": "2027"})
frames = []
for i in range(10):
    path = os.path.join(render, "f.%04d.exr" % (1001 + i))
    with open(path, "wb") as f:
        f.write(os.urandom(1000))
    frames.append(path)
dest = os.path.join(H, "NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_010", "images",
                    "lighting", "e1", "e1_render_v001")
pairs = [(f, os.path.join(dest, os.path.basename(f))) for f in frames]
restart = {"how": "render", "folder": render, "notes": "rim too hot", "maya": "2027", "dest": dest}

real_copy = shutil.copy2
shutil.copy2 = lambda a, b: (time.sleep(0.4), real_copy(a, b))[1]     # hfs's copies, slowed


def start(kind="render publish"):
    """Send pairs in a thread; returns (thread, its outcome dict, upload id)."""
    before = set(glob.glob(os.path.join(hfs.uploads_dir(), "U*.json")))
    out = {}

    def run():
        try:
            out["sent"] = hfs.send(pairs, stats={"root": H, "kind": kind, "login": "e1",
                                                  "restart": restart if kind == "render publish"
                                                  else None})
        except Exception as e:      # noqa: BLE001
            out["error"] = e
    t = threading.Thread(target=run)
    t.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        new = set(glob.glob(os.path.join(hfs.uploads_dir(), "U*.json"))) - before
        if new:
            return t, out, os.path.basename(new.pop())[:-5]
        time.sleep(0.05)
    raise RuntimeError("no progress file")


def live(uid):
    with open(os.path.join(hfs.uploads_dir(), uid + ".json")) as f:
        return json.load(f)


def wait(cond, seconds=15):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.1)
    return False


def on_h():
    return sorted(os.listdir(dest)) if os.path.isdir(dest) else []


def row_of(uid):
    return next(r for r in api.project_uploads(film) if r["render_id"] == uid)


# --- Pause, then Resume --------------------------------------------------------------
t, out, uid = start()
time.sleep(0.6)
api.control_upload(row_of(uid), api.PAUSE)
check("Pause: the upload holds after the file it's sending",
      wait(lambda: live(uid)["status"] == hfs.PAUSED))
held = live(uid)["files_done"]
check("... Scout shows it paused, with Resume and Kill",
      row_of(uid)["actions"] == [api.RESUME, api.KILL] and "paused" in api.describe(row_of(uid)))
time.sleep(1.5)
check("... nothing more is sent while it's paused", live(uid)["files_done"] == held and held < 10)
api.control_upload(row_of(uid), api.RESUME)
t.join(30)
check("Resume: it carries on and finishes", "sent" in out and len(on_h()) == 10
      and live(uid)["status"] == hfs.DONE)
check("... the control file is cleared", not os.path.exists(hfs.control_path(uid)))
check("... a finished upload has no controls", row_of(uid)["actions"] == [])
stats = [json.load(open(p)) for p in glob.glob(os.path.join(H, "_pipeStats", "*", "*.json"))]
check("... the restart recipe (notes, paths) stays on this machine, never in H's stats",
      stats and not any("restart" in json.dumps(s) or "rim too hot" in json.dumps(s) for s in stats)
      and live(uid)["restart"]["notes"] == "rim too hot")
hfs.take_back_folder(dest)
check("take_back_folder: a published (locked) folder comes off H", not os.path.exists(dest))

# --- Kill, keep the frames -------------------------------------------------------------
t, out, uid = start()
wait(lambda: live(uid)["files_done"] >= 2)
check("running: Pause and Kill", row_of(uid)["actions"] == [api.PAUSE, api.KILL])
api.control_upload(row_of(uid), api.KILL, delete=False)
t.join(30)
kept = on_h()
check("Kill > Keep: it stops, the frames sent stay on H",
      isinstance(out.get("error"), hfs.UploadKilled) and out["error"].keep and 0 < len(kept) < 10)
check("... Scout says killed, kept on H; Restart and Kill (to delete them) offered",
      live(uid)["status"] == hfs.KILLED and live(uid)["kept"]
      and "kept on H" in api.describe(row_of(uid))
      and row_of(uid)["actions"] == [api.RESTART, api.KILL])

# --- Restart hands the render to the worker, which carries on -----------------------------
calls = []
real_start = api.start_worker
api.start_worker = lambda *a, **k: calls.append((a, k)) or ("proc", "result")
work = api.control_upload(row_of(uid), api.RESTART)
check("Restart: the worker publishes the render again, with its notes",
      work == ("proc", "result") and calls[-1][0][:4] == ("2027", api.PUBLISH, render, "rim too hot"))
check("... the old row goes (the new upload has its own)",
      uid not in [r["render_id"] for r in api.project_uploads(film)])
check("... and renderSub's copy skips the frames already whole on H",
      all(rs._whole_on_h(src, dst) for src, dst in pairs
          if os.path.basename(dst) in kept))

# --- Kill on a stopped upload: Delete takes its frames off H ------------------------------
t, out, uid = start()
wait(lambda: live(uid)["files_done"] >= 2)
api.control_upload(row_of(uid), api.KILL, delete=False)
t.join(30)
data = live(uid)
data.update(status=hfs.UPLOADING, pid=999999)          # as if Maya had closed mid-send
with open(os.path.join(hfs.uploads_dir(), uid + ".json"), "w") as f:
    json.dump(data, f)
stopped = row_of(uid)
check("a stopped render upload (Maya closed): Restart and Kill",
      stopped["status"] == api.UPLOAD_STOPPED and stopped["actions"] == [api.RESTART, api.KILL])
check("... Kill > Keep on a stopped one does nothing",
      api.control_upload(stopped, api.KILL, delete=False) is None and on_h())
api.control_upload(stopped, api.KILL, delete=True)
a, k = calls[-1]
check("... Kill > Delete: the worker takes its frames off H",
      a[:3] == ("2027", api.DELETE_SENT, render) and k["dest"] == dest
      and k["progress"] == stopped["path"])
api.start_worker = real_start
done = scout_worker.delete_sent({"folder": render, "dest": dest, "progress": stopped["path"]})
check("the worker's delete: frames gone from H, progress says taken back",
      done["ok"] and not os.path.exists(dest) and live(uid)["status"] == hfs.KILLED
      and not live(uid)["kept"] and row_of(uid)["actions"] == [api.RESTART])
check("... it refuses an H folder that isn't the version's",
      not scout_worker.delete_sent({"folder": render, "dest": os.path.dirname(dest)})["ok"])
rs.write_info(render, {"version": "e1_render_v001", "published": {"at": "now"}})
check("... and a published render",
      not scout_worker.delete_sent({"folder": render, "dest": dest})["ok"])
check("... a published render's upload can't restart", row_of(uid)["actions"] == [])
rs.write_info(render, {"version": "e1_render_v001", "maya": "2027"})

# --- Kill > Delete while it runs ------------------------------------------------------------
t, out, uid = start()
wait(lambda: live(uid)["files_done"] >= 2)
api.control_upload(row_of(uid), api.KILL, delete=True)
t.join(30)
check("Kill > Delete while running: everything it sent is taken back",
      isinstance(out.get("error"), hfs.UploadKilled) and not out["error"].keep and on_h() == []
      and live(uid)["status"] == hfs.KILLED and not live(uid)["kept"])

# --- a Publish window upload: Kill always takes back -------------------------------------
t, out, uid = start(kind="publish")
wait(lambda: live(uid)["files_done"] >= 2)
api.control_upload(row_of(uid), api.KILL, delete=False)
t.join(30)
check("a Publish window upload: Kill takes it back whatever (half a version is no use)",
      isinstance(out.get("error"), hfs.UploadKilled) and on_h() == []
      and row_of(uid)["actions"] == [])

shutil.copy2 = real_copy
shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(os.environ["SCOUT_HOME"], ignore_errors=True)
# --- Scout's Publish: notes and the Movie only box (2026-12-13) --------------------------
from PySide6 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import scout_ui
dlg = scout_ui.PublishDialog(None, "Publish SEQ010_010 v001 to the H drive and ShotGrid")
check("Publish dialog: Movie only starts off", not dlg.movie_only.isChecked()
      and dlg.answer() == ("", False))
dlg.notes.setPlainText("too dark")
dlg.movie_only.setChecked(True)
check("... ticked: it says ShotGrid as a movie only, and answers (notes, True)",
      "as a movie only" in dlg.heading.text() and dlg.answer() == ("too dark", True))
dlg.movie_only.setChecked(False)
check("... unticked again: back to H and ShotGrid", "H drive and ShotGrid" in dlg.heading.text())


class Win(object):
    workers = []
    status = type("S", (), {"showMessage": lambda self, *a: None})()


calls = []
api.start_worker = lambda *a, **k: calls.append((a, k)) or ("proc", "result")
real_ask = scout_ui.PublishDialog.ask
info = {"shot": "SEQ010_010", "version": "e1_render_v001", "folder": render, "maya": "2027",
        "frames": [1], "status": "done"}
scout_ui.rs.finished_frames = lambda i: [1]
for answer, want in ((("note", True), True), (("note", False), False)):
    scout_ui.PublishDialog.ask = classmethod(lambda cls, parent, heading, a=answer: a)
    scout_ui.ScoutWindow._publish(Win(), info)
    check("Scout's Publish hands movie_only=%s to the worker" % want,
          calls[-1][0][:4] == ("2027", api.PUBLISH, render, "note")
          and calls[-1][1].get("movie_only") is want)
scout_ui.PublishDialog.ask = classmethod(lambda cls, parent, heading: None)
n = len(calls)
scout_ui.ScoutWindow._publish(Win(), info)
check("... cancelled: nothing starts", len(calls) == n)
scout_ui.PublishDialog.ask = real_ask
api.start_worker = real_start

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
