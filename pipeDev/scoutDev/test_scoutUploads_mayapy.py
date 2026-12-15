# Scout's uploads (user, 2026-12-11: "tracks publish uploads the same as it
# tracks renders"): hfs.send's live progress files listed with the renders,
# described, cleared like them. Stand-in progress files and a real send to a
# plain-file H; the window offscreen. Run: mayapy test_scoutUploads_mayapy.py
import sys, os, json, time, shutil, tempfile, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.normpath(os.path.join(HERE, sub)) for sub in
                ("", "../lightingDev", "../publishDev", "../buildDev", "../storageDev")]
os.environ["SCOUT_HOME"] = tempfile.mkdtemp(prefix="scout_uploads_")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# No maya.standalone: Scout runs outside Maya (and Qt with it crashes mayapy).
import scout_api as api
hfs = api.rs.hfs
ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

tmp = tempfile.mkdtemp(prefix="scout_uploads_h_")
film = os.path.join(tmp, "scratch", "NWF_SHF")
os.makedirs(os.path.join(film, "maya", *api.rs.LEDGER))
H = os.path.join(tmp, "H")
src = os.path.join(tmp, "big.bin")
with open(src, "wb") as f:
    f.write(os.urandom(2 * 1024 * 1024))
small = os.path.join(tmp, "small.json")
with open(small, "w") as f:
    f.write("{}")

# A real send: Publish's kind of stats, to a plain-file H.
where = os.path.join(H, "NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_010", "scenes", "anim", "e1")
hfs.send([(src, os.path.join(where, "a_v005.usd")), (small, os.path.join(where, "a_v005.ma"))],
         stats={"root": H, "kind": "publish", "login": "e131988", "code": "anim", "version": 5})
rows = api.project_uploads(film)
check("a publish's upload is listed for its project", len(rows) == 1)
row = rows[0] if rows else {}
check("... named by its shot and version, by its login",
      row.get("shot") == "SEQ010_010" and row.get("version") == "anim v005"
      and row.get("login") == "e131988" and row.get("kind") == api.UPLOAD)
check("... uploaded, files counted, and described", row.get("status") == hfs.DONE
      and (row["frames_done"], row["total"]) == (2, 2) and api.describe(row).startswith("uploaded, "))
check("... not listed for another project", api.project_uploads(os.path.join(tmp, "OTHER")) == [])

# Stand-ins: one still sending (this process), one whose process is gone.
def live(upload_id, pid, **extra):
    data = {"upload_id": upload_id, "kind": "render publish", "film": "NWF_SHF", "pid": pid,
            "about": {"login": "e131988", "shot": "SEQ010_020", "version": "e131988_render_v001"},
            "where": r"NWF_SHF\maya\sequences\SEQ010\SEQ010_020\images\lighting",
            "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + 60)),
            "status": hfs.UPLOADING,
            "files_total": 2230, "files_done": 1000, "bytes_total": 42e9, "bytes_done": 19e9,
            "recent": [[19000000, 10.6]] * 20, "updated": time.time(), "machine": "PC"}
    data.update(extra)
    with open(os.path.join(hfs.uploads_dir(), upload_id + ".json"), "w") as f:
        json.dump(data, f)
gone = subprocess.Popen([sys.executable, "-c", "pass"]); gone.wait()
live("U20990101-000000-aaaa", os.getpid())
live("U20990101-000001-bbbb", gone.pid)
rows = {r["render_id"]: r for r in api.project_uploads(film)}
sending, stopped = rows.get("U20990101-000000-aaaa"), rows.get("U20990101-000001-bbbb")
check("still sending: uploading, with files, GB and time left",
      sending and sending["status"] == hfs.UPLOADING
      and "1000 of 2230 file(s)" in api.describe(sending) and "left" in api.describe(sending))
left = api.upload_time_left(sending["upload"])
check("... time left from the newest files' pace (about 10.6 s a file here)",
      left and abs(left - 1230 * 10.6) < 1230 * 0.5)
check("... a publish's small files then one big one: big file's speed counts",
      abs(api.upload_time_left({"files_total": 3, "files_done": 2, "bytes_total": 101e6 + 200,
                                "bytes_done": 200, "recent": [[100, 5.0], [100, 5.0], [10e6, 6.0]]})
          - (5.0 + 101e6 / 10e6)) < 0.5)
check("... unknown until a big enough file has gone", api.upload_time_left(
    {"files_total": 3, "files_done": 1, "bytes_total": 2e9, "bytes_done": 100,
     "recent": [[100, 5.0]]}) is None)
check("its process gone while sending: stopped, with what to do",
      stopped and stopped["status"] == api.UPLOAD_STOPPED
      and "Publish again" in api.upload_details(stopped))
check("delete: refused while uploading, fine once stopped",
      api.why_not_delete(sending) and api.why_not_delete(stopped) is None)
api.delete_render(film, stopped)
check("... deleting an upload only takes its row away (H untouched)",
      "U20990101-000001-bbbb" not in [r["render_id"] for r in api.project_uploads(film)]
      and os.path.isfile(os.path.join(where, "a_v005.usd")))

# The window: one list, renders and uploads, newest first; Clear like renders.
from PySide6 import QtWidgets
import scout_ui
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
api.write_settings({"project": film, "projects": [film], "filter": "all"})
w = scout_ui.ScoutWindow()
labels = [w.table.item(n, 0).text() for n in range(w.table.rowCount())]
check("window: uploads in the list, newest first",
      len(labels) == 2 and labels[0].startswith("uploading") and labels[1].startswith("uploaded"))
check("... the Frames column counts files",
      w.table.item(0, 6).text() == "1000 / 2230 files")
w.table.selectAll()
check("... Clear takes the finished upload, not the one still sending",
      [r["render_id"] for r in w._clearable()] == [row["render_id"]])
w.clear_finished(ask=False)
check("... gone from the list, back under Show > Cleared",
      w.table.rowCount() == 1 and row["render_id"] in w._cleared_ids())
w.table.selectRow(0)
check("... an upload's details show, Show Log and Open Folder are off",
      "Upload ID" in w.details.toPlainText() and not w.buttons["Show Log"].isEnabled()
      and not w.buttons["Open Folder"].isEnabled())
w.timer.stop(); w.close()

shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(os.environ["SCOUT_HOME"], ignore_errors=True)
print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
