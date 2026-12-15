"""
Signing in to ShotGrid as yourself (user 2026-12-07: "make the shotgrid
login happen through pipingHot and then that filters out to all the
tools"). Plain Python 3 (standard library; shotgun_api3 to connect), so
pipingHot and Maya share it.

pipingHot's Sign in button asks the site for a sign-in request, opens it
in the browser, where the person signs in with their own account (dsc uses
Autodesk accounts, so there's no password to type here) and approves it,
then collects a session for them. The session is saved per person, per
computer, in ~/.mpPipe/shotgrid_session.json, with the site it belongs to
and who it is (name, ShotGrid login, RMIT ID from HumanUser.sg_rmit_id).
Every pipe tool connects with it, as that person, to that site: the site
and who you are come from the sign-in, never from a settings file or the
Windows login. Without a session (or once it has expired) the tools
refuse and say to sign in.

This is ShotGrid's own app sign-in, the one Autodesk's Toolkit uses
(tk-core authentication/app_session_launcher.py): POST
/internal_api/app_session_request, open its url, then PUT
/internal_api/app_session_request/<id> until it's approved.

Who you are never comes from Google (or whatever H is stored on): that
sign-in is storage only (user 2026-12-07: Google Drive is a temporary H).
"""

import datetime
import json
import os
import platform
import re
import time
import urllib.error
import urllib.parse
import urllib.request

# The pipe's ShotGrid site. One place to change when the site moves.
SITE = "https://dsc-sod-animation.shotgrid.autodesk.com"
APP_NAME = "pipingHot"
RMIT_ID_FIELD = "sg_rmit_id"
SESSION_FILE = "shotgrid_session.json"
WAIT_SECONDS = 180          # how long the browser has to approve it
POLL_SECONDS = 2


class SignInError(Exception):
    pass


class NotSignedIn(SignInError):
    pass


def session_path():
    # MPPIPE_SIGNIN_FILE: the pipe's tests use their own (run_tests.py), so
    # a real sign-in on the machine never leaks into them.
    return os.environ.get("MPPIPE_SIGNIN_FILE") or os.path.join(
        os.path.expanduser("~"), ".mpPipe", SESSION_FILE)


def same_site(a, b):
    def norm(u):
        return (u or "").strip().lower().rstrip("/").replace("http://", "https://")
    return norm(a) == norm(b)


def site_name(url):
    """dsc-sod-animation from https://dsc-sod-animation.shotgrid.autodesk.com"""
    return (urllib.parse.urlparse(url or "").hostname or url or "").split(".")[0]


# ---------------------------------------------------------------------------
# The sign-in itself
# ---------------------------------------------------------------------------

def _call(url, method, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"User-Agent": APP_NAME})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, OSError) as e:
        raise SignInError("Can't reach ShotGrid (%s): %s" % (site_name(url), e))


def request_sign_in(site=SITE):
    """(request id, the url to open in the browser)."""
    code, data = _call(site.rstrip("/") + "/internal_api/app_session_request", "POST",
                       {"appName": APP_NAME, "machineId": platform.node()})
    if code == 403:
        raise SignInError("%s doesn't allow apps to sign people in (ask the site admin to "
                          "turn on the app session launcher)." % site_name(site))
    if code != 200 or not data.get("sessionRequestId") or not data.get("url"):
        raise SignInError("ShotGrid didn't start a sign-in (HTTP %s)." % code)
    return data["sessionRequestId"], data["url"]


def wait_for_approval(site, request_id, keep_waiting=lambda: True, wait=WAIT_SECONDS,
                      poll=POLL_SECONDS):
    """(ShotGrid login, session token) once the browser approves it."""
    url = site.rstrip("/") + "/internal_api/app_session_request/%s" % request_id
    start = time.time()
    while keep_waiting() and time.time() - start < wait:
        time.sleep(poll)
        code, data = _call(url, "PUT")
        if code == 404:
            raise SignInError("The sign-in was turned down in the browser, or it ran out of "
                              "time. Try again.")
        if code != 200:
            raise SignInError("ShotGrid stopped the sign-in (HTTP %s)." % code)
        if data.get("approved"):
            if not (data.get("sessionToken") and data.get("userLogin")):
                raise SignInError("ShotGrid approved the sign-in but sent no session.")
            return data["userLogin"], data["sessionToken"]
    raise SignInError("Nobody approved the sign-in in the browser within %d minutes. "
                      "Try again." % (wait // 60))


def _shotgun():
    """shotgun_api3: Maya already has it; pipingHot finds it next to this
    file or in Maya's scripts folder (as h_sync does), whatever ran first."""
    import sys
    home = os.path.expanduser("~")
    for folder in (os.path.dirname(os.path.abspath(__file__)),
                   os.path.join(home, "Documents", "maya", "scripts"),
                   os.path.join(home, "Library", "Preferences", "Autodesk", "maya", "scripts")):
        if os.path.isdir(os.path.join(folder, "shotgun_api3")) and folder not in sys.path:
            sys.path.append(folder)
    try:
        import shotgun_api3
    except ImportError:
        raise SignInError("shotgun_api3 isn't available here (it comes with the pipe's "
                          "Maya install).")
    return shotgun_api3


# A student's number starts their RMIT login and email
# (s4090889@student.rmit.edu.au): read from there when their RMIT ID field
# is still empty (user 2026-12-07: "student emails addresses start with the
# student number ... piping hot can harvest the student numbers from their
# emails"). As sg_people.student_id_of; kept here so Maya needs only this file.
_STUDENT_LOGIN = re.compile(r"^(s\d{7})@", re.IGNORECASE)


def rmit_id_of(user):
    """The RMIT ID field, else a student's number from their login / email."""
    rmit_id = (user.get(RMIT_ID_FIELD) or "").strip().lower()
    if rmit_id:
        return rmit_id
    for value in (user.get("login"), user.get("email")):
        m = _STUDENT_LOGIN.match((value or "").strip())
        if m:
            return m.group(1).lower()
    return ""


def person(site, token, login):
    """{name, login, id, rmit_id} of the person signed in."""
    sg = _shotgun().Shotgun(site, session_token=token)
    user = sg.find_one("HumanUser", [["login", "is", login]],
                       ["name", "login", "email", RMIT_ID_FIELD])
    if not user:
        raise SignInError("ShotGrid signed you in as %s but can't find that person." % login)
    return {"id": user["id"], "name": user.get("name") or login, "login": user["login"],
            "rmit_id": rmit_id_of(user)}


def sign_in(site=SITE, open_browser=None, keep_waiting=lambda: True, log=None):
    """The whole sign-in: open the browser, wait for approval, save the
    session. Returns the session."""
    import webbrowser
    open_browser = open_browser or webbrowser.open
    request_id, url = request_sign_in(site)
    if log:
        log("Sign in to %s in your browser and click Approve..." % site_name(site))
    if not open_browser(url):
        raise SignInError("Couldn't open a browser. Open this to sign in:\n%s" % url)
    login, token = wait_for_approval(site, request_id, keep_waiting)
    session = dict(person(site, token, login), site=site.rstrip("/"), session_token=token,
                   signed_in=datetime.datetime.now().isoformat(timespec="seconds"))
    save(session)
    return session


# ---------------------------------------------------------------------------
# The saved session
# ---------------------------------------------------------------------------

def save(session):
    path = session_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(session, f, indent=1)
    os.replace(path + ".part", path)


def load():
    """The saved session, or None."""
    try:
        with open(session_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("site") and data.get("session_token"):
        return data
    return None


def sign_out():
    try:
        os.remove(session_path())
    except OSError:
        pass


HOW_TO_SIGN_IN = "Open pipingHot and click Sign in to ShotGrid (bottom of the window)."


def require():
    """The session, or NotSignedIn saying how to sign in."""
    session = load()
    if not session:
        raise NotSignedIn("You're not signed in to ShotGrid, so the pipe can't tell who you "
                          "are.\n" + HOW_TO_SIGN_IN)
    return session


def connect(session=None):
    """A shotgun_api3 connection as the signed-in person."""
    session = session or require()
    return _shotgun().Shotgun(session["site"], session_token=session["session_token"])


def check(session=None):
    """The session if ShotGrid still takes it (one small request), else
    NotSignedIn: expired or signed out on the site."""
    session = session or require()
    if session.get("test_only"):        # run_tests.py's stand-in: no site to ask
        return session
    try:
        connect(session).find_one("HumanUser", [["id", "is", session["id"]]], ["id"])
    except SignInError:
        raise
    except Exception as e:                  # noqa: BLE001 (AuthenticationFault, network)
        if "auth" in type(e).__name__.lower() or "session" in str(e).lower():
            raise NotSignedIn("Your ShotGrid sign-in has expired.\n" + HOW_TO_SIGN_IN)
        raise SignInError("Can't reach ShotGrid (%s): %s" % (site_name(session["site"]), e))
    return session
