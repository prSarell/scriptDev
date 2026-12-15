"""
pipingHot's own updates (plain Python 3, no Qt, no Maya).

Only for the terminal install (install.ps1 / install.sh), whose app folder
holds a version.txt: pipingHot checks the release "pipingHot-latest" when
it starts and offers a newer one; updating copies the new files over its
own and brings the packages up to date with uv, like running the terminal
command again. A copy without version.txt (the pipe's install on Maya's
Python, or the repo) never checks: it updates with the pipe.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

RELEASE = (os.environ.get("PIPINGHOT_RELEASE") or
           "https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest")
HERE = os.path.dirname(os.path.abspath(__file__))
_NO_WINDOW = 0x08000000


def installed_version(folder=HERE):
    try:
        with open(os.path.join(folder, "version.txt"), "r") as f:
            return f.readline().strip() or None
    except OSError:
        return None


def latest_version(timeout=8):
    with urllib.request.urlopen(RELEASE + "/version.txt", timeout=timeout) as r:
        return r.read().decode("utf-8").strip().splitlines()[0].strip()


def is_newer(latest, current):
    """Versions are '<UTC date.time>-<commit>': newer = a later date.time."""
    if not (latest and current):
        return False
    return latest.split("-")[0] > current.split("-")[0]


def check(log=None):
    """The newer version on the release, or None (also when this copy
    doesn't update itself, or the release can't be reached)."""
    current = installed_version()
    if not current:
        return None
    try:
        latest = latest_version()
    except Exception:           # offline, GitHub down: just no offer
        return None
    return latest if is_newer(latest, current) else None


def _uv_paths(folder=HERE):
    """(uv, the venv's python, env) for the terminal install, or None."""
    root = os.path.dirname(folder)
    uv = os.path.join(root, "uv", "uv.exe" if os.name == "nt" else "uv")
    python = os.path.join(root, ".venv", "Scripts" if os.name == "nt" else "bin",
                          "python.exe" if os.name == "nt" else "python")
    if not (os.path.isfile(uv) and os.path.isfile(python)):
        return None
    env = dict(os.environ, UV_PYTHON_INSTALL_DIR=os.path.join(root, "python"),
               UV_CACHE_DIR=os.path.join(root, "cache"))
    return uv, python, env


def update(log=print, folder=HERE):
    """Download the latest pipingHot over this one and update its
    packages. Returns the version now installed."""
    temp = tempfile.mkdtemp(prefix="pipingHot_")
    try:
        zip_path = os.path.join(temp, "pipingHot.zip")
        log("Downloading %s/pipingHot.zip ..." % RELEASE)
        with urllib.request.urlopen(RELEASE + "/pipingHot.zip", timeout=60) as r, \
                open(zip_path, "wb") as f:
            shutil.copyfileobj(r, f)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(temp)
        new = os.path.join(temp, "pipingHot")
        if not os.path.isfile(os.path.join(new, "desktop_app.py")):
            raise RuntimeError("The download isn't a pipingHot release.")
        for base, _, names in os.walk(new):
            dest = os.path.join(folder, os.path.relpath(base, new))
            os.makedirs(dest, exist_ok=True)
            for name in names:
                shutil.copy2(os.path.join(base, name), os.path.join(dest, name))
        uv = _uv_paths(folder)
        if uv:
            log("Updating its packages...")
            subprocess.run([uv[0], "pip", "install", "--quiet", "--python", uv[1], "-r",
                            os.path.join(folder, "requirements_desktop.txt")], env=uv[2],
                           check=True, capture_output=True,
                           creationflags=_NO_WINDOW if os.name == "nt" else 0)
        version = installed_version(folder)
        log("Updated to %s." % version)
        return version
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def code_stamp(folder=HERE):
    """A fingerprint of pipingHot's own code (every .py in its folder).
    A running pipingHot keeps the code it started with, so if the pipe's
    installer (or an update) replaces the files while it's open, the stamp
    changes and it must restart before doing anything (project lead,
    2026-12-14: two edits went out from a window opened a minute before
    the update, with the old code)."""
    digest = hashlib.sha1()
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".py"))
    except OSError:
        return None
    for name in names:
        try:
            with open(os.path.join(folder, name), "rb") as f:
                digest.update(name.encode("utf-8") + b"\0" + f.read() + b"\0")
        except OSError:
            digest.update(name.encode("utf-8") + b"\0?\0")
    return digest.hexdigest()


def code_changed(stamp, folder=HERE):
    """True when pipingHot's files are no longer the ones it started with."""
    return bool(stamp) and code_stamp(folder) not in (None, stamp)


def restart():
    """Start pipingHot again (the caller then quits)."""
    subprocess.Popen([sys.executable, os.path.join(HERE, "desktop_app.py")],
                     cwd=os.path.dirname(HERE), close_fds=True)
