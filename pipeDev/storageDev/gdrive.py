"""
Google Drive as the pipe's H (the cloud storage part; DECIDED 2026-12-03).

Plain Python 3 (urllib only): Maya's Python has none of Google's
libraries, and students shouldn't have to install any.

- Sign-in: Google's desktop-app flow. The first time, a browser opens, the
  person signs in with their own Google account and clicks Allow. The
  refresh token is kept beside the client file, so later runs don't ask
  (in the app's Testing mode Google asks again about once a week).
- The client file (gdrive_client_secret.json, from the rmitPipe Google
  Cloud project) and the token live in Maya's prefs, never in git.

The rules this has to keep (pipeDev/CLAUDE.md 3): H behaves like the T7.
Publish is done only when Google confirms every file (checksum); scratch
holds only what a scene uses.
"""

import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3"
SCOPE = "https://www.googleapis.com/auth/drive"
FOLDER = "application/vnd.google-apps.folder"
FILE_FIELDS = "id,name,mimeType,size,md5Checksum,modifiedTime,createdTime,parents"
CLIENT_FILE = "gdrive_client_secret.json"
TOKEN_FILE = "gdrive_token.json"


class DriveError(RuntimeError):
    pass


# Every request to Google Drive, timed, in %TEMP%\pipe_gdrive.log (kept
# small): where the pipe waits on Drive, and the gaps where it doesn't.
LOG_PATH = os.path.join(os.environ.get("TEMP") or os.path.expanduser("~"), "pipe_gdrive.log")
_log_lock = threading.Lock()
# Called with (method, seconds, status) after every request: hfs counts
# them into the pipe stats record of the publish they belong to.
LISTENERS = []


def log_request(method, url, seconds, status, size=0):
    for listen in list(LISTENERS):
        try:
            listen(method, seconds, status)
        except Exception:   # noqa: BLE001 (stats never break the pipe)
            pass
    try:
        with _log_lock:
            if os.path.isfile(LOG_PATH) and os.path.getsize(LOG_PATH) > 5 * 1024 * 1024:
                os.replace(LOG_PATH, LOG_PATH + ".old")
            what = urllib.parse.urlparse(url)
            query = urllib.parse.parse_qs(what.query).get("q", [""])[0][:60]
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write("%s %-6s %6.2fs %s %7d %s %s %s\n" % (
                    time.strftime("%H:%M:%S"), method, seconds, status, size,
                    threading.current_thread().name[:12], what.path[-40:], query))
    except Exception:   # noqa: BLE001 (the log never breaks the pipe)
        pass


def settings_dir():
    """Where the client file and the token live: $PIPE_GDRIVE_DIR, else
    Maya 2027's prefs."""
    if os.environ.get("PIPE_GDRIVE_DIR"):
        return os.environ["PIPE_GDRIVE_DIR"]
    try:                    # in Maya: its prefs, wherever MAYA_APP_DIR puts them
        import maya.cmds as cmds
        prefs = cmds.internalVar(userPrefDir=True)
        if prefs:
            return os.path.normpath(prefs)
    except Exception:       # noqa: BLE001 (plain Python, or Maya not started)
        pass
    return os.path.join(os.path.expanduser("~"), "Documents", "maya", "2027", "prefs")


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_client(folder=None):
    path = os.path.join(folder or settings_dir(), CLIENT_FILE)
    if not os.path.isfile(path):
        raise DriveError("No Google Drive client file at %s." % path)
    data = _read_json(path)
    client = data.get("installed") or data.get("web")
    if not client:
        raise DriveError("%s isn't a Google OAuth client file." % path)
    return client


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------

def _post_form(url, fields, opener=None):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    try:
        with (opener or urllib.request.urlopen)(req) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise DriveError("Google refused the sign-in (%s): %s"
                         % (e.code, e.read().decode(errors="replace")[:300]))


def pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def auth_url(client, redirect_uri, challenge, state):
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect_uri,
        "response_type": "code", "scope": SCOPE, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent"})


def _wait_for_code(timeout, log):
    """A one-shot web server on this computer that Google sends the
    sign-in answer to. Returns (redirect_uri, wait) where wait() gives the
    query parameters."""
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" not in query and "error" not in query:
                self.send_response(404)
                self.end_headers()
                return
            got.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in query
            self.wfile.write((
                "<html><body style='font-family:sans-serif;padding:2em'><h2>%s</h2>"
                "<p>You can close this tab and go back to the pipe.</p></body></html>"
                % ("Signed in to Google Drive." if ok else "Sign-in didn't finish.")).encode())

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    redirect = "http://127.0.0.1:%d" % server.server_address[1]

    def wait():
        end = time.time() + timeout
        try:
            while not got and time.time() < end:
                server.handle_request()
        finally:
            server.server_close()
        if not got:
            raise DriveError("No answer from Google within %d minutes." % (timeout // 60))
        if "error" in got:
            raise DriveError("Google sign-in stopped: %s" % got["error"])
        return got

    return redirect, wait


def sign_in(folder=None, timeout=300, log=print, open_browser=webbrowser.open):
    """Ask the person to sign in (browser) and keep their refresh token.
    Returns the token dict."""
    folder = folder or settings_dir()
    client = load_client(folder)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(16)
    redirect, wait = _wait_for_code(timeout, log)
    url = auth_url(client, redirect, challenge, state)
    log("Opening Google's sign-in page. If it doesn't open, paste this into a browser:\n" + url)
    open_browser(url)
    got = wait()
    if got.get("state") != state:
        raise DriveError("Google's answer didn't match this sign-in; try again.")
    token = _post_form(TOKEN_URL, {
        "code": got["code"], "client_id": client["client_id"],
        "client_secret": client.get("client_secret", ""), "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier})
    token["expires_at"] = time.time() + int(token.get("expires_in", 3600)) - 60
    _save_token(folder, token)
    log("Signed in to Google Drive.")
    return token


def _save_token(folder, token):
    path = os.path.join(folder, TOKEN_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(token, f)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# The Drive connection
# ---------------------------------------------------------------------------

class Drive(object):
    """A signed-in Google Drive. Drive(sign_in_if_needed=True) opens the
    browser only when there's no usable token."""

    def __init__(self, folder=None, sign_in_if_needed=True, log=print, opener=None):
        self.folder = folder or settings_dir()
        self.log = log
        self.opener = opener or urllib.request.urlopen
        self.client = load_client(self.folder)
        path = os.path.join(self.folder, TOKEN_FILE)
        self.token = _read_json(path) if os.path.isfile(path) else None
        if not (self.token and self.token.get("refresh_token")):
            if not sign_in_if_needed:
                raise DriveError("Not signed in to Google Drive yet.")
            self.token = sign_in(self.folder, log=log)

    # -- tokens --
    def _access(self):
        if time.time() < self.token.get("expires_at", 0):
            return self.token["access_token"]
        try:
            fresh = _post_form(TOKEN_URL, {
                "client_id": self.client["client_id"],
                "client_secret": self.client.get("client_secret", ""),
                "refresh_token": self.token["refresh_token"],
                "grant_type": "refresh_token"}, opener=self.opener)
        except DriveError:
            # Testing-mode tokens run out after about a week: sign in again.
            self.log("Google asks you to sign in again.")
            self.token = sign_in(self.folder, log=self.log)
            return self.token["access_token"]
        self.token.update(access_token=fresh["access_token"],
                          expires_at=time.time() + int(fresh.get("expires_in", 3600)) - 60)
        _save_token(self.folder, self.token)
        return self.token["access_token"]

    def request(self, method, url, params=None, body=None, headers=None, raw=False):
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        for attempt in range(4):
            req = urllib.request.Request(url, data=body, method=method)
            req.add_header("Authorization", "Bearer " + self._access())
            for k, v in (headers or {}).items():
                req.add_header(k, v)
            started = time.time()
            try:
                with self.opener(req) as r:
                    data = r.read()
                    log_request(method, url, time.time() - started, 200, len(data))
                    return data if raw else (json.loads(data.decode()) if data else {})
            except urllib.error.HTTPError as e:
                log_request(method, url, time.time() - started, e.code)
                text = e.read().decode(errors="replace")
                if e.code == 401 and attempt == 0:
                    self.token["expires_at"] = 0        # refresh and try again
                    continue
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                if (e.code == 403 and ("Quota exceeded" in text or "ateLimit" in text)
                        and attempt < 3):
                    # Google's requests-per-minute limit: wait, then go on.
                    time.sleep(15 * (attempt + 1))
                    continue
                raise DriveError("Google Drive said %s: %s" % (e.code, text[:300]))
        raise DriveError("Google Drive didn't answer.")

    # -- reading --
    def get(self, file_id):
        return self.request("GET", "%s/files/%s" % (API, file_id),
                            {"fields": FILE_FIELDS, "supportsAllDrives": "true"})

    def children(self, folder_id):
        """Everything directly in a folder (not in the bin), by name."""
        return self.search("'%s' in parents and trashed = false" % folder_id)

    def search(self, q, fields=FILE_FIELDS):
        """Every item matching a Drive query, a page of 1000 at a time:
        e.g. every folder this account can see, in a few requests rather
        than one per folder."""
        out, page = [], None
        while True:
            params = {"q": q,
                      "fields": "nextPageToken,files(%s)" % fields,
                      "pageSize": 1000, "supportsAllDrives": "true",
                      "includeItemsFromAllDrives": "true"}
            if page:
                params["pageToken"] = page
            data = self.request("GET", API + "/files", params)
            out.extend(data.get("files", []))
            page = data.get("nextPageToken")
            if not page:
                return sorted(out, key=lambda f: f["name"].lower())


    # -- writing (hfs.CloudH's store calls) --
    def make_folder(self, parent_id, name):
        body = json.dumps({"name": name, "mimeType": FOLDER, "parents": [parent_id]}).encode()
        return self.request("POST", API + "/files",
                            {"fields": FILE_FIELDS, "supportsAllDrives": "true"},
                            body=body, headers={"Content-Type": "application/json"})

    def upload(self, local, parent_id, name, chunk=8 * 1024 * 1024):
        """Resumable upload (any size). Returns the new item, with Google's
        md5Checksum of what it stored."""
        size = os.path.getsize(local)
        meta = json.dumps({"name": name, "parents": [parent_id]}).encode()
        url = (UPLOAD_API + "/files?" + urllib.parse.urlencode(
            {"uploadType": "resumable", "fields": FILE_FIELDS, "supportsAllDrives": "true"}))
        req = urllib.request.Request(url, data=meta, method="POST")
        req.add_header("Authorization", "Bearer " + self._access())
        req.add_header("Content-Type", "application/json; charset=UTF-8")
        req.add_header("X-Upload-Content-Length", str(size))
        try:
            with self.opener(req) as r:
                session = r.headers["Location"]
        except urllib.error.HTTPError as e:
            raise DriveError("Google Drive refused the upload of %s (%s): %s"
                             % (name, e.code, e.read().decode(errors="replace")[:300]))
        with open(local, "rb") as f:
            start = 0
            while True:
                piece = f.read(chunk)
                end = start + len(piece) - 1
                req = urllib.request.Request(session, data=piece, method="PUT")
                req.add_header("Authorization", "Bearer " + self._access())
                if size:
                    req.add_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
                try:
                    with self.opener(req) as r:
                        return json.loads(r.read().decode())      # 200/201: all there
                except urllib.error.HTTPError as e:
                    if e.code != 308:                               # 308: send the next piece
                        raise DriveError("Uploading %s failed (%s): %s" % (
                            name, e.code, e.read().decode(errors="replace")[:300]))
                start = end + 1

    def read(self, file_id):
        return self.request("GET", "%s/files/%s" % (API, file_id),
                            {"alt": "media", "supportsAllDrives": "true"}, raw=True)

    def download(self, file_id, local):
        url = "%s/files/%s?%s" % (API, file_id, urllib.parse.urlencode(
            {"alt": "media", "supportsAllDrives": "true"}))
        req = urllib.request.Request(url)
        req.add_header("Authorization", "Bearer " + self._access())
        tmp = local + ".part"
        try:
            with self.opener(req) as r, open(tmp, "wb") as f:
                for block in iter(lambda: r.read(1024 * 1024), b""):
                    f.write(block)
        except urllib.error.HTTPError as e:
            raise DriveError("Downloading from Google Drive failed (%s)." % e.code)
        os.replace(tmp, local)
        return local

    def delete(self, file_id):
        self.request("DELETE", "%s/files/%s" % (API, file_id), {"supportsAllDrives": "true"})

    def lock(self, file_id):
        """Drive's nearest to read-only: a content restriction (an editor
        can still lift it on the website)."""
        body = json.dumps({"contentRestrictions": [
            {"readOnly": True, "reason": "Published by the pipe: add a new version instead."}]})
        self.request("PATCH", "%s/files/%s" % (API, file_id),
                     {"supportsAllDrives": "true", "fields": "id"},
                     body=body.encode(), headers={"Content-Type": "application/json"})


UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"


def is_folder(item):
    return item.get("mimeType") == FOLDER
