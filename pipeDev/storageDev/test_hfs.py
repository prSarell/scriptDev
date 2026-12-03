"""hfs: H as plain files or Google Drive, the same calls. Run with any
Python 3 (mayapy too); a pretend Google Drive, never the real one."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hfs  # noqa: E402
from fake_gdrive import FakeDriveStore  # noqa: E402

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


tmp = tempfile.mkdtemp(prefix="hfs_")
scratch = os.path.join(tmp, "scratch")
os.makedirs(scratch)


def local_file(name, data):
    path = os.path.join(scratch, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


store = FakeDriveStore()
hfs.use_cloud(hfs.CloudH(store))
H = "gdrive:ROOT"
store.put(["NWF_SHF", "pipeline.json"], b'{"shotgrid_project_id": 91}')
store.put(["NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_120", "workspace.mel"], b"//")

# -- which kind of H --
check("a gdrive: path is the cloud; G:\\H and \\\\server\\H are files",
      hfs.is_cloud(r"gdrive:ROOT\NWF_SHF") and not hfs.is_cloud(r"G:\H")
      and not hfs.is_cloud(r"\\server\share\H"))
shot = os.path.join(H, "NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_120")
check("paths join like Windows paths", shot == r"gdrive:ROOT\NWF_SHF\maya\sequences\SEQ010\SEQ010_120")

check("a pasted Google Drive link or gdrive: id becomes the H setting",
      hfs.normal_root("https://drive.google.com/drive/folders/1eYo9oKu7z_4w0e4xm7romEBZviin9T3b")
      == "gdrive:1eYo9oKu7z_4w0e4xm7romEBZviin9T3b"
      and hfs.normal_root("https://drive.google.com/drive/u/0/folders/abc-_1?usp=sharing")
      == "gdrive:abc-_1"
      and hfs.normal_root(" gdrive:abc/ ") == "gdrive:abc"
      and hfs.normal_root("https:\\drive.google.com\\drive\\folders\\1eYo9oK") == "gdrive:1eYo9oK"
      and hfs.normal_root("G:/H/") == os.path.normpath("G:/H"))

# -- looking --
check("isdir / isfile / exists on Google Drive",
      hfs.isdir(shot) and hfs.isfile(os.path.join(shot, "workspace.mel"))
      and not hfs.exists(os.path.join(shot, "nothing")) and not hfs.isdir(os.path.join(shot, "workspace.mel")))
check("listdir", hfs.listdir(os.path.join(H, "NWF_SHF")) == ["maya", "pipeline.json"])
check("read_json (the film's pipeline.json)",
      hfs.read_json(os.path.join(H, "NWF_SHF", "pipeline.json")) == {"shotgrid_project_id": 91})
got = hfs.fetch(os.path.join(shot, "workspace.mel"), os.path.join(scratch, "copy", "workspace.mel"))
check("fetch: a checked copy on scratch", open(got, "rb").read() == b"//")

searches_before = len([c for c in store.calls if c[0] == "search"])
walked = hfs.tree(os.path.join(H, "NWF_SHF"), ("workspace.mel",))
by_path = dict((d[len(H) + 1:], (dirs, files)) for d, dirs, files in walked)
check("tree: every folder under the film from two searches, workspace.mel marked",
      by_path.get(os.path.join("NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_120"))
      == ([], ["workspace.mel"]) and by_path.get("NWF_SHF") == (["maya"], [])
      and len([c for c in store.calls if c[0] == "search"]) - searches_before == 2)

# -- publishing: add only, confirmed, locked --
cam = local_file("cam.ma", b"camera")
keys = local_file("keys.ma", b"keys")
dest = os.path.join(shot, "scenes", "layout", "e131988")
sent = hfs.send([(keys, os.path.join(dest, "SEQ010_120_e131988_keys_v001.ma")),
                 (cam, os.path.join(dest, "SEQ010_120_e131988_cam_v001.ma"))])
names = store.names()
check("send: folders made as needed, both files on Google Drive",
      os.path.join("NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_120", "scenes", "layout",
                   "e131988", "SEQ010_120_e131988_cam_v001.ma") in names and len(sent) == 2)
check("... in the order given (the scene last)",
      [c[1] for c in store.calls if c[0] == "upload"] == ["SEQ010_120_e131988_keys_v001.ma",
                                                        "SEQ010_120_e131988_cam_v001.ma"])
check("... and locked", all(i.get("locked") for i in store.items.values()
                            if i["name"].endswith("_v001.ma")))
check("... and seen straight away (no stale listing)",
      hfs.isfile(os.path.join(dest, "SEQ010_120_e131988_cam_v001.ma")))
try:
    hfs.send([(cam, os.path.join(dest, "SEQ010_120_e131988_cam_v001.ma"))])
    check("never replaces a file on H", False)
except hfs.HError as e:
    check("never replaces a file on H", "Already on the H drive" in str(e))

before = store.names()
store.bad_checksum.add("bad_v002.ma")
try:
    hfs.send([(keys, os.path.join(dest, "keys_v002.ma")), (cam, os.path.join(dest, "bad_v002.ma"))])
    check("a checksum that doesn't match fails the publish", False)
except hfs.HError as e:
    check("a checksum that doesn't match fails the publish, and takes back what it sent",
          "intact" in str(e) and store.names() == before)
store.fail_upload.add("gone_v003.ma")
try:
    hfs.send([(keys, os.path.join(dest, "keys_v003.ma")), (cam, os.path.join(dest, "gone_v003.ma"))])
    check("an upload that fails halfway leaves nothing", False)
except hfs.HError:
    check("an upload that fails halfway leaves nothing", store.names() == before)
store.twin.add("twin_v004.ma")
try:
    hfs.send([(cam, os.path.join(dest, "twin_v004.ma"))])
    check("two people publishing the same version at once: refused", False)
except hfs.HError as e:
    check("two people publishing the same version at once: refused",
          "same moment" in str(e))
store.put(["dupe", "a.ma"], b"1")
store.put(["dupe", "a.ma"], b"2")
hfs.cloud().forget()     # someone else added these: look again
try:
    hfs.isfile(os.path.join(H, "dupe", "a.ma"))
    check("two files with one name on Drive: an error, never a guess", False)
except hfs.HError:
    check("two files with one name on Drive: an error, never a guess", True)

# -- the same calls on a plain-file H --
hroot = os.path.join(tmp, "H")
os.makedirs(os.path.join(hroot, "NWF_SHF"))
sent = hfs.send([(cam, os.path.join(hroot, "NWF_SHF", "a", "cam_v001.ma"))])
check("plain files: copied, folders made, read-only",
      os.path.isfile(sent[0]) and not os.access(sent[0], os.W_OK)
      and hfs.listdir(os.path.join(hroot, "NWF_SHF")) == ["a"])
try:
    hfs.send([(keys, os.path.join(hroot, "NWF_SHF", "b", "k_v001.ma")),
              (cam, os.path.join(hroot, "NWF_SHF", "a", "cam_v001.ma"))])
    check("plain files: never replaces, and sends nothing", False)
except hfs.HError:
    check("plain files: never replaces, and sends nothing",
          not os.path.exists(os.path.join(hroot, "NWF_SHF", "b")))

hfs.use_cloud(None)
for dirpath, _, files in os.walk(tmp):
    for n in files:
        os.chmod(os.path.join(dirpath, n), 0o666)
shutil.rmtree(tmp, ignore_errors=True)
print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
