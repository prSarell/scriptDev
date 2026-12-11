"""
Build pipingHot's release files (staff desktop tool, plain Python 3).

    python pipeDev/desktopDev/build_pipinghot.py [out folder]

Writes into out (default pipeDev/desktopDev/dist/, gitignored):
    pipingHot.zip   pipingHot/<the app files>, requirements, version.txt
    install.ps1     the Windows terminal install / update
    install.sh      the macOS terminal install / update
    version.txt     the version alone, for pipingHot's update check

The GitHub workflow (.github/workflows/release-pipinghot.yml) runs this on
every change to pipeDev/desktopDev on main and puts the four files on the
release "pipingHot-latest". Staff without Maya install and update with one
line in a terminal (user, 2026-12-02: "I like that a lot"):
    Windows:  irm https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest/install.ps1 | iex
    macOS:    curl -fsSL https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest/install.sh | bash
No ShotGrid key goes in: the release is public.
"""

import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "pipeDev", "pipelineInstaller"))
import build_zip  # noqa: E402  (DESKTOP_FILES: the same list the pipe install copies)

EXTRA_FILES = ["requirements_desktop.txt"]
INSTALLERS = ["install.ps1", "install.sh"]
TOP = "pipingHot"


def version():
    """'2026.12.02.0315-03297e0': the last commit's UTC time (sorts by age)
    and its hash; the build time when there's no git."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%ct %h"], cwd=REPO,
                             capture_output=True, text=True, check=True).stdout.split()
        when, sha = datetime.fromtimestamp(int(out[0]), timezone.utc), out[1]
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        when, sha = datetime.now(timezone.utc), "local"
    return "%s-%s" % (when.strftime("%Y.%m.%d.%H%M"), sha)


def build(out=None):
    out = out or os.path.join(HERE, "dist")
    os.makedirs(out, exist_ok=True)
    ver = version()
    files = build_zip.DESKTOP_FILES + EXTRA_FILES
    missing = [f for f in files + INSTALLERS if not os.path.isfile(os.path.join(HERE, *f.split("/")))]
    if missing:
        sys.exit("Missing: %s" % ", ".join(missing))
    zip_path = os.path.join(out, "pipingHot.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            z.write(os.path.join(HERE, *rel.split("/")), "%s/%s" % (TOP, rel))
        z.writestr(TOP + "/version.txt", ver + "\n")
    for name in INSTALLERS:
        shutil.copy2(os.path.join(HERE, name), os.path.join(out, name))
    with open(os.path.join(out, "version.txt"), "w") as f:
        f.write(ver + "\n")
    print("pipingHot %s -> %s (%d files)" % (ver, out, len(files) + 1))
    return out


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else None)
