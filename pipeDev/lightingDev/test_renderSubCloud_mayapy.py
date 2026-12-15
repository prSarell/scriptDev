# renderSub Publish to H on Google Drive (2026-12-08: a cloud tester's
# publish stopped with "[WinError 267] The directory name is invalid:
# 'gdrive:...'": renderSub wrote to H with os.makedirs / shutil, not hfs).
# A pretend Google Drive and a pretend finished render; ShotGrid stood in.
# Run: mayapy test_renderSubCloud_mayapy.py
import sys, os, json, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "../publishDev", "../buildDev", "../storageDev"):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, sub)))
import maya.standalone; maya.standalone.initialize()
import publishTool_api as pub
pub.who = lambda: "tester"              # never the machine's settings
import renderSub_api as rs
import hfs
from fake_gdrive import FakeDriveStore
ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

store = FakeDriveStore("HFOLDER")
hfs.use_cloud(hfs.CloudH(store))
H = "gdrive:HFOLDER"
FILM, SEQ, SHOT = "RST_TST", "SEQ010", "SEQ010_010"
h_shot = os.path.join(H, FILM, "maya", "sequences", SEQ, SHOT, "images", rs.DEPARTMENT, "tester")
store.put([FILM, "maya", "sequences", SEQ, SHOT, "workspace.mel"], b"//")

# A finished render on scratch: three frames, movie, thumbnail, log.
scratch = tempfile.mkdtemp(prefix="rs_cloud_")
folder = os.path.join(scratch, "tester_render_v001")
os.makedirs(folder)
prefix = "%s_tester_render_v001" % SHOT
frames = [1001, 1002, 1003]
for f in frames:
    with open(rs.frame_path(folder, prefix, f), "wb") as fh:
        fh.write(b"exr%d" % f * 100)
for path in (os.path.join(folder, prefix + ".mp4"), os.path.join(folder, prefix + ".thumb.jpg"),
             os.path.join(folder, rs.LOG_NAME)):
    with open(path, "wb") as fh:
        fh.write(b"x" * 50)
info = {"version": "tester_render_v001", "prefix": prefix, "frames": frames, "status": rs.DONE,
        "film": FILM, "shot": SHOT, "camera": "|shotCam", "size": [64, 36], "percent": 100,
        "fps": 24, "department": "lighting", "scene": os.path.join(scratch, "light_001.ma"), "render_id": "RCLOUD1", "movie_frames": frames}
with open(os.path.join(folder, rs.INFO_NAME), "w") as fh:
    json.dump(info, fh)

ctx = {"film": FILM, "shot": SHOT, "login": "tester", "h_root": H, "h": h_shot,
       "local": scratch}
calls = []
class SG(object):
    def upload_playblast(self, *a, **k):
        calls.append((a, k))
        return {"type": "Version", "id": 5}
lookup = lambda c: ({"type": "Shot", "id": 7}, {"type": "Task", "id": 3})

result = rs.publish(ctx, folder, "cloud", lookup=lookup, shotgrid=SG())
dest = os.path.join(h_shot, "tester_render_v001")
names = hfs.listdir(dest) if hfs.isdir(dest) else []
check("publishes to H on Google Drive (no WinError 267)", result["dest"] == dest
      and sorted(names) == sorted(["%s.%d.exr" % (prefix, f) for f in frames]
                                  + [prefix + ".mp4", prefix + ".thumb.jpg", rs.INFO_NAME]))
check("... the render log stays on scratch", rs.LOG_NAME not in names)
check("... every file arrived whole", all(
    hfs.getsize(os.path.join(dest, n)) == os.path.getsize(os.path.join(folder, n)) for n in names if n != rs.INFO_NAME))
check("ShotGrid gets the movie and thumbnail from scratch, the frames' H folder as the path",
      calls and calls[-1][0][2] == dest and calls[-1][1]["movie_path"] == rs.movie_path(info | {"folder": folder})
      and os.path.isfile(calls[-1][1]["thumbnail_path"]))
again = rs.publish(ctx, folder, lookup=lookup, shotgrid=SG())
check("publishing again reuses the H copy (nothing sent twice)",
      again["sg_error"] is None and sorted(hfs.listdir(dest)) == sorted(names))
check("the next version counts what's on H", rs.version_numbers(h_shot, "tester") == [1])
found = rs.find_published("RCLOUD", H)
check("Find Render finds it on H", found and found["on_h"] and found["folder"] == dest)

hfs.use_cloud(None)
print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
