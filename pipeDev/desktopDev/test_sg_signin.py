# The pipe's ShotGrid sign-in (sg_signin): plain Python, no Maya, no Qt.
# ShotGrid's replies are faked, so nothing touches the real site, and the
# session goes in a temporary home folder. Run with any Python 3:
#     python test_sg_signin.py
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sg_signin

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


home = tempfile.mkdtemp(prefix="signin_home_")
sg_signin.session_path = lambda: os.path.join(home, ".mpPipe", sg_signin.SESSION_FILE)
sg_signin.POLL = 0

calls = []
replies = []


def fake_call(url, method, data=None):
    calls.append((method, url, data))
    return replies.pop(0)


sg_signin._call = fake_call
sg_signin.person = lambda site, token, login: {"id": 7, "name": "Chris Jones", "login": login,
                                               "rmit_id": "e123456"}

# Not signed in
check("no session: load() is None", sg_signin.load() is None)
try:
    sg_signin.require()
    refused = False
except sg_signin.NotSignedIn as e:
    refused = "pipingHot" in str(e)
check("no session: require() refuses and says to use pipingHot", refused)

# The whole sign-in: request, browser, two polls, approved
replies[:] = [(200, {"sessionRequestId": "abc", "url": "https://site/app_session_request/abc"}),
              (200, {"approved": False}),
              (200, {"approved": True, "sessionToken": "tok", "userLogin": "chris@rmit.edu.au"})]
opened = []
session = sg_signin.sign_in("https://dsc-sod-animation.shotgrid.autodesk.com/",
                            open_browser=lambda url: opened.append(url) or True,
                            keep_waiting=lambda: True)
sg_signin.WAIT_SECONDS = 180
check("asks the site for a sign-in as pipingHot, then polls it",
      calls[0][0] == "POST" and calls[0][1].endswith("/internal_api/app_session_request")
      and calls[0][2]["appName"] == "pipingHot"
      and [c[0] for c in calls[1:]] == ["PUT", "PUT"]
      and calls[1][1].endswith("/internal_api/app_session_request/abc"))
check("opens the site's url in the browser", opened == ["https://site/app_session_request/abc"])
check("the session: site (no trailing /), token, who, RMIT ID",
      session["site"] == "https://dsc-sod-animation.shotgrid.autodesk.com"
      and session["session_token"] == "tok" and session["login"] == "chris@rmit.edu.au"
      and session["rmit_id"] == "e123456" and session["name"] == "Chris Jones")
check("saved, and load() reads it back", sg_signin.load() == session)
check("require() gives it", sg_signin.require() == session)
sg_signin.sign_out()
check("sign out removes it", sg_signin.load() is None and not os.path.exists(sg_signin.session_path()))


def fails(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except sg_signin.SignInError as e:
        return str(e)
    return None


replies[:] = [(403, {})]
check("a site without app sign-in says so", "doesn't allow apps" in (fails(sg_signin.request_sign_in) or ""))
replies[:] = [(404, {})]
check("turned down or expired in the browser", "turned down" in (fails(
    sg_signin.wait_for_approval, "https://x", "abc", poll=0) or ""))
replies[:] = [(200, {"approved": False})] * 5
check("nobody approves in time", "Nobody approved" in (fails(
    sg_signin.wait_for_approval, "https://x", "abc", wait=0.05, poll=0.01) or ""))
replies[:] = []
check("stopped waiting (window closed) before approval", fails(
    sg_signin.wait_for_approval, "https://x", "abc", keep_waiting=lambda: False) is not None)
replies[:] = [(200, {"sessionRequestId": "abc", "url": "u"})]
check("no browser: says the url to open", "u" in (fails(
    sg_signin.sign_in, "https://x", open_browser=lambda url: False) or "")
      and sg_signin.load() is None)

check("a broken session file counts as not signed in",
      (os.makedirs(os.path.dirname(sg_signin.session_path()), exist_ok=True),
       open(sg_signin.session_path(), "w").write("{not json"))
      and sg_signin.load() is None)
check("site names and the same site",
      sg_signin.site_name("https://dsc-sod-animation.shotgrid.autodesk.com") == "dsc-sod-animation"
      and sg_signin.same_site("https://DSC.x.com/", "http://dsc.x.com")
      and not sg_signin.same_site("https://nfw.shotgrid.autodesk.com", sg_signin.SITE))
check("RMIT ID: the field first, else a student's number from their login / email",
      sg_signin.rmit_id_of({"sg_rmit_id": " E131988 "}) == "e131988"
      and sg_signin.rmit_id_of({"sg_rmit_id": None,
                                "login": "S4090889@student.rmit.edu.au"}) == "s4090889"
      and sg_signin.rmit_id_of({"login": "jax", "email": "s4090889@student.rmit.edu.au"})
      == "s4090889"
      and sg_signin.rmit_id_of({"login": "patrick@rmit.edu.au"}) == "")

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
