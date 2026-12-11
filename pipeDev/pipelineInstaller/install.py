"""
mpPipe Installer (staff testing)
================================
Drag and drop this file onto the Maya viewport to install the film
pipeline tools (Publish, Build, layout tools, renderSub) and the mpPipe, mpLayout, mpModel and mpLighting shelves.
It also puts icons on the desktop: pipingHot (the staff desktop tool,
copied to Documents\\maya\\pipingHot, run on this Maya's Python), Scout
(every render in a project, outside Maya) and, when Gaffer is installed
(gaffer/install.py), Gaffer.

Works from the unzipped mpPipe package (scripts/ and icons/ beside this
file), or straight from the scriptDev repo (pipeDev/pipelineInstaller/),
where it takes the files from their source folders, using the same list
as build_zip.py.

Needs mpToolSet installed first: it supplies the ShotGrid connection
(shotgridConnect, shotgun_api3 and the connection settings). This package
never contains ShotGrid credentials.

To remove everything again, drag uninstall.py onto the viewport.
"""

import os
import sys
import shutil
import maya.cmds as cmds
import maya.mel as mel


_MANIFEST_NAME = "mpPipe_manifest.txt"
_TITLE = "mpPipe Installer"

# Startup block in the user's scripts/userSetup.py: sets up $PIPE_SCRATCH
# (pipeEnv.py) before any scene opens, so shot references load from
# whichever drive the shot is on (spec §3i "Reference paths that work on
# any drive"). Marked so it can be replaced on reinstall and removed by
# uninstall.py without touching anything else in the file (mpToolSet and
# mpInstaller keep their own lines there).
_US_START = "# -- mpPipe BEGIN --"
_US_END = "# -- mpPipe END --"
_US_BLOCK = (
    _US_START + "\n"
    "try:\n"
    "    import pipeEnv; pipeEnv.install()\n"
    "except Exception as _mpPipe_error:\n"
    "    print('mpPipe: PIPE_SCRATCH not set up: %s' % _mpPipe_error)\n"
    "try:\n"
    "    import maya.cmds as _mpPipe_cmds, shelfOrder\n"
    "    _mpPipe_cmds.evalDeferred(shelfOrder.order, lowestPriority=True)\n"
    "except Exception as _mpPipe_error:\n"
    "    print('mpPipe: shelves not put in order: %s' % _mpPipe_error)\n"
    + _US_END + "\n")


def _scripts_dir():
    return os.path.join(cmds.internalVar(userAppDir=True), "scripts").replace("\\", "/")


def _prefs_dir():
    return cmds.internalVar(userPrefDir=True).replace("\\", "/")


def _icons_dir():
    return os.path.join(_prefs_dir(), "icons").replace("\\", "/")


def _shelves_dir():
    return os.path.join(_prefs_dir(), "shelves").replace("\\", "/")


def _copy_all(src_dir, dst_dir, ext):
    copied = []
    os.makedirs(dst_dir, exist_ok=True)
    for name in sorted(os.listdir(src_dir)):
        src = os.path.join(src_dir, name)
        if os.path.isfile(src) and name.lower().endswith(ext):
            dst = os.path.join(dst_dir, name).replace("\\", "/")
            shutil.copy2(src, dst)
            copied.append(dst)
    return copied


def _build_shelf(config_path):
    config = {}
    with open(config_path, "r", encoding="utf-8") as f:
        exec(f.read(), config)
    name = config["SHELF_NAME"]
    if cmds.shelfLayout(name, exists=True):
        cmds.deleteUI(name, layout=True)
    top = mel.eval("$tmpVar=$gShelfTopLevel")
    cmds.shelfLayout(name, parent=top)
    for btn in config["BUTTONS"]:
        icon = os.path.join(_icons_dir(), btn["icon"]).replace("\\", "/")
        cmds.shelfButton(parent=name, label=btn["label"], annotation=btn["tooltip"],
                         image1=icon if os.path.isfile(icon) else btn["icon"],
                         command=btn["command"], sourceType="python")
    cmds.saveAllShelves(top)
    return name, len(config["BUTTONS"])


def _order_shelves():
    """The shelves left to right in work-flow order (shelfOrder.py, just
    copied into scripts/), saved so Maya opens with them that way."""
    import importlib
    try:
        import shelfOrder
        importlib.reload(shelfOrder)
        shelfOrder.order()
        cmds.saveAllShelves(mel.eval("$tmpVar=$gShelfTopLevel"))
    except Exception as e:
        print("mpPipe: shelves not put in order: %s" % e)


def _patch_usersetup():
    """Add (or replace) the mpPipe block at the end of userSetup.py, then
    run it now so this session is set up without restarting Maya."""
    import re
    path = os.path.join(_scripts_dir(), "userSetup.py").replace("\\", "/")
    content = ""
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    content = re.sub(r"\n?" + re.escape(_US_START) + r".*?" + re.escape(_US_END) + r"\n?",
                     "\n", content, flags=re.DOTALL)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.rstrip("\n") + ("\n\n" if content.strip() else "") + _US_BLOCK)
    import importlib
    import pipeEnv
    importlib.reload(pipeEnv)
    return path, pipeEnv.install()


def _check_dependencies():
    """What the tools need from mpToolSet / the machine. Returns warnings."""
    warnings = []
    try:
        import shotgridConnect                      # noqa: F401
    except ImportError:
        warnings.append("shotgridConnect not found: install mpToolSet first "
                        "(Publish needs it for ShotGrid).")
    try:
        import shotgun_api3                         # noqa: F401
    except ImportError:
        warnings.append("shotgun_api3 not found: install mpToolSet first.")
    if not os.path.isfile(os.path.join(_prefs_dir(), "shotSub_config.json")):
        warnings.append("No ShotGrid connection settings (shotSub_config.json): "
                        "install mpToolSet from its release zip.")
    rv = [p for p in ("C:/Program Files/Autodesk", "C:/Program Files/Shotgun",
                      "C:/Program Files/ShotGrid")
          if os.path.isdir(p) and any(n.startswith("RV-") for n in os.listdir(p))]
    if not rv and not shutil.which("rvio"):
        warnings.append("RV not found: publishes will reach ShotGrid with a "
                        "thumbnail but no playable movie.")
    return warnings


def _copy_files(paths, dst_dir):
    os.makedirs(dst_dir, exist_ok=True)
    copied = []
    for src in paths:
        dst = os.path.join(dst_dir, os.path.basename(src)).replace("\\", "/")
        shutil.copy2(src, dst)
        copied.append(dst)
    return copied


def _read_version(root):
    path = os.path.join(root, "version.txt")
    if not os.path.isfile(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def _package_desktop(root):
    """[(source, path inside pipingHot)] from the package's pipingHot folder."""
    top = os.path.join(root, "pipingHot")
    found = []
    for folder, _, names in os.walk(top):
        for name in names:
            if "__pycache__" not in folder:
                src = os.path.join(folder, name)
                found.append((src, os.path.relpath(src, top).replace("\\", "/")))
    return sorted(found)


def _sources(root):
    """(script files, icons folders, shelf configs, build label, pipingHot
    files): from the unzipped package this file sits in, or from the repo's
    source folders when it's run from pipeDev/pipelineInstaller (same list
    as build_zip). One shelf per config: mpPipe, then mpLayout (2026-10-23),
    mpModel (2026-10-30), mpLighting (2026-11-13)."""
    scripts_dir = os.path.join(root, "scripts")
    if os.path.isdir(scripts_dir):
        scripts = [os.path.join(scripts_dir, n) for n in sorted(os.listdir(scripts_dir))
                   if n.lower().endswith(".py")]
        configs = [os.path.join(root, n) for n in sorted(os.listdir(root))
                   if n.startswith("shelf_config") and n.endswith(".py")]
        return (scripts, [os.path.join(root, "icons")], configs, _read_version(root),
                _package_desktop(root))
    if not os.path.isfile(os.path.join(root, "build_zip.py")):
        raise RuntimeError("No scripts folder next to this installer (%s). Use the "
                           "unzipped mpPipe package, or the repo's pipelineInstaller." % root)
    import importlib
    from datetime import datetime
    sys.path.insert(0, root)
    try:
        import build_zip
        importlib.reload(build_zip)
    finally:
        sys.path.remove(root)
    scripts = [os.path.join(build_zip.REPO, *(folder.split("/") + [name]))
               for folder, name in build_zip.SCRIPTS]
    desktop = [(os.path.join(build_zip.REPO, *(build_zip.DESKTOP_DIR.split("/") + rel.split("/"))),
                rel) for rel in build_zip.DESKTOP_FILES]
    missing = [p for p in scripts + [src for src, _ in desktop] if not os.path.isfile(p)]
    if missing:
        raise RuntimeError("Missing source files:\n  " + "\n  ".join(missing))
    version = "from repo %s (%s)" % (datetime.now().strftime("%Y-%m-%d %H:%M"),
                                     build_zip._git_hash())
    return (scripts, [os.path.join(d, "icons") for d in build_zip.SHELF_DIRS],
            [os.path.join(d, "shelf_config.py") for d in build_zip.SHELF_DIRS], version,
            desktop)


# ---------------------------------------------------------------------------
# Desktop icons (user, 2026-12-02): pipingHot, the staff desktop tool, and
# Gaffer.
# ---------------------------------------------------------------------------

_PIPINGHOT = "pipingHot"
_NO_WINDOW = 0x08000000                 # subprocess: no console flash on Windows


def _pipinghot_dir():
    """Documents\\maya\\pipingHot (per user, no admin rights needed)."""
    return os.path.join(os.path.normpath(cmds.internalVar(userAppDir=True)), _PIPINGHOT)


def _mayapy():
    """This Maya's Python: pipingHot runs on it (PySide6 comes with Maya,
    shotgun_api3 with mpToolSet), so teachers with Maya need no other
    Python. Teachers without Maya use pipingHot_windows.bat instead."""
    location = os.environ.get("MAYA_LOCATION") or os.path.dirname(os.path.dirname(sys.executable))
    name = "mayapy.exe" if os.name == "nt" else "mayapy"
    return os.path.normpath(os.path.join(location, "bin", name))


def _powershell(script):
    """Run a PowerShell script; its output, or None if it failed."""
    import subprocess
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                               "-Command", script], capture_output=True, text=True,
                              timeout=60, creationflags=_NO_WINDOW, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def _windows_shortcut(name, target, arguments, folder, icon, description):
    """A <name>.lnk on the desktop (wherever Windows keeps it, OneDrive
    included). Paths go in as environment variables, so no quoting.
    Returns its path, or None."""
    env = {"PH_TARGET": target, "PH_ARGS": arguments, "PH_DIR": folder,
           "PH_ICON": icon, "PH_DESC": description, "PH_NAME": name + ".lnk"}
    os.environ.update(env)
    try:
        return _powershell(
            "$l = Join-Path ([Environment]::GetFolderPath('Desktop')) $env:PH_NAME; "
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($l); "
            "$s.TargetPath = $env:PH_TARGET; $s.Arguments = $env:PH_ARGS; "
            "$s.WorkingDirectory = $env:PH_DIR; $s.IconLocation = $env:PH_ICON + ',0'; "
            "$s.WindowStyle = 7; $s.Description = $env:PH_DESC; $s.Save(); $l") or None
    finally:
        for key in env:
            os.environ.pop(key, None)


def _mac_app(name, command, icon_png):
    """~/Desktop/<name>.app running command, with icon_png as its icon.
    Returns its path."""
    import subprocess
    import tempfile
    app = os.path.join(os.path.expanduser("~"), "Desktop", name + ".app")
    if os.path.isdir(app):
        shutil.rmtree(app)
    os.makedirs(os.path.join(app, "Contents", "MacOS"))
    os.makedirs(os.path.join(app, "Contents", "Resources"))
    exe = os.path.join(app, "Contents", "MacOS", name)
    with open(exe, "w") as f:
        f.write("#!/bin/bash\nexec %s\n" % command)
    os.chmod(exe, 0o755)
    with open(os.path.join(app, "Contents", "Info.plist"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict>\n'
                "<key>CFBundleName</key><string>%s</string>\n"
                "<key>CFBundleIdentifier</key><string>au.edu.rmit.%s</string>\n"
                "<key>CFBundleExecutable</key><string>%s</string>\n"
                "<key>CFBundleIconFile</key><string>%s</string>\n"
                "<key>CFBundlePackageType</key><string>APPL</string>\n</dict></plist>\n"
                % (name, name, name, name))
    iconset = os.path.join(tempfile.mkdtemp(), name + ".iconset")
    os.makedirs(iconset)
    try:
        for size in (16, 32, 128, 256):
            for scale in (1, 2):
                if size * scale <= 256:
                    suffix = "@2x" if scale == 2 else ""
                    subprocess.run(["sips", "-z", str(size * scale), str(size * scale), icon_png,
                                    "--out", os.path.join(iconset, "icon_%dx%d%s.png"
                                                          % (size, size, suffix))],
                                   capture_output=True, check=True)
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o",
                        os.path.join(app, "Contents", "Resources", name + ".icns")],
                       capture_output=True, check=True)
    except (OSError, subprocess.SubprocessError):
        pass                                # no icon: the app still opens
    return app


def _install_pipinghot(files):
    """Copy pipingHot to Documents\\maya\\pipingHot (replacing the last copy)
    and put its icon on the desktop. Returns (folder, desktop icon or
    None)."""
    dest = _pipinghot_dir()
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    for src, rel in files:
        dst = os.path.join(dest, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    app = os.path.join(dest, "desktop_app.py")
    if os.name == "nt":
        link = _windows_shortcut(_PIPINGHOT, _mayapy(), '"%s"' % app, dest,
                                 os.path.join(dest, "icons", "pipingHot.ico"),
                                 "pipingHot: the pipe's staff desktop tool")
    elif sys.platform == "darwin":
        link = _mac_app(_PIPINGHOT, '"%s" "%s"' % (_mayapy(), app),
                        os.path.join(dest, "icons", "pipingHot.png"))
    else:
        link = None
    return dest, link


_SCOUT = "Scout"


def _ico_from_png(png, ico):
    """Wrap a PNG in a one-image .ico (Windows reads PNG entries since
    Vista), so a desktop shortcut can show a shelf icon. Returns ico."""
    import struct
    with open(png, "rb") as f:
        data = f.read()
    width, height = struct.unpack(">II", data[16:24])          # the PNG's IHDR
    entry = struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, 32, len(data), 6 + 16)
    with open(ico, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, 1) + entry + data)
    return ico


def _scout_shortcut():
    """A Scout icon on the desktop (user, 2026-12-10): Scout's window
    without opening Maya first, run on this Maya's Python from the installed
    scout_ui.py, as the mpLighting shelf button does. Its icon is RMIT Blue
    with a red fleur-de-lis (iconScoutDesktop.png, user 2026-12-10); the
    shelf button keeps iconScout.png. Returns (manifest lines, a line for
    the summary)."""
    app = os.path.normpath(os.path.join(_scripts_dir(), "scout_ui.py"))
    png = os.path.normpath(os.path.join(_icons_dir(), "iconScoutDesktop.png"))
    if not os.path.isfile(png):
        png = os.path.normpath(os.path.join(_icons_dir(), "iconScout.png"))
    if not os.path.isfile(app):
        return [], "no desktop icon (scout_ui.py wasn't installed)"
    manifest, link = [], None
    try:
        if os.name == "nt":
            ico = _ico_from_png(png, png[:-4] + ".ico")
            manifest.append("file:%s" % ico.replace("\\", "/"))
            link = _windows_shortcut(_SCOUT, _mayapy(), '"%s"' % app, os.path.dirname(app), ico,
                                     "Scout: every render in a project, outside Maya")
        elif sys.platform == "darwin":
            link = _mac_app(_SCOUT, '"%s" "%s"' % (_mayapy(), app), png)
    except OSError as e:
        return manifest, "couldn't be made: %s" % e
    if link:
        manifest.append("link:%s" % link.replace("\\", "/"))
    return manifest, "desktop icon" if link else "no desktop icon"


def _gaffer_shortcut():
    """Remake the Gaffer launcher and its desktop icon when Gaffer is
    installed (gaffer/install.py, a separate 1.6 GB install). Returns a
    line for the summary."""
    try:
        import importlib
        import gafferSend
        importlib.reload(gafferSend)
        gaffer, arnold = gafferSend.settings()
        if not gaffer:
            return "not installed (drag gaffer/install.py in for it)"
        gafferSend.write_launcher(gaffer, arnold)
        return "Gaffer" if gafferSend.make_shortcut(gaffer) else "couldn't be made"
    except Exception as e:
        return "couldn't be made: %s" % e


def install_desktop(desktop_files):
    """The desktop part of the install, on its own: pipingHot, Scout and
    Gaffer. Run after the scripts and icons are copied (Scout's icon runs
    the installed scout_ui.py). Returns (manifest lines, summary lines)."""
    folder, link = _install_pipinghot(desktop_files)
    manifest = ["dir:%s" % folder.replace("\\", "/")]
    if link:
        manifest.append("link:%s" % link.replace("\\", "/"))
    scout_manifest, scout_note = _scout_shortcut()
    manifest += scout_manifest
    summary = ["  pipingHot: %s -> %s" % ("desktop icon" if link else "no desktop icon", folder),
               "  Scout:     %s" % scout_note,
               "  Gaffer:    desktop icon %s" % _gaffer_shortcut()]
    return manifest, summary


def _install(root):
    script_files, icons_dirs, shelf_configs, version, desktop_files = _sources(root)
    scripts = _copy_files(script_files, _scripts_dir())
    icons = []
    for icons_dir in icons_dirs:
        icons += _copy_all(icons_dir, _icons_dir(), ".png")
    shelves = [_build_shelf(config) for config in shelf_configs]
    _reload_pipe(shelf_configs)
    _order_shelves()
    shelf = ", ".join("%s (%d buttons)" % s for s in shelves)
    buttons = sum(n for _, n in shelves)
    usersetup, scratch_var = _patch_usersetup()
    desktop_manifest, desktop_summary = install_desktop(desktop_files)

    with open(os.path.join(_prefs_dir(), _MANIFEST_NAME), "w", encoding="utf-8") as f:
        for name, _ in shelves:
            f.write("shelf:%s\n" % name)
        f.write("usersetup:%s\n" % usersetup)
        for path in scripts + icons:
            f.write("file:%s\n" % path)
        for line in desktop_manifest:
            f.write(line + "\n")

    cloud_note = _cloud_setup(root)
    warnings = _check_dependencies()
    summary = (
        "mpPipe installed%s\n\n"
        "  Scripts: %d -> %s\n"
        "  Icons:   %d -> %s\n"
        "  Shelves: %s, %d buttons in all\n"
        "  Startup: userSetup.py sets PIPE_SCRATCH (now: %s)\n"
        "%s\n"
        % (" (build %s)" % version if version else "", len(scripts), _scripts_dir(),
           len(icons), _icons_dir(), shelf, buttons,
           scratch_var or "set when you open a scene", "\n".join(desktop_summary)))
    if cloud_note:
        summary += "\n" + cloud_note + "\n"
    if warnings:
        summary += "\nCheck before publishing:\n" + "\n".join("  - " + w for w in warnings) + "\n"
    summary += ("\nFirst run: set the H drive and Scratch drive in the tool.\n"
                "To uninstall, drag uninstall.py onto the viewport.")
    print(summary)
    cmds.confirmDialog(title=_TITLE, message=summary, button=["OK"])


def _reload_pipe(shelf_configs):
    """Reload the pipe modules this Maya already has, all of them and in the
    mpPipe shelf's order (its RELOAD_ORDER), as its buttons do. Reloading
    only publishTool_api (as this did until 2026-12-11) left Build holding
    the old PublishError, so its "except" missed the new one: "scoutrig_usd
    Anim Cache: Not inside a scenes folder" for every USD cache."""
    import importlib
    order = ()
    for config in shelf_configs:
        ns = {}
        try:
            with open(config, encoding="utf-8") as f:
                exec(f.read(), ns)
        except Exception:       # noqa: BLE001
            continue
        order = order or tuple(ns.get("RELOAD_ORDER") or ())
    for name in order:
        if name in sys.modules:
            try:
                importlib.reload(sys.modules[name])
            except Exception as e:      # noqa: BLE001 (restarting Maya fixes it too)
                print("mpPipe: couldn't reload %s (restart Maya): %s" % (name, e))


def _cloud_setup(root):
    """The Google Drive H build (build_zip --cloud, 2026-12-03): put the
    Google sign-in file in Maya's prefs, and ask whether H is the Google
    Drive (the "Where is your H?" question). Returns a line for the
    summary, or None for an ordinary build."""
    client = os.path.join(root, "gdrive_client_secret.json")
    link_file = os.path.join(root, "cloud_h.txt")
    if not os.path.isfile(client):
        return None
    shutil.copy2(client, os.path.join(_prefs_dir(), "gdrive_client_secret.json"))
    if not os.path.isfile(link_file):
        return "Google Drive sign-in file installed."
    with open(link_file, encoding="utf-8") as f:
        link = f.read().strip()
    import publishTool_api as pub      # the new one: _reload_pipe ran first
    current = pub.get_root(pub.H_DRIVE)
    if pub.hfs.is_cloud(current) and pub.hfs.normal_root(link) == current:
        return "H: Google Drive (already set)."
    answer = cmds.confirmDialog(
        title=_TITLE, message="Where is your H?\n\nThis build is for testing the pipe with H "
        "on Google Drive.\n\nNow: %s" % (current or "not set"),
        button=["Google Drive", "Keep it"], defaultButton="Google Drive",
        cancelButton="Keep it", dismissString="Keep it")
    if answer != "Google Drive":
        return "H kept: %s (paste the Google Drive link in Build or Publish to switch)." % (
            current or "not set")
    pub.set_root(pub.H_DRIVE, link)
    return ("H: Google Drive. The first time Build or Publish reaches it, a browser opens:\n"
            "sign in with the Google account the H folder is shared with, and Allow.")


def onMayaDroppedPythonFile(_obj):
    """Called by Maya when this file is dragged onto the viewport."""
    root = os.path.dirname(os.path.abspath(__file__))
    try:
        _install(root)
    except Exception as e:
        import traceback
        print("mpPipe install FAILED:\n\n%s\n\n%s" % (e, traceback.format_exc()))
        cmds.confirmDialog(title=_TITLE + " — Error",
                           message="Install failed! See Script Editor for details.\n\n%s" % e,
                           button=["OK"])
    finally:
        # Maya imports a dropped file as a module named after it ("install")
        # and reuses an already-loaded module of that name, so a later drop
        # of another install.py this session would run this one instead.
        sys.modules.pop(__name__, None)
