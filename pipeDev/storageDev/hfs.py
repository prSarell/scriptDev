"""
hfs: every way the pipe looks at or writes to H goes through here, so H
can be a drive (the T7, an external drive), a server, or the cloud
(Google Drive now; RMIT's storage later) with the rest of the pipe the
same (user 2026-12-03: students may get "scratch to drive or scratch to
cloud or scratch to server", not settled until well into next year).

Which one is decided by the H path itself:
- a normal path (G:\\H, \\\\server\\share\\H): plain files, as always;
- "gdrive:<folder id>" (e.g. gdrive:1eYo...\\NWF_SHF\\maya\\...): that
  folder on Google Drive. Paths still join and split like Windows paths,
  so the pipe builds them the same way for every kind of H.

The rules it keeps (pipeDev/CLAUDE.md 3 and 4): H behaves like the T7.
Publish adds files and never replaces or deletes anyone's; a publish is
done only when every file is confirmed on H (Google Drive: its checksum);
scratch holds only what a scene uses, never a copy of H.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time

CLOUD_PREFIX = "gdrive:"
# How long a cloud folder listing is trusted. Build's Refresh asks again
# (forget()), so a colleague's new publish shows when you ask for it.
CACHE_SECONDS = 120
CHUNK = 8 * 1024 * 1024     # upload / download piece size


class HError(OSError):          # so "not there" is handled like a missing file
    pass


def is_cloud(path):
    return str(path or "").lower().startswith(CLOUD_PREFIX)


# Slashes either way: a link tidied as a Windows path has backslashes.
_DRIVE_LINK = re.compile(r"drive\.google\.com[\\/].*?folders[\\/]([A-Za-z0-9_-]+)")


def normal_root(text):
    """An H setting as typed: a path, gdrive:<id>, or a Google Drive folder
    link pasted from the browser (made gdrive:<id>)."""
    text = (text or "").strip().strip('"')
    m = _DRIVE_LINK.search(text)
    if m:
        return CLOUD_PREFIX + m.group(1)
    if is_cloud(text):
        return CLOUD_PREFIX + text[len(CLOUD_PREFIX):].strip("\\/")
    return os.path.normpath(text) if text else text


def _parts(path):
    """gdrive:<id>\\a\\b -> (id, ['a', 'b'])."""
    rest = os.path.normpath(str(path))[len(CLOUD_PREFIX):]
    bits = [b for b in rest.replace("/", "\\").split("\\") if b]
    if not bits:
        raise HError("Not a Google Drive H path: %s" % path)
    return bits[0], bits[1:]


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Google Drive H
# ---------------------------------------------------------------------------

class CloudH(object):
    """H on Google Drive, through a store (gdrive.Drive, or a fake one in
    tests) that can: children(folder_id), make_folder(parent_id, name),
    upload(local, parent_id, name) -> item, download(file_id, local),
    read(file_id) -> bytes, delete(file_id), lock(file_id)."""

    def __init__(self, store):
        self.store = store
        self._listing = {}          # folder id -> (time, [items])
        self._bytes = {}            # (file id, md5) -> its contents (small files)

    # -- finding things --
    def children(self, folder_id, fresh=False):
        got = self._listing.get(folder_id)
        if got and not fresh and time.time() - got[0] < CACHE_SECONDS:
            return got[1]
        items = self.store.children(folder_id)
        self._listing[folder_id] = (time.time(), items)
        return items

    def tree(self, path, file_names=()):
        """(dirpath, dirnames, filenames) for every folder under path, like
        os.walk, from two or three searches instead of a request per folder
        (3,500 folder requests ran into Google's per-minute limit,
        2026-12-03). filenames: only the files called one of file_names."""
        top = self.item(path)
        if not top or top["mimeType"] != FOLDER:
            return []
        got = self._listing.get("__folders__")
        if not got or time.time() - got[0] >= CACHE_SECONDS:
            got = (time.time(), self.store.search(
                "mimeType = '%s' and trashed = false" % FOLDER, fields="id,name,parents"))
            self._listing["__folders__"] = got
        kids = {}
        for f in got[1]:
            for parent in f.get("parents") or []:
                kids.setdefault(parent, []).append(f)
        named = {}
        for name in file_names:
            for f in self.store.search("name = '%s' and trashed = false and mimeType != '%s'"
                                       % (name.replace("'", "\\'"), FOLDER),
                                       fields="id,name,parents"):
                for parent in f.get("parents") or []:
                    named.setdefault(parent, set()).add(f["name"])
        out, level = [], [(path, top["id"])]
        while level:
            nxt = []
            for dirpath, fid in level:
                dirs, seen = [], set()
                for c in sorted(kids.get(fid, []), key=lambda c: c["name"]):
                    if c["name"] not in seen:
                        seen.add(c["name"])
                        dirs.append(c["name"])
                        nxt.append((os.path.join(dirpath, c["name"]), c["id"]))
                out.append((dirpath, dirs, sorted(named.get(fid, ()))))
            level = nxt
        return out

    def children_many(self, folder_ids, workers=32):
        """children() of many folders at once (Google answers each request
        in about a quarter of a second, so one at a time is slow)."""
        folder_ids = list(folder_ids)
        if len(folder_ids) < 2:
            return [self.children(f) for f in folder_ids]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(workers, len(folder_ids))) as pool:
            return list(pool.map(self.children, folder_ids))

    def forget(self, folder_id=None):
        if folder_id is None:
            self._listing.clear()
            self._bytes.clear()
        else:
            self._listing.pop(folder_id, None)

    def item(self, path, fresh=False):
        """The Drive item at path ({'id', 'name', 'mimeType', ...}), or
        None. Folders named the same are treated as one (the first); two
        files with one name is an error, never a guess."""
        root, names = _parts(path)
        node = {"id": root, "name": root, "mimeType": FOLDER}
        for i, name in enumerate(names):
            if node["mimeType"] != FOLDER:
                return None
            found = [c for c in self.children(node["id"], fresh) if c["name"] == name]
            if not found:
                return None
            files = [c for c in found if c["mimeType"] != FOLDER]
            if len(files) > 1 and i == len(names) - 1:
                raise HError("Two files called %s on H (Google Drive): %s" % (name, path))
            node = next((c for c in found if c["mimeType"] == FOLDER), found[0])
        return node

    def folder_id(self, path, make=False):
        """The id of the folder at path; make=True makes missing folders."""
        root, names = _parts(path)
        node_id = root
        for name in names:
            found = [c for c in self.children(node_id) if c["name"] == name
                     and c["mimeType"] == FOLDER]
            if not found and make:      # about to make it: be sure it isn't new
                found = [c for c in self.children(node_id, fresh=True) if c["name"] == name
                         and c["mimeType"] == FOLDER]
            if found:
                node_id = found[0]["id"]
                continue
            if not make:
                return None
            made = self.store.make_folder(node_id, name)
            self.forget(node_id)
            node_id = made["id"]
        return node_id

    # -- os-like --
    def exists(self, path):
        return self.item(path) is not None

    def isdir(self, path):
        it = self.item(path)
        return bool(it) and it["mimeType"] == FOLDER

    def isfile(self, path):
        it = self.item(path)
        return bool(it) and it["mimeType"] != FOLDER

    def listdir(self, path):
        it = self.item(path)
        if not it or it["mimeType"] != FOLDER:
            raise HError("No folder on H (Google Drive): %s" % path)
        return sorted(set(c["name"] for c in self.children(it["id"])))

    def read_bytes(self, path):
        it = self.item(path)
        if not it or it["mimeType"] == FOLDER:
            raise HError("No file on H (Google Drive): %s" % path)
        # A file on H never changes (publishes are locked; a new version is
        # a new file), so small ones are read once (Build reads the same
        # .json files over and over).
        key = (it["id"], it.get("md5Checksum"))
        if key not in self._bytes:
            data = self.store.read(it["id"])
            if len(data) > 1024 * 1024:
                return data
            self._bytes[key] = data
        return self._bytes[key]

    def download(self, path, local):
        """Copy a file from H to scratch (Build's copies)."""
        it = self.item(path)
        if not it or it["mimeType"] == FOLDER:
            raise HError("No file on H (Google Drive): %s" % path)
        folder = os.path.dirname(local)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        self.store.download(it["id"], local)
        if it.get("md5Checksum") and md5_of(local) != it["md5Checksum"]:
            os.remove(local)
            raise HError("%s didn't download completely; try again." % path)
        return local

    # -- adding (Publish) --
    def add(self, local, path):
        """Upload one file to H, never replacing one: returns the Drive
        item once Google's checksum matches the file on scratch."""
        parent = self.folder_id(os.path.dirname(path), make=True)
        name = os.path.basename(path)
        if any(c["name"] == name for c in self.children(parent, fresh=True)):
            raise HError("Already on H: %s" % path)
        item = self.store.upload(local, parent, name)
        self.forget(parent)
        try:
            if item.get("md5Checksum") != md5_of(local):
                raise HError("%s didn't arrive on H intact (checksum differs)." % path)
            same = [c for c in self.children(parent, fresh=True) if c["name"] == name]
            if len(same) > 1:
                raise HError("Someone published %s at the same moment." % path)
        except Exception:
            self.store.delete(item["id"])
            self.forget(parent)
            raise
        try:
            self.store.lock(item["id"])
        except Exception:       # noqa: BLE001 (locking is best effort on Drive)
            pass
        return item

    def remove_own(self, items):
        """Take back files this publish just added (a failed publish)."""
        for item in items:
            try:
                self.store.delete(item["id"])
            except Exception:   # noqa: BLE001
                pass
        self.forget()


FOLDER = "application/vnd.google-apps.folder"
_CLOUD = {}


def cloud():
    """The signed-in Google Drive H (signs in the first time)."""
    if "h" not in _CLOUD:
        import gdrive
        if _count_request not in gdrive.LISTENERS:
            gdrive.LISTENERS.append(_count_request)
        _CLOUD["h"] = CloudH(gdrive.Drive())
    return _CLOUD["h"]


def look_again():
    """Forget what Google Drive said (Refresh): the next look asks again."""
    if "h" in _CLOUD:
        _CLOUD["h"].forget()


def use_cloud(cloud_h):
    """Tests: put a CloudH over a fake store in place of Google Drive."""
    if cloud_h is None:
        _CLOUD.pop("h", None)
    else:
        _CLOUD["h"] = cloud_h


# ---------------------------------------------------------------------------
# The calls the pipe makes (plain files or Google Drive, by the path)
# ---------------------------------------------------------------------------

def exists(path):
    return cloud().exists(path) if is_cloud(path) else os.path.exists(path)


def isdir(path):
    return cloud().isdir(path) if is_cloud(path) else os.path.isdir(path)


def isfile(path):
    return cloud().isfile(path) if is_cloud(path) else os.path.isfile(path)


def listdir(path):
    if is_cloud(path):
        return cloud().listdir(path)
    return os.listdir(path)


def getsize(path):
    if is_cloud(path):
        it = cloud().item(path)
        if not it or it["mimeType"] == FOLDER:
            raise OSError("No file on H (Google Drive): %s" % path)
        return int(it.get("size") or 0)
    return os.path.getsize(path)


def created(path):
    """When a file arrived on H, in seconds (what Build calls publish
    time). A drive: the file's creation time on Windows (copy2 keeps the
    modified time of the original); Google Drive: its createdTime."""
    if is_cloud(path):
        it = cloud().item(path)
        if not it:
            raise OSError("No file on H (Google Drive): %s" % path)
        import calendar
        stamp = (it.get("createdTime") or it.get("modifiedTime") or "1970-01-01T00:00:00")
        whole, _, frac = stamp.rstrip("Z").partition(".")
        secs = calendar.timegm(time.strptime(whole, "%Y-%m-%dT%H:%M:%S"))
        return secs + (float("0." + frac) if frac.isdigit() else 0.0)
    st = os.stat(path)
    return st.st_ctime if os.name == "nt" else st.st_mtime


def walk(top):
    """os.walk (top down) for either kind of H; nothing if top isn't there."""
    if not is_cloud(top):
        for entry in os.walk(top):
            yield entry
        return
    h = cloud()
    it = h.item(top)
    if not it or it["mimeType"] != FOLDER:
        return
    stack = [(top, it["id"])]
    while stack:
        path, folder_id = stack.pop(0)
        kids = h.children(folder_id)
        dirs = sorted(set(c["name"] for c in kids if c["mimeType"] == FOLDER))
        files = sorted(set(c["name"] for c in kids if c["mimeType"] != FOLDER))
        yield path, dirs, files
        by_name = {}
        for c in kids:
            if c["mimeType"] == FOLDER:
                by_name.setdefault(c["name"], c["id"])
        stack[0:0] = [(os.path.join(path, d), by_name[d]) for d in dirs]


def walk_all(tops):
    """Every (dirpath, dirnames, filenames) under each of tops, like
    os.walk on each (tops that aren't there give nothing). On Google Drive
    each level of folders is asked for at once, so many small folders
    (every asset's scenes\\<dept>\\<login>\\) take seconds, not minutes."""
    tops = list(tops)
    local = [t for t in tops if not is_cloud(t)]
    out = [entry for t in local for entry in os.walk(t)]
    remote = [t for t in tops if is_cloud(t)]
    if not remote:
        return out
    h = cloud()
    # Find the tops: their parents are listed together, a level at a time.
    level = []
    parents = sorted(set(os.path.dirname(t) for t in remote))
    parent_ids = dict(zip(parents, [h.folder_id(p) for p in parents]))
    known = [p for p in parents if parent_ids[p]]
    listed = dict(zip(known, h.children_many(parent_ids[p] for p in known)))
    for t in remote:
        kids = listed.get(os.path.dirname(t)) or []
        match = [c for c in kids if c["name"] == os.path.basename(t) and c["mimeType"] == FOLDER]
        if match:
            level.append((t, match[0]["id"]))
    while level:
        all_kids = h.children_many(fid for _, fid in level)
        nxt = []
        for (path, _), kids in zip(level, all_kids):
            dirs, seen = [], set()
            for c in sorted(kids, key=lambda c: c["name"]):
                if c["mimeType"] == FOLDER and c["name"] not in seen:
                    seen.add(c["name"])
                    dirs.append(c["name"])
                    nxt.append((os.path.join(path, c["name"]), c["id"]))
            files = sorted(set(c["name"] for c in kids if c["mimeType"] != FOLDER))
            out.append((path, dirs, files))
        level = nxt
    return out


def tree(top, file_names=()):
    """Every folder under top as (dirpath, dirnames, filenames) like os.walk,
    filenames only those called one of file_names. On Google Drive from a
    few searches, not a request per folder."""
    if is_cloud(top):
        return cloud().tree(top, file_names)
    return [(d, dirs, [f for f in files if f in file_names]) for d, dirs, files in os.walk(top)]


def warm(tops):
    """Google Drive: list everything under tops now, all at once, so the
    looks that follow (one shot at a time, say) are answered from what's
    remembered. Nothing to do for a drive."""
    tops = [t for t in tops if is_cloud(t)]
    if tops:
        walk_all(tops)


def open_text(path, encoding="utf-8", errors=None):
    """open(path, "r") for either kind of H (a file object to read)."""
    if is_cloud(path):
        import io
        return io.StringIO(cloud().read_bytes(path).decode(encoding, errors or "strict"))
    return open(path, "r", encoding=encoding, errors=errors)


def read_text(path, encoding="utf-8"):
    if is_cloud(path):
        return cloud().read_bytes(path).decode(encoding)
    with open(path, encoding=encoding) as f:
        return f.read()


def read_json(path):
    return json.loads(read_text(path))


def fetch(path, local):
    """A copy of an H file at local (on scratch)."""
    if is_cloud(path):
        return cloud().download(path, local)
    folder = os.path.dirname(local)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    shutil.copy2(path, local)
    return local


def lock_local(path):
    # "Locked" on a drive = the read-only file attribute (spec 4: OPEN).
    os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def unlock_local(path):
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)


class UploadKilled(HError):
    """Someone killed the upload in Scout. keep: the files already sent
    stay on H (Restart carries on); else they're taken back."""

    def __init__(self, keep):
        HError.__init__(self, "Stopped in Scout: the files already sent %s." % (
            "stay on the H drive" if keep else "were taken back off the H drive"))
        self.keep = keep


def send(pairs, stats=None):
    """Add [(local file on scratch, H path)] to H in that order, each
    locked. Adds only: if any H path is already there, nothing is sent.
    If one fails, the ones this call already sent are taken back, so a
    half-sent publish never stays on H. Returns the H paths written.

    stats: {"root": the H root, "kind": "publish", ...what it is} adds a
    record of how long it took to <root>\\_pipeStats (see Record), and
    lets Scout pause or kill it (between files: set_control). A "restart"
    entry (kept on this machine only) says how Scout restarts it."""
    rec = Record(stats, pairs) if stats else None
    try:
        sent = _send(pairs, rec)
    except Exception as e:
        if rec:
            rec.write(e)
        raise
    if rec:
        rec.write(None)
    return sent


def _send(pairs, rec):
    there = [dst for _, dst in pairs if exists(dst)]
    if rec:
        rec.checked()
    if there:
        raise HError("Already on the H drive, so nothing was published (someone may "
                     "have published at the same moment; publish again):\n%s"
                     % "\n".join(there[:5]))
    sent, cloud_items, local_done = [], [], []
    try:
        for src, dst in pairs:
            if rec:
                rec.obey()          # Scout's Pause / Kill, between files
            started = time.time()
            if is_cloud(dst):
                cloud_items.append(cloud().add(src, dst))
            else:
                folder = os.path.dirname(dst)
                if not os.path.isdir(folder):
                    os.makedirs(folder)
                shutil.copy2(src, dst)
                local_done.append(dst)
                lock_local(dst)
            sent.append(dst)
            if rec:
                rec.file(os.path.getsize(src), time.time() - started)
    except Exception as e:
        if isinstance(e, UploadKilled) and e.keep:
            raise
        for dst in local_done:
            try:
                unlock_local(dst)
                os.remove(dst)
            except OSError:
                pass
        if cloud_items:
            cloud().remove_own(cloud_items)
        if isinstance(e, UploadKilled):
            raise
        raise HError("Copying the publish to the H drive failed, so nothing was "
                     "published: %s" % e)
    return sent


def take_back_folder(path):
    """Take a publish that never finished off H: the folder and all it
    holds (Scout's Kill > Delete, for an upload that stopped half way;
    user, 2026-12-13). Never for a finished publish: H is add-only."""
    if is_cloud(path):
        item = cloud().item(path, fresh=True)
        if item:
            cloud().store.delete(item["id"])    # Drive takes the folder's files with it
            cloud().forget()
        return bool(item)
    if not os.path.isdir(path):
        return False
    for dirpath, _, names in os.walk(path):
        for n in names:
            unlock_local(os.path.join(dirpath, n))
    shutil.rmtree(path)
    return True


# ---------------------------------------------------------------------------
# Pipe stats: how long H takes, as data for RMIT's storage decision
# (project lead 2026-12-04: "actual data to send back to RMIT to help us
# decide on the best way to set the pipe up"). One small record per
# publish, added to <H root>\_pipeStats\<yyyy-mm>\ like any publish
# (add-only), so every machine's records end up in one place.
# ---------------------------------------------------------------------------

STATS_FOLDER = "_pipeStats"
UPLOADING, DONE, FAILED = "uploading", "uploaded", "upload failed"
PAUSED, KILLED = "upload paused", "upload killed"
PAUSE, KILL_KEEP, KILL_DELETE = "pause", "kill:keep", "kill:delete"     # Scout's controls
LIVE_RECENT = 20        # files the live progress keeps, for Scout's time left


def uploads_dir():
    """Where each send's live progress goes: Scout's folder (scout_api.home)
    \\uploads, so Scout lists uploads beside renders."""
    root = os.environ.get("SCOUT_HOME")
    if not root:
        if os.environ.get("LOCALAPPDATA"):
            base = os.environ["LOCALAPPDATA"]
        elif sys.platform == "darwin":
            base = os.path.expanduser("~/Library/Application Support")
        else:
            base = os.path.expanduser("~/.local/share")
        root = os.path.join(base, "scout")
    return os.path.join(root, "uploads")
_RECORDING = []         # the records being filled now (Drive requests go to each)


def control_path(upload_id):
    return os.path.join(uploads_dir(), upload_id + ".control")


def set_control(upload_id, what):
    """Scout tells a running upload to pause (PAUSE), carry on (None) or
    stop (KILL_KEEP / KILL_DELETE). It looks between files."""
    path = control_path(upload_id)
    if what is None:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        f.write(what)
    os.replace(path + ".tmp", path)


def get_control(upload_id):
    try:
        with open(control_path(upload_id)) as f:
            return f.read().strip()
    except (IOError, OSError):
        return ""


def storage_kind(path):
    """gdrive, server (a \\\\server\\share path) or drive."""
    if is_cloud(path):
        return "gdrive"
    return "server" if str(path).startswith(("\\\\", "//")) else "drive"


def _count_request(method, seconds, status):
    """gdrive's listener: each request, timed, into the open records."""
    for rec in list(_RECORDING):
        n = rec.requests.setdefault(method, [0, 0.0])
        n[0] += 1
        n[1] += seconds
        if not 200 <= int(status or 0) < 300:
            rec.bad += 1


def _network():
    """wifi or wired (Windows; best effort, "" if unknown)."""
    if os.name != "nt":
        return ""
    try:
        import subprocess
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True,
                             text=True, timeout=5, creationflags=0x08000000).stdout
        return "wifi" if re.search(r"^\s*State\s*:\s*connected", out, re.M | re.I) else "wired"
    except Exception:       # noqa: BLE001
        return ""


class Record(object):
    """How one send went: total and per-file times, bytes, Drive requests
    by kind (where the time goes: data or per-file bookkeeping). Writing
    it never fails a publish. No file names, and the login only from the
    caller (the pipe's sign-in, never the computer's user)."""

    def __init__(self, about, pairs):
        about = dict(about)
        self.root = about.pop("root")
        self.kind = about.pop("kind", "publish")
        restart = about.pop("restart", None)    # this machine's progress file only
        self.paused_s = 0.0
        self.started = time.time()
        self.check_seconds = 0.0
        self.files = []
        self.requests = {}
        self.bad = 0
        where = ""
        try:
            dsts = [d for _, d in pairs]
            common = os.path.commonpath(dsts) if len(dsts) > 1 else os.path.dirname(dsts[0])
            where = os.path.relpath(common, self.root)
        except (ValueError, IndexError):
            pass
        self.data = {"kind": self.kind, "about": about, "where": where,
                     "storage": storage_kind(self.root),
                     "started": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.started)),
                     "machine": _safe(os.environ.get("COMPUTERNAME") or ""),
                     "network": _network()}
        _RECORDING.append(self)
        # Live progress for Scout (user 2026-12-11: "tracks publish uploads
        # the same as it tracks renders. I am flying blind"): this machine
        # only, beside Scout's own files; nothing extra goes to H.
        self.upload_id = "U%s-%s" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(self.started)),
                                     os.urandom(2).hex())
        self.live_path = os.path.join(uploads_dir(), self.upload_id + ".json")
        sizes = []
        for src, _ in pairs:
            try:
                sizes.append(os.path.getsize(src))
            except OSError:
                sizes.append(0)
        self.live = {"upload_id": self.upload_id, "kind": self.kind, "about": about,
                     "where": where, "film": (where.split(os.sep) + [""])[0],
                     "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.started)),
                     "pid": os.getpid(), "machine": self.data["machine"],
                     "storage": self.data["storage"], "status": UPLOADING,
                     "files_total": len(pairs), "bytes_total": sum(sizes),
                     "files_done": 0, "bytes_done": 0, "recent": [], "error": "",
                     "dest": os.path.join(self.root, where) if where else self.root,
                     "restart": restart}
        self._live_at = 0.0
        self._write_live(force=True)

    def obey(self):
        """Scout's controls, between files: wait while paused (the time
        isn't counted), raise UploadKilled when killed."""
        while True:
            what = get_control(self.upload_id)
            if what.startswith("kill"):
                raise UploadKilled(keep=what == KILL_KEEP)
            if what != PAUSE:
                if self.live["status"] == PAUSED:
                    self.paused_s += time.time() - self.live.pop("paused_at", time.time())
                    self.live["status"] = UPLOADING
                    self._write_live(force=True)
                return
            if self.live["status"] != PAUSED:
                self.live.update(status=PAUSED, paused_at=time.time())
                self._write_live(force=True)
            time.sleep(1.0)

    def checked(self):
        self.check_seconds = time.time() - self.started

    def file(self, size, seconds):
        self.files.append([size, round(seconds, 2)])
        self.live["files_done"] += 1
        self.live["bytes_done"] += size
        self.live["recent"] = (self.live["recent"] + [[size, round(seconds, 2)]])[-LIVE_RECENT:]
        self._write_live()

    def _write_live(self, force=False):
        """The progress file, at most once a second (and at the end)."""
        now = time.time()
        if not force and now - self._live_at < 1.0:
            return
        self._live_at = now
        self.live["updated"] = now
        try:
            folder = os.path.dirname(self.live_path)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            tmp = "%s.%d.tmp" % (self.live_path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.live, f)
            os.replace(tmp, self.live_path)
        except Exception:       # noqa: BLE001 (progress never breaks a publish)
            pass

    def write(self, error):
        if self in _RECORDING:
            _RECORDING.remove(self)
        killed = isinstance(error, UploadKilled)
        seconds = round(time.time() - self.started - self.paused_s, 1)
        self.live.update(status=KILLED if killed else FAILED if error else DONE,
                         error=str(error)[:500] if error else "", seconds=seconds,
                         kept=bool(killed and error.keep))
        self._write_live(force=True)
        set_control(self.upload_id, None)
        self.data.update({
            "ok": error is None, "error": str(error)[:500] if error else "",
            "killed": killed, "seconds": seconds,
            "check_seconds": round(self.check_seconds, 1),
            "file_count": len(self.files), "bytes": sum(s for s, _ in self.files),
            "files": self.files,          # [bytes, seconds] in the order sent
            "requests": {m: [n, round(s, 1)] for m, (n, s) in sorted(self.requests.items())},
            "bad_requests": self.bad})
        try:
            return add_record(self.root, self.data, self.started)
        except Exception as e:      # noqa: BLE001 (stats never break a publish)
            print("Pipe stats not recorded: %s" % e)


def _safe(text):
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(text)).strip("-")


def add_record(root, data, when=None):
    """Add one stats record (a dict) to <root>\\_pipeStats\\<yyyy-mm>\\."""
    import tempfile
    import uuid
    t = time.localtime(when or time.time())
    name = "_".join(p for p in (time.strftime("%Y%m%d_%H%M%S", t), _safe(data.get("about", {}).get("login", "")),
                                _safe(data.get("kind", "")), uuid.uuid4().hex[:6]) if p) + ".json"
    temp = tempfile.mkdtemp(prefix="pipeStats_")
    local = os.path.join(temp, name)
    try:
        with open(local, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        return send([(local, os.path.join(root, STATS_FOLDER, time.strftime("%Y-%m", t), name))])[0]
    finally:
        shutil.rmtree(temp, ignore_errors=True)
