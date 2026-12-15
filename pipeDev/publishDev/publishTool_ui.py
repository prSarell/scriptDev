"""
Publish Tool — UI
Same layout as the Build tool: the picker row (pipePicker: Film, Asset or Shot,
Department, Type or Sequence, Asset or Shot) adds to a
list with +, and one Publish click publishes every ticked row (spec §3i).
Each row is one publish: its own asset, department and objects (empty =
whole scene).

Needs shotgridConnect (ships with shotSub) for the ShotGrid step.

Dev launch (Script Editor, Python tab):

    import sys, importlib
    for p in (r"C:\\Users\\scout\\Documents\\maya\\scriptDev\\shelfDev\\mpAnim\\tools",
              r"C:\\Users\\scout\\Documents\\maya\\scriptDev\\pipeDev\\publishDev"):
        if p not in sys.path: sys.path.insert(0, p)
    import publishTool_api, publishTool_camera, pipePicker, publishTool_ui
    for m in (publishTool_api, publishTool_camera, pipePicker, publishTool_ui): importlib.reload(m)
    publishTool_ui.show()
"""

import sys
import os
import re
import subprocess

import maya.cmds as cmds
from maya import OpenMayaUI as omui
from PySide6 import QtWidgets, QtCore, QtGui
import shiboken6

_DIR = os.path.dirname(__file__)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

import publishTool_api as api
import publishTool_camera as cam
import publishTool_anim as anim
import publishTool_env as env
import publishTool_lighting as lighting
import publishTool_handoff as handoff
import publishTool_outputs as outputs
import pipeStudioLibrary as slib
import pipePicker as picker


# Departments that publish from an asset scene. Environment isn't one (user,
# 2026-10-30: not a department): an environment asset with an
# environment_SET publishes as its Modeling, from its own scene or from a
# shot's layout scene (Modeling, then the environment asset).
LIVE_DEPARTMENTS = ("model", "rig", "creature", "lookDev")
# What a shot scene can publish: its camera (spec §3i "Cameras") and its
# animation (spec §4 "Shot (animation) publish v0").
SHOT_DEPARTMENTS = [(cam.CAM_LABEL, cam.CAM_CODE), (anim.ANIM_LABEL, anim.ANIM_CODE)]
DEPT_LABELS = dict((c, l) for l, c in api.DEPARTMENTS + SHOT_DEPARTMENTS)
DEPT_LABELS[env.ENV_CODE] = env.ENV_LABEL       # an environment row is Modeling
# Shot departments: they publish a shot (Layout, Animation; FX and Lighting
# later), which sets the approval needed and where things go.
SHOT_PUBLISH = dict((code, live) for _, code, live in anim.PUBLISH_FOR)
# The picker's Department dropdown: the pipe's department list, exactly,
# whatever Asset or Shot says (LOCKED, user 2026-10-30, api.DEPARTMENTS).
# Lighting publishes the shot's lights and render settings (2026-12-09):
# anyone can, with Department set to Lighting.
PICKER_DEPARTMENTS = [(label, code, picker.ANY, SHOT_PUBLISH.get(code, True))
                      for label, code in api.DEPARTMENTS]
# ShotSub frames for an environment published from a shot scene.
ENV_SHOT_FRAMES = 2


def _maya_main_window():
    """Maya's main window, or None without one (mayapy, the tests)."""
    ptr = omui.MQtUtil.mainWindow()
    return shiboken6.wrapInstance(int(ptr), QtWidgets.QWidget) if ptr else None


class StatusLabel(QtWidgets.QLabel):
    """Selectable message line, with right-click Copy; also prints to the
    Script Editor so messages can always be copied."""

    def __init__(self, parent=None):
        super(StatusLabel, self).__init__(parent)
        self.setWordWrap(True)
        self.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse | QtCore.Qt.TextSelectableByKeyboard)
        self.setContextMenuPolicy(QtCore.Qt.ActionsContextMenu)
        action = QtGui.QAction("Copy message", self)
        action.triggered.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(self._text))
        self.addAction(action)
        self._text = ""

    def show_message(self, text, ok=True):
        self._text = text
        colour = "#7fbf7f" if ok else "#e0a060"
        self.setText('<span style="color:%s">%s</span>' % (colour, text.replace("\n", "<br>")))
        if text:
            print("Publish Tool: %s" % text)


class ReviewDialog(QtWidgets.QDialog):
    """Plays a publish's movie in RV as a reminder to watch it, and asks
    Publish or Cancel. Nothing waits on RV (user, 2026-10-22): both
    buttons work straight away, and closing RV brings this window back to
    the front. Modal, so the scene can't change in the meantime."""

    def __init__(self, movie, title, no_movie_reason="", parent=None):
        super(ReviewDialog, self).__init__(parent)
        self.setWindowTitle("Watch before publishing")
        self._title = title
        self._proc = None
        self.label = QtWidgets.QLabel()
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(360)
        self.publish_btn = QtWidgets.QPushButton("Publish")
        self.publish_btn.setDefault(True)
        self.publish_btn.clicked.connect(self.accept)
        cancel_btn = QtWidgets.QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.publish_btn)
        buttons.addWidget(cancel_btn)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addLayout(buttons)

        rv = api.find_rv()
        if movie and rv:
            try:
                self._proc = subprocess.Popen([rv, movie])
            except OSError as e:
                no_movie_reason = "RV wouldn't open: %s" % e
        if self._proc:
            self.label.setText("Playing %s in RV.\nPublish or cancel whenever you're ready."
                               % title)
            self._timer = QtCore.QTimer(self)
            self._timer.timeout.connect(self._poll)
            self._timer.start(300)
        else:
            if not movie:
                no_movie_reason = no_movie_reason or "No movie was made."
            elif not rv:
                no_movie_reason = "RV wasn't found on this machine."
            self.label.setText("Can't show the movie for %s: %s\nPublish anyway?"
                               % (title, no_movie_reason))
        self.publish_btn.setFocus()

    def _poll(self):
        """RV closed: bring the Publish / Cancel question to the front."""
        if self._proc.poll() is None:
            return
        self._timer.stop()
        self.label.setText("Publish %s?" % self._title)
        self.raise_()
        self.activateWindow()


# Under a failure that isn't one of the pipe's own checks (a Maya or Python
# error), which students can't act on (user, 2026-10-30).
UNEXPECTED_ERROR_HINT = ("This isn't a problem the pipe knows about. Copy this message "
                         "(you can select the text) and send it to your teacher.")


class FailedDialog(QtWidgets.QDialog):
    """Big red popup when a publish fails, so it can't be missed in the
    status line (user, 2026-10-28). Styled after multiTool's Learn Me
    Something tip: bold centred heading, one button. The details are
    selectable so they can be copied into a support message.

    warnings: publishes that worked but need a look (no movie on ShotGrid,
    user 2026-10-30). Only warnings = an amber "published, but" popup."""

    def __init__(self, failures, parent=None, warnings=()):
        super(FailedDialog, self).__init__(parent)
        failed = bool(failures)
        heading_text, colour, details_colour = (
            ("PUBLISH FAILED", "#e05050", "#ff8a80") if failed else
            ("PUBLISHED, BUT CHECK THIS", "#e0a030", "#ffd180"))
        self.setWindowTitle("Publish failed" if failed else "Published, with a problem")
        self.setWindowFlags(QtCore.Qt.Dialog | QtCore.Qt.WindowStaysOnTopHint)
        self.setMinimumWidth(420)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(14)

        heading = QtWidgets.QLabel(heading_text)
        font = QtGui.QFont()
        font.setPointSize(18)
        font.setBold(True)
        heading.setFont(font)
        heading.setAlignment(QtCore.Qt.AlignCenter)
        heading.setStyleSheet("color: %s;" % colour)
        layout.addWidget(heading)

        details = QtWidgets.QLabel("\n\n".join(list(failures) + list(warnings)))
        details.setWordWrap(True)
        details.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse | QtCore.Qt.TextSelectableByKeyboard)
        font = QtGui.QFont()
        font.setPointSize(11)
        font.setBold(True)
        details.setFont(font)
        details.setStyleSheet("color: %s;" % details_colour)
        layout.addWidget(details)

        btn = QtWidgets.QPushButton("Got it!")
        btn.setMinimumHeight(28)
        btn.clicked.connect(self.accept)
        layout.addWidget(btn)


class NamespaceFixDialog(FailedDialog):
    """The red popup for a namespace clash, plus what the Fix button would
    do to the working scene, so the student says yes knowing (user,
    2026-11-12). self.fixed: True once fixed."""

    def __init__(self, failure, fix, parent=None):
        super(NamespaceFixDialog, self).__init__([failure], parent)
        self.fix, self.fixed = fix, False
        layout = self.layout()
        got_it = layout.itemAt(layout.count() - 1).widget()

        def listing(title, names):
            names = [n.split("|")[-1] for n in names]
            more = "\n  ... and %d more" % (len(names) - 8) if len(names) > 8 else ""
            return "%s\n  %s%s" % (title, "\n  ".join(names[:8]), more) if names else ""

        parts = [listing("Delete (animation curves driving nothing):", fix["delete"]),
                 listing("Rename (in use, so they're published):",
                         ["%s -> %s" % (n.split("|")[-1], new) for n, new in fix["rename"]]),
                 listing("Left for you (MetaHuman DNA is linked by name):", fix["manual"])]
        plan = QtWidgets.QLabel("Fix Namespace Clashes will change your scene (Ctrl+Z undoes "
                                "it):\n\n" + "\n\n".join(p for p in parts if p))
        plan.setWordWrap(True)
        plan.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.insertWidget(layout.count() - 1, plan)
        if fix["delete"] or fix["rename"]:
            btn = QtWidgets.QPushButton("Fix Namespace Clashes")
            btn.setMinimumHeight(28)
            btn.clicked.connect(self._fix)
            layout.insertWidget(layout.count() - 1, btn)
            got_it.setText("Not Now")

    def _fix(self):
        self.removed = api.fix_namespace_clashes(self.fix)
        self.fixed = True
        self.accept()


def _cell(text, colour=None):
    item = QtWidgets.QTableWidgetItem(text)
    if colour:
        item.setForeground(QtGui.QColor(colour))
    return item


# The publish list's columns: ..., Publishes as, then a tick per format for
# other software (user, 2026-10-30): Modeling rows, and an Animation row's
# caches (ABC, USD; user, 2026-11-24; FBX 2026-11-25), and a Camera row's
# camera for other software (ABC, USD, FBX; user, 2026-11-26).
OUTPUT_COLUMN = 5


def _is_anim_cache_row(row):
    return row["code"] == anim.ANIM_CODE and row.get("publish_for") in anim.CACHE_DEPARTMENTS


def _output_cell(row, key):
    """A format's tick for a Modeling row (environments included), an
    Animation row's cache formats or a Camera row's formats, else -."""
    cache_row = _is_anim_cache_row(row)
    camera_row = row["code"] == cam.CAM_CODE
    if not (row["code"] in (api.MODEL_CODE, env.ENV_CODE)
            or (cache_row and key in anim.CACHE_FORMATS)
            or (camera_row and key in cam.EXPORT_FORMATS)):
        item = _cell("-", "#666666")
        item.setFlags(QtCore.Qt.ItemIsEnabled)      # nothing to tick
        return item
    item = QtWidgets.QTableWidgetItem("")
    item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
    item.setCheckState(QtCore.Qt.Checked if key in row.get("outputs", [])
                       else QtCore.Qt.Unchecked)
    item.setToolTip(
        "Also publish the camera as %s, baked every frame, for other software\n"
        "(Unreal, Houdini, Blender, Gaffer...), in the shot's cache folder."
        % outputs.LABELS[key] if camera_row else
        "Also publish a %s cache of it (for lighting, FX, other software).\n"
        "Any cache makes this a Final publish." % outputs.LABELS[key] if cache_row else
        "Also publish %s, for other software. This asset remembers it." % outputs.LABELS[key])
    return item


def _check_cell(text, checked):
    """A row's first cell: its name with the tick that says it's published."""
    item = _cell(text)
    item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
                  | QtCore.Qt.ItemIsUserCheckable)
    item.setCheckState(QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked)
    return item


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class PublishToolUI(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super(PublishToolUI, self).__init__(parent or _maya_main_window())
        self.setWindowTitle("Publish Tool")
        self.setObjectName("publishToolUI")
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.Window)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.resize(780, 520)
        self._rows = []     # [{asset_type, asset, code, objects, uuids}]
        self._picker_key = None

        # Drive locations: settings, so the tool works on any drive setup
        # (home test rig, RMIT). Either the drive or its film folder is fine.
        roots = QtWidgets.QFormLayout()
        self.root_edits = {}
        for key, label, hint in (
                (api.H_DRIVE, "H drive:", "where publishes go, e.g. H:\\  or  F:\\"),
                (api.SCRATCH, "Scratch drive:", "where you work, e.g. D:\\")):
            edit = QtWidgets.QLineEdit(api.get_root(key))
            edit.setPlaceholderText(hint)
            edit.editingFinished.connect(lambda k=key: self._on_root_edited(k))
            browse_btn = QtWidgets.QPushButton("Browse...")
            browse_btn.clicked.connect(lambda checked=False, k=key: self._browse_root(k))
            row = QtWidgets.QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(browse_btn)
            roots.addRow(label, row)
            self.root_edits[key] = edit

        # The scene being published from.
        self.scene_lbl = QtWidgets.QLabel()
        self.scene_lbl.setWordWrap(True)
        self.scene_lbl.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        scene_row = QtWidgets.QHBoxLayout()
        scene_row.addWidget(QtWidgets.QLabel("Scene:"))
        scene_row.addWidget(self.scene_lbl, 1)
        # Re-reads the H drive. Bringing the window forward only does that
        # for a new scene (user 2026-12-08: "moving the publish tool is
        # freezing the whole machine": each activation re-read H, ~6 s on
        # Google Drive, on Maya's thread).
        refresh_btn = QtWidgets.QPushButton("Refresh")
        refresh_btn.setToolTip("Re-read the H drive: assets and shots made since the "
                               "window opened, and each row's next version.")
        refresh_btn.clicked.connect(lambda: self.refresh())
        scene_row.addWidget(refresh_btn)
        # Scene and Maya project in different shots/assets (2026-10-28).
        self.project_banner = picker.ProjectBanner(self._match_project)

        # What to add to the list (user, 2026-10-22): Film | Asset or Shot |
        # Department | Type or Sequence | Asset or Shot, then - and +.
        self.picker = picker.TargetPicker(PICKER_DEPARTMENTS, self._items_for)
        self.picker.dept_combo.setToolTip(
            "Layout: publishes the camera and what's selected; never caches.\n"
            "Animation: the same; tick ABC and/or USD on its row for caches (a Final publish).\n"
            "Ask for approval in the notes (e.g. \"please approve for lighting\").\n"
            "Environment: this scene's environment_SET (landscape, buildings, sky).")
        self.picker.add_clicked.connect(self._add_row)
        self.picker.remove_clicked.connect(self._remove_rows)

        # The publish list. Only ticked rows are published.
        self.table = QtWidgets.QTableWidget(0, OUTPUT_COLUMN + len(outputs.FORMATS))
        self.table.setHorizontalHeaderLabels(
            ["Asset / Shot", "Type", "Department", "Objects", "Publishes as"]
            + [label for label, _ in outputs.FORMATS])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._on_item_changed)
        # A click anywhere in a format's cell ticks it, not just on its small
        # box at the cell's left edge (user 2026-12-08: the Camera row's USD
        # "is just not displaying"; clicks in the middle did nothing).
        self.table.itemClicked.connect(self._tick_on_click)
        self.objects_btn = QtWidgets.QPushButton("Set Objects from Selection")
        self.objects_btn.setToolTip("Publish only the objects selected in Maya (and "
                                    "their children) for the selected row(s).")
        self.objects_btn.clicked.connect(self._set_objects)
        self.whole_btn = QtWidgets.QPushButton("Whole Scene")
        self.whole_btn.setToolTip("Publish the whole scene file for the selected row(s).")
        self.whole_btn.clicked.connect(self._clear_objects)
        list_btns = QtWidgets.QHBoxLayout()
        list_btns.addWidget(self.objects_btn)
        list_btns.addWidget(self.whole_btn)
        list_btns.addStretch(1)
        # One tick for a format on every Animation row (user, 2026-12-01: "a
        # check box option for all of one type so it's not so much of a
        # fiddle to select all USD"). Partly ticked = some rows have it.
        list_btns.addWidget(QtWidgets.QLabel("Cache all as:"))
        self.cache_all = {}
        for key in anim.CACHE_FORMATS:
            box = QtWidgets.QCheckBox(outputs.LABELS[key])
            box.setToolTip("Tick %s on every Animation row (or untick it on all)."
                           % outputs.LABELS[key])
            box.clicked.connect(lambda on, key=key: self._cache_all_as(key, on))
            list_btns.addWidget(box)
            self.cache_all[key] = box
        # Preroll / post-roll for the caches (user, 2026-12-01: "a check box
        # on the publish tool for pre and post roll with definable number of
        # frames - the artist needs the freedom to use from 1001 to 1").
        self.roll_row = QtWidgets.QHBoxLayout()
        self.roll_chk, self.roll_spin = {}, {}
        for key, label, default, tip in (
                ("pre", "Preroll", 30, "Frames the caches start before the shot (the "
                                       "timeline), e.g. for cloth and hair to settle. "
                                       "Back to frame 1 at most."),
                ("post", "Post-roll", 10, "Frames the caches carry on after the shot.")):
            chk = QtWidgets.QCheckBox(label)
            chk.setToolTip(tip + "\nOnly the caches: the shot file, keys and movie stay "
                                 "on the timeline.")
            spin = QtWidgets.QSpinBox()
            spin.setRange(1, 100000)
            spin.setValue(default)
            spin.setSuffix(" frames")
            spin.setEnabled(False)
            chk.toggled.connect(spin.setEnabled)
            self.roll_row.addWidget(chk)
            self.roll_row.addWidget(spin)
            self.roll_chk[key], self.roll_spin[key] = chk, spin
        # Toggle the timeline between the shot and the shot + roll (user,
        # 2026-12-01). Publish always puts it back on the shot first.
        self.roll_view_btn = QtWidgets.QPushButton("Show Preroll Range")
        self.roll_view_btn.setCheckable(True)
        self.roll_view_btn.setToolTip(
            "Widen the timeline to the preroll and post-roll ticked, to check them; "
            "press again for the shot's range.\nPublish puts the timeline back on the "
            "shot's range first (the shot is what the timeline shows).")
        self.roll_view_btn.clicked.connect(self._toggle_roll_view)
        self.roll_row.addWidget(self.roll_view_btn)
        self.roll_row.addStretch(1)

        # shotSub of each publish: 2 frames by default, more if wanted.
        self.frames_spin = QtWidgets.QSpinBox()
        self.frames_spin.setRange(1, 10000)
        self.frames_spin.setValue(2)
        self.frames_spin.setToolTip("How many frames to playblast for ShotGrid, "
                                    "from the start of the playback range.\n"
                                    "Asset publishes only: shot publishes (e.g. "
                                    "Camera) always use the whole timeline.")
        self.timeline_chk = QtWidgets.QCheckBox("Timeline")
        self.timeline_chk.setToolTip("Playblast the whole playback range instead.")
        self.timeline_chk.toggled.connect(lambda on: self.frames_spin.setEnabled(not on))
        frames_row = QtWidgets.QHBoxLayout()
        frames_row.addWidget(QtWidgets.QLabel("ShotSub frames:"))
        frames_row.addWidget(self.frames_spin)
        frames_row.addWidget(self.timeline_chk)
        frames_row.addStretch(1)

        # Notes go to ShotGrid as a Note on the Version, like shotSub's.
        self.notes_edit = QtWidgets.QPlainTextEdit()
        self.notes_edit.setPlaceholderText(
            'e.g. "UVs done, ready for lookDev" -- posted to ShotGrid with '
            "every row in this publish.")
        self.notes_edit.setFixedHeight(60)

        self.publish_btn = QtWidgets.QPushButton("Publish")
        self.publish_btn.setMinimumHeight(36)
        self.publish_btn.setToolTip(
            "For every row: playblast for ShotGrid, save the publish to the H "
            "drive, and send the shotSub to ShotGrid.")
        self.publish_btn.clicked.connect(self._publish)

        self.status = StatusLabel()

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(roots)
        layout.addLayout(scene_row)
        layout.addWidget(self.project_banner)
        layout.addWidget(self.picker)
        layout.addWidget(self.table, 1)
        layout.addLayout(list_btns)
        layout.addLayout(self.roll_row)
        layout.addLayout(frames_row)
        layout.addWidget(QtWidgets.QLabel("Notes (sent to ShotGrid with this publish):"))
        layout.addWidget(self.notes_edit)
        layout.addWidget(self.publish_btn)
        layout.addWidget(self.status)

        self.refresh()

    # -- settings ---------------------------------------------------------

    def _root(self, key):
        return api.resolve_root(self.root_edits[key].text().strip())

    def _roots(self):
        return self._root(api.H_DRIVE), self._root(api.SCRATCH)

    def _on_root_edited(self, key):
        if self._root(key):
            api.set_root(key, self._root(key))
            # Show what's kept (a pasted Drive link shows as gdrive:<id>).
            kept = api.get_root(key)
            if kept and kept != self.root_edits[key].text().strip():
                self.root_edits[key].setText(kept)
        self.refresh()

    def _browse_root(self, key):
        name = "H drive" if key == api.H_DRIVE else "scratch drive"
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Choose the %s (the drive, or its film folder)" % name, self._root(key))
        if path:
            self.root_edits[key].setText(os.path.normpath(path))
            self._on_root_edited(key)

    # -- filling ----------------------------------------------------------

    def _scene_context(self):
        """The open scene and what it is: an asset scene or a shot scene."""
        scene = cmds.file(query=True, sceneName=True) or ""
        if not scene:
            return scene, None
        for context in (api.asset_context, cam.shot_context):
            try:
                ctx = context(scene)
            except api.PublishError:
                continue
            ctx.setdefault("kind", "asset")
            return scene, ctx
        return scene, None

    def _scene_key(self):
        """What decides the picker's start: the open scene, the H drive, and
        for an unsaved scene the Maya project's shot or asset."""
        scene = cmds.file(query=True, sceneName=True)
        place = None if scene else api.pipe_place(cmds.workspace(query=True, rootDirectory=True))
        return (scene, self._roots()[0], place and place["folder"])

    def _on_activated(self):
        """The window brought forward: a full refresh only when another scene
        (or project) is open; otherwise just what's read from Maya, not H."""
        if self._scene_key() != self._picker_key:
            return self.refresh()
        scene, _ = self._scene_context()
        try:
            login = api.who()
        except api.PublishError:
            login = "nobody: sign in to ShotGrid in pipingHot"
        self.scene_lbl.setText("%s\nPublishing as: %s" % (scene or "(unsaved scene)", login))
        mismatch = api.project_mismatch()
        self.project_banner.show_mismatch(api.mismatch_text(mismatch, "Publish") if mismatch
                                          else None)

    def refresh(self):
        # The scratch drive follows the open scene (spec "Scratch drive
        # follows the work"); the saved setting is only the fallback.
        moved = api.follow_open_scene(*self._roots())
        if moved:
            self.root_edits[api.SCRATCH].setText(moved)
            self.status.show_message("Scratch drive set to %s, where the open scene is." % moved)
        scene, ctx = self._scene_context()
        try:
            login = api.who()
        except api.PublishError:
            login = "nobody: sign in to ShotGrid in pipingHot"
        # Publishes are personal: say whose folder and name they'll go under.
        self.scene_lbl.setText("%s\nPublishing as: %s" % (scene or "(unsaved scene)", login))
        mismatch = api.project_mismatch()
        self.project_banner.show_mismatch(api.mismatch_text(mismatch, "Publish") if mismatch
                                          else None)
        h_root = self._roots()[0]
        # An unsaved scene starts the picker on the Maya project's shot or
        # asset (as Build does, 2026-10-28), e.g. just after Set Project.
        place = None if scene else api.pipe_place(cmds.workspace(query=True, rootDirectory=True))
        key = self._scene_key()
        if key != self._picker_key:
            # New scene or H drive: refill the picker, starting on what the
            # open scene is. The student can still pick anything.
            self._picker_key = key
            # A scene outside the pipe has no asset of its own to start on:
            # nothing is picked until the student picks it.
            self.picker.pick_first = bool(ctx or place)
            films = api.list_films(h_root) if h_root else []
            film = ctx["film"] if ctx else place["film"] if place else None
            if film and film not in films:
                films.append(film)
            self.picker.set_films(films, film)
            if ctx and ctx["kind"] == "shot":
                self.picker.set_current(code=anim.ANIM_CODE, group=ctx["seq"],
                                        name=ctx["shot"], kind=picker.SHOT)
            elif place:
                self.picker.set_current(
                    code=anim.ANIM_CODE if place["kind"] == "shot" else LIVE_DEPARTMENTS[0],
                    group=place["group"], name=place["name"], kind=place["kind"])
            elif ctx:
                # Start on the department the file name says (scout_rig_v002
                # -> Rigging), so a rig isn't published as a model by default.
                words = re.split(r"[_.]", os.path.basename(scene).lower())
                code = next((c for c in LIVE_DEPARTMENTS if c.lower() in words),
                            LIVE_DEPARTMENTS[0])
                self.picker.set_current(code=code, group=ctx["asset_type"], name=ctx["asset"],
                                        kind=picker.ASSET)
            self._set_frame_defaults(ctx)
            self._set_shot_mode(bool(ctx) and ctx["kind"] == "shot")
        else:
            # Same scene: re-read the H drive, keeping what's picked, so an
            # asset or shot made while the window was open shows up (user,
            # 2026-10-26: fieldA was made on H and couldn't be picked).
            self.picker.refill()
        self._render_table()

    def _items_for(self, film, code, kind):
        """The picker's last two dropdowns: the film's shots, or its assets
        (environment assets only, for Environment)."""
        h_root = self._roots()[0]
        if not (h_root and api.hfs.isdir(h_root)):
            return []
        if kind == picker.SHOT:
            shots = api.list_shots(h_root, film)
            _, ctx = self._scene_context()
            if (ctx and ctx["kind"] == "shot" and ctx["film"] == film
                    and (ctx["seq"], ctx["shot"]) not in shots):
                shots.append((ctx["seq"], ctx["shot"]))
            return shots
        assets = api.list_h_assets(h_root, film)
        return assets

    def _set_shot_mode(self, shot):
        """Set Objects / Whole Scene are for asset rows only."""
        for widget in (self.objects_btn, self.whole_btn):
            widget.setVisible(not shot)
        self.picker.add_btn.setToolTip(
            "Add what's selected in Maya (cameras, characters, props...): the tool works "
            "out what each one is. For the Environment, environment_SET decides what goes."
            if shot else
            "Add this asset with what's selected in Maya. With nothing selected, the "
            "whole scene is published. Rigging: select the rig's top group.")

    def _set_frame_defaults(self, ctx):
        """ShotSub frames for a newly opened scene: a shot scene uses the
        whole timeline (and always does, spec "Shot publishes"), an asset
        scene starts at 2 frames."""
        shot = bool(ctx) and ctx["kind"] == "shot"
        self.timeline_chk.setChecked(shot)
        self.timeline_chk.setEnabled(not shot)
        self.timeline_chk.setToolTip(
            "Shot publishes always playblast the whole timeline." if shot
            else "Playblast the whole playback range instead.")
        if not shot:
            self.frames_spin.setValue(2)

    def _plan(self, row):
        scene = cmds.file(query=True, sceneName=True)
        if row["code"] == cam.CAM_CODE:
            # In the stage's folder, as publish_camera does (the list showed
            # scenes\layout\ for an Animation camera; 2026-11-26).
            return cam.plan_camera(scene, *self._roots(), camera=row["objects"][0],
                                   department=row.get("publish_for"))
        if row["code"] == anim.ANIM_CODE:
            return anim.plan_anim(scene, *self._roots(), items=anim.classify(row["objects"]),
                                  publish_for=row["publish_for"])
        if row["code"] == lighting.LIGHT_CODE:
            return lighting.plan_lighting(scene, *self._roots())
        if row["code"] == env.ENV_CODE:
            env.check_environment()
            return env.plan_environment(scene, *self._roots(),
                                        target=(row["asset_type"], row["asset"]))
        return api.plan_publish(scene, *self._roots(), code=row["code"],
                                target=(row["asset_type"], row["asset"]))

    def _sync_objects(self):
        """Rows remember their objects by UUID, so renaming or reparenting
        one in Maya after adding it doesn't break the row: pick up the
        current names. An object that's been deleted keeps its old name,
        and Publish reports it as no longer in the scene."""
        for row in self._rows:
            uuids = row.get("uuids") or []
            if len(uuids) != len(row["objects"]):
                continue    # no UUIDs recorded: keep the names as they are
            row["objects"] = [(cmds.ls(uuid) or [old])[0]
                              for uuid, old in zip(uuids, row["objects"])]

    def _render_table(self):
        self._sync_objects()
        scene, ctx = self._scene_context()
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._rows))
        problems = []
        try:
            api.check_script_nodes()    # also checked again on Publish
        except api.PublishError as e:
            problems.append(str(e))
        for r, row in enumerate(self._rows):
            stage = row.get("publish_for")
            type_label = row.get("type_label", row["asset_type"])
            objects = ", ".join(row["objects"]) if row["objects"] else "(whole scene)"
            if row["code"] == env.ENV_CODE:
                objects = "(what's in %s)" % env.ENVIRONMENT_SET
            elif row["code"] == lighting.LIGHT_CODE:
                objects = "(every light, render settings and AOVs)"
            item = None
            if row["code"] == anim.ANIM_CODE:
                try:
                    item = anim.classify(row["objects"])[0]
                    type_label = ("made in the shot" if item["kind"] == "shot" else
                                  "USD stage, %s v%03d" % (item["stamp"].get("department", "?"),
                                                           item["stamp"].get("version") or 0)
                                  if item["kind"] == anim.STAGE_KIND else
                                  "%s v%03d" % (item["kind"], item["stamp"].get("version") or 0))
                    objects = "%s (%s)" % (objects, "keyed" if item["animated"] else
                                           "constrained" if item.get("driven") else "no keys")
                except api.PublishError:
                    pass        # shown as "can't publish" in the last column
            self.table.setItem(r, 0, _check_cell(row["asset"], row["checked"]))
            for i, key in enumerate(outputs.FORMAT_KEYS):
                self.table.setItem(r, OUTPUT_COLUMN + i, _output_cell(row, key))
            self.table.setItem(r, 1, _cell(type_label))
            dept = DEPT_LABELS[row["code"]]
            if row["code"] == anim.ANIM_CODE:
                dept = anim.PUBLISH_FOR_LABELS[stage]
            elif row["code"] == cam.CAM_CODE:
                dept = "%s (%s)" % (dept, anim.PUBLISH_FOR_LABELS[stage])
            self.table.setItem(r, 2, _cell(dept))
            self.table.setItem(r, 3, _cell(objects, None if row["objects"] else "#999999"))
            try:
                plan = self._plan(row)
                dest, text = plan["dest"], os.path.basename(plan["dest"])
                if row["code"] == cam.CAM_CODE:
                    text += "  + keys"
                    dest += "\n" + plan["keys_dest"]
                    formats = cam.export_formats(row.get("outputs"))
                    if formats:
                        text += "  + %s" % " + ".join(f.upper() for f in formats)
                        dest += "".join("\n" + plan["exports"][f][0] for f in formats)
                elif row["code"] == anim.ANIM_CODE:
                    files = plan["item_files"][item["name"]]
                    settings = anim.carries_settings(item)
                    caches = ([] if item["kind"] == anim.LIGHT_KIND else
                              anim.cache_formats(stage, row.get("outputs")))
                    text = (os.path.basename(files["keys"]) + "  + map" if item["animated"]
                            else os.path.basename(files["map"]) + "  (unkeyed settings)"
                            if settings else "in the full shot file only (no keys)")
                    dest = "\n".join(
                        ["Full shot file: " + plan["dest"]] +
                        ([files["keys"], files["map"]] if item["animated"] else
                         [files["map"]] if settings else []) +
                        [files["caches"][fmt][0] for fmt in caches])
                    if caches:
                        text += "  + %s cache" % " + ".join(f.upper() for f in caches)
                self.table.setItem(r, 4, _cell(text))
                self.table.item(r, 4).setToolTip(dest)
            except api.PublishError as e:
                self.table.setItem(r, 4, _cell("can't publish", "#e0a060"))
                if row["checked"]:      # an unticked row doesn't hold up the rest
                    problems.append(str(e))
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        cache_rows = [row for row in self._rows if _is_anim_cache_row(row)]
        self._roll_from_animation(ctx, cache_rows)
        # Preroll reaches back to frame 1 at most (from the shot's start,
        # also while the timeline shows the preroll range).
        shot = anim.saved_shot_range()
        first = shot[0] if shot else int(cmds.playbackOptions(query=True, minTime=True))
        self._sync_roll_view()
        self.roll_spin["pre"].setMaximum(max(first - 1, 1))
        for key in self.roll_chk:
            self.roll_chk[key].setEnabled(bool(cache_rows))
            self.roll_spin[key].setEnabled(bool(cache_rows) and self.roll_chk[key].isChecked())
        for key, box in self.cache_all.items():
            have = sum(key in (row.get("outputs") or ()) for row in cache_rows)
            box.setEnabled(bool(cache_rows))
            box.setTristate(False)
            box.setCheckState(QtCore.Qt.Checked if cache_rows and have == len(cache_rows)
                              else QtCore.Qt.PartiallyChecked if have
                              else QtCore.Qt.Unchecked)
        ticked = any(row["checked"] for row in self._rows)

        if not scene:
            self.status.show_message("Save your scene on the scratch drive first.", ok=False)
        elif not ctx:
            self.status.show_message(
                "This scene isn't in an asset's or a shot's scenes folder.\n"
                "Expected <film>\\maya\\assets\\<type>\\<asset>\\scenes\\ or "
                "<film>\\maya\\sequences\\<sequence>\\<shot>\\scenes\\", ok=False)
        elif problems:
            self.status.show_message(problems[0], ok=False)
        elif not self._rows:
            self.status.show_message("")
        self.publish_btn.setEnabled(ticked and not problems and bool(ctx))

    def _cache_all_as(self, key, on):
        """Cache all as: tick (or untick) a format on every Animation row."""
        for row in self._rows:
            if _is_anim_cache_row(row):
                wanted = set(row.get("outputs") or ())
                (wanted.add if on else wanted.discard)(key)
                row["outputs"] = [k for k in outputs.FORMAT_KEYS if k in wanted]
        self._render_table()

    def _toggle_roll_view(self, on):
        try:
            if on:
                # The shot from ShotGrid's edit, as the caches use it.
                _, ctx = self._scene_context()
                try:
                    shot = anim.shotgrid_shot_range(ctx["film"], ctx["shot"],
                                                    self._roots()[0]) if ctx else None
                except Exception:
                    shot = None
                first, last = anim.show_roll_range(*self._roll(), shot_range=shot)
                self.status.show_message(
                    "Timeline: %d-%d (shot %d-%d %s, plus preroll and post-roll)."
                    % ((first, last) + (shot or anim.saved_shot_range())
                       + ("from the ShotGrid edit" if shot else "from the timeline",)))
            else:
                shot = anim.show_shot_range()
                if shot:
                    self.status.show_message("Timeline: the shot, %d-%d." % shot)
        except api.PublishError as e:
            self.status.show_message(str(e), ok=False)
        self._sync_roll_view()

    def _sync_roll_view(self):
        """The button follows the scene (a reopened scene may still show the
        preroll range)."""
        showing = anim.saved_shot_range() is not None
        self.roll_view_btn.blockSignals(True)
        self.roll_view_btn.setChecked(showing)
        self.roll_view_btn.setText("Show Shot Range" if showing else "Show Preroll Range")
        self.roll_view_btn.blockSignals(False)

    _roll_shot = None       # the shot whose Animation roll was put in the boxes

    def _roll_from_animation(self, ctx, cache_rows):
        """FX (and Creature) rows start with Animation's preroll / post-roll
        from the ShotGrid Shot, once per shot, so nobody types them again
        (user, 2026-12-01). The artist can still change them."""
        if not (ctx and ctx.get("kind") == "shot"):
            return
        if not any(row.get("publish_for") in anim.ROLL_DEPARTMENTS for row in cache_rows):
            return
        key = (ctx["film"], ctx["shot"])
        if key == self._roll_shot:
            return
        self._roll_shot = key
        try:
            roll = anim.animation_roll(ctx["film"], ctx["shot"], self._roots()[0])
        except Exception:
            roll = None
        if not roll:
            return
        for name, frames in zip(("pre", "post"), roll):
            self.roll_chk[name].setChecked(bool(frames))
            if frames:
                self.roll_spin[name].setValue(frames)
        self.status.show_message("Preroll %d / post-roll %d: Animation's for %s (from "
                                 "ShotGrid)." % (roll + (ctx["shot"],)))

    def _roll(self):
        """(preroll, post-roll) frames ticked for the caches."""
        return tuple(self.roll_spin[k].value() if self.roll_chk[k].isChecked() else 0
                     for k in ("pre", "post"))

    def _missing_caches(self):
        """Ticked Animation rows with no cache format ticked on any of them
        (they'd publish without caches)."""
        rows = [row for row in self._rows if row["checked"] and _is_anim_cache_row(row)]
        if rows and not any(row.get("outputs") for row in rows):
            return rows
        return []

    def _ask_publish_without_caches(self):
        """True to go on. User, 2026-12-01: forgot to pick a cache type and
        got a publish without caches. Still allowed (iterative Animation
        publishes go out without caches), but asked."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("No cache format ticked")
        box.setText("No cache format (ABC, USD or FBX) is ticked on the Animation rows, so "
                    "this publish makes no caches for Lighting or FX.\n\n"
                    "Tick a format on the rows (or Cache all as), or publish without caches.")
        go = box.addButton("Publish Without Caches", QtWidgets.QMessageBox.AcceptRole)
        box.addButton(QtWidgets.QMessageBox.Cancel)
        box.setDefaultButton(QtWidgets.QMessageBox.Cancel)
        box.exec()
        return box.clickedButton() is go

    def _tick_on_click(self, item):
        """A click in a format cell away from its box: toggle it. A click on
        the box has toggled it already: Qt reports that change (_changed)
        just before the click, in the same mouse release."""
        changed, self._changed = getattr(self, "_changed", None), None
        if item.column() < OUTPUT_COLUMN or not item.flags() & QtCore.Qt.ItemIsUserCheckable:
            return
        if changed != (item.row(), item.column()):
            item.setCheckState(QtCore.Qt.Unchecked if item.checkState() == QtCore.Qt.Checked
                               else QtCore.Qt.Checked)

    def _on_item_changed(self, item):
        """A row's tick: only ticked rows are published. A format's tick:
        also publish that format."""
        if item.row() >= len(self._rows):
            return
        # For _tick_on_click; forgotten once this event is done, so a tick
        # set from code doesn't swallow the next click.
        self._changed = (item.row(), item.column())
        QtCore.QTimer.singleShot(0, lambda: setattr(self, "_changed", None))
        row = self._rows[item.row()]
        if item.column() >= OUTPUT_COLUMN:
            key = outputs.FORMAT_KEYS[item.column() - OUTPUT_COLUMN]
            wanted = set(row.get("outputs", []))
            (wanted.add if item.checkState() == QtCore.Qt.Checked else wanted.discard)(key)
            row["outputs"] = [k for k in outputs.FORMAT_KEYS if k in wanted]
            if _is_anim_cache_row(row) or row["code"] == cam.CAM_CODE:  # "Publishes as" names them
                QtCore.QTimer.singleShot(0, self._render_table)
            return
        if item.column() != 0:
            return
        row["checked"] = item.checkState() == QtCore.Qt.Checked
        # Re-render after this signal: the item can't be replaced inside it.
        QtCore.QTimer.singleShot(0, self._render_table)

    # -- list -------------------------------------------------------------

    def _selected_rows(self):
        return sorted(set(i.row() for i in self.table.selectedIndexes()))

    def _add_selected_in_shot(self, shot, publish_for):
        """Shot scene: every selected thing becomes a row, sorted by what it
        is. Cameras -> a Camera row each; published assets (pipe stamp) and
        things made in the shot -> an Animation item each. Things that can't
        be published are reported; the rest are still added."""
        selection = cmds.ls(selection=True, long=True) or []
        if not selection:
            self.status.show_message("Select what you want to publish in Maya first.", ok=False)
            return
        have = set(u for r in self._rows for u in r.get("uuids") or [])
        added, problems = [], []
        for node in selection:
            camera = cam.camera_transform(node) or cam.camera_in_group(node)
            try:
                if camera:
                    cam.check_camera([camera])
                    uuid = cmds.ls(camera, uuid=True)[0]
                    row = {"asset_type": "shot", "asset": shot, "code": cam.CAM_CODE,
                           "objects": [cmds.ls(camera)[0]], "uuids": [uuid],
                           "type_label": "camera"}
                else:
                    item = anim.classify([node])[0]
                    uuid = cmds.ls(item["root"], uuid=True)[0]
                    row = {"asset_type": "shot", "asset": item["name"], "code": anim.ANIM_CODE,
                           "objects": [cmds.ls(item["root"])[0]], "uuids": [uuid]}
                row.update(publish_for=publish_for, checked=True)
            except api.PublishError as e:
                problems.append(str(e))
                continue
            if uuid in have:
                continue        # already in the list (or a child of something that is)
            have.add(uuid)
            self._rows.append(row)
            added.append(row["asset"])
        self._render_table()
        lines = (["Added: %s" % ", ".join(added)] if added else
                 ["Nothing new to add." if not problems else ""])
        self.status.show_message("\n".join([l for l in lines if l] + problems),
                                 ok=not problems)

    def _add_lighting(self, shot):
        """Shot scene, Department Lighting: one row publishing the scene's
        lights, render settings and AOVs (publishTool_lighting, user
        2026-12-09). Nothing to select: it's the whole scene's lighting."""
        if any(r["code"] == lighting.LIGHT_CODE for r in self._rows):
            self.status.show_message("The lighting is already in the list.", ok=False)
            return
        self._rows.append({"asset_type": "shot", "asset": shot, "code": lighting.LIGHT_CODE,
                           "objects": [], "uuids": [], "type_label": lighting.TYPE_LABEL,
                           "checked": True})
        self._render_table()
        self.status.show_message(
            "Added %s's lighting: every light, the render settings and AOVs. Publish "
            "shares it; Build adds it to any shot." % shot)

    def _add_environment(self, asset):
        """Shot scene: a row publishing environment_SET to the picked
        environment asset (spec §4c)."""
        if any(r["code"] == env.ENV_CODE for r in self._rows):
            self.status.show_message("The environment is already in the list.", ok=False)
            return
        try:
            env.check_environment()
        except api.PublishError as e:
            self.status.show_message(str(e), ok=False)
            return
        self._rows.append({"asset_type": env.ENV_TYPE, "asset": asset, "code": env.ENV_CODE,
                           "objects": [], "uuids": [], "type_label": env.ENV_TYPE,
                           "checked": True,
                           "outputs": self._remembered_outputs(env.ENV_TYPE, asset)})
        self._render_table()
        self.status.show_message("Added the environment, to %s." % asset)

    def _save_into_asset(self):
        """The scene isn't in an asset's or a shot's scenes folder (never
        saved, or saved outside the pipe). If an asset is picked, offer to
        make it on scratch the way the Project Tool's Set Project does and
        save the scene there as its working file, so it can be published
        (user, 2026-10-26: fieldA was on H but not on scratch, so there was
        nowhere to save it and publish from). True once it's saved there."""
        film, code = self.picker.film(), self.picker.department()
        group, name = self.picker.group(), self.picker.name()
        if self.picker.kind() == picker.SHOT or code in SHOT_PUBLISH or not (film and name):
            self.status.show_message("Save your scene in an asset's or a shot's scenes "
                                     "folder first, or pick the asset to publish to.", ok=False)
            return False
        import projectTool_api as proj
        try:
            h_root, scratch_root = (api.resolve_root(r) for r in self._roots())
            api.check_roots(h_root, scratch_root)
            login = api.who()
        except api.PublishError as e:
            self.status.show_message(str(e), ok=False)
            return False
        rel = (film, "maya", "assets", group, name)
        project = proj.scratch_project(scratch_root, rel)
        folder = api.work_folder(project, code, login)
        current = cmds.file(query=True, sceneName=True)
        ext = os.path.splitext(current)[1].lower() if current else ".ma"
        ext = ext if ext in api.SCENE_EXTS else ".ma"
        number = 1
        while os.path.exists(os.path.join(folder, "%s_%03d%s" % (name, number, ext))):
            number += 1
        dest = os.path.normpath(os.path.join(folder, "%s_%03d%s" % (name, number, ext)))
        target = "%s / %s" % (group, name)
        mismatch = group != env.ENV_TYPE and self._looks_like_environment()
        text = ("This scene isn't saved in a pipeline project, so it can't be published yet."
                "\n\nSave it as the working scene of %s?\n  %s" % (target, dest))
        if mismatch:
            # 2026-10-26: an environment scene was saved into character/ATKS.
            text = ("This scene has an %s, but %s isn't an environment. Did you mean to "
                    "pick an environment asset?\n\n" % (env.ENVIRONMENT_SET, target)) + text
        if not os.path.isfile(os.path.join(project, proj.WORKSPACE)):
            text += ("\n\n%s isn't on your scratch drive yet: it'll be made first, as the "
                     "Project Tool's Set Project would." % name)
        if current:
            text += "\n\nThe file you have open now is left as it is."
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning if mismatch else QtWidgets.QMessageBox.Question)
        box.setWindowTitle("Save into %s" % target)
        box.setText(text)
        save = box.addButton("Save Here", QtWidgets.QMessageBox.AcceptRole)
        cancel = box.addButton(QtWidgets.QMessageBox.Cancel)
        box.setDefaultButton(cancel if mismatch else save)
        box.exec()
        if box.clickedButton() != save:
            self.status.show_message("Not added: save your scene in an asset's or a shot's "
                                     "scenes folder first.", ok=False)
            return False
        try:
            proj.set_project(h_root, scratch_root, rel, login)
            cmds.file(rename=dest)
            cmds.file(save=True, type="mayaAscii" if ext == ".ma" else "mayaBinary")
        except Exception as e:
            self.status.show_message("Couldn't save into %s: %s" % (name, e), ok=False)
            return False
        # The window follows the newly saved scene; keep what was picked.
        self.refresh()
        self.picker.set_current(film=film, code=code, group=group, name=name)
        return True

    def _add_row(self):
        """+ : add what the picker says. A shot department adds what's
        selected in the shot; an asset department adds that asset with
        the selection as its objects (nothing selected = whole scene)."""
        scene, ctx = self._scene_context()
        if not ctx:
            if not self._save_into_asset():
                return
            scene, ctx = self._scene_context()
        code, label = self.picker.department(), self.picker.dept_combo.currentText()
        group, name = self.picker.group(), self.picker.name()
        in_shot = ctx["kind"] == "shot"
        shot_dept = code in SHOT_PUBLISH
        # The department list is the same on both sides (locked): Asset or
        # Shot has to match what the department publishes.
        if shot_dept and self.picker.kind() != picker.SHOT:
            self.status.show_message("%s publishes a shot: pick Shot, then the shot."
                                     % label, ok=False)
            return
        if not shot_dept and self.picker.kind() != picker.ASSET:
            self.status.show_message("%s publishes an asset: pick Asset, then the asset."
                                     % label, ok=False)
            return
        # A shot's layout scene can publish its environment: Modeling, an
        # environment asset (spec §4c).
        env_from_shot = in_shot and code == api.MODEL_CODE and group == env.ENV_TYPE
        if in_shot and not shot_dept and not env_from_shot:
            self.status.show_message(
                "%s is published from an asset's scene. A shot scene publishes Layout or "
                "Animation, or its environment as Modeling of an environment asset."
                % label, ok=False)
            return
        if not name:
            self.status.show_message("There's nothing to pick for %s in %s yet."
                                     % (label, self.picker.film()), ok=False)
            return
        if shot_dept:
            if not in_shot or (ctx["film"], ctx["seq"], ctx["shot"]) != (
                    self.picker.film(), group, name):
                self.status.show_message(
                    "%s for %s is published from that shot's own scene: open one of its "
                    "scenes first." % (label, name), ok=False)
                return
            if code == lighting.LIGHT_CODE:
                return self._add_lighting(ctx["shot"])
            return self._add_selected_in_shot(ctx["shot"], code)
        if self.picker.film() != ctx["film"]:
            self.status.show_message("This scene is in %s, so it publishes to %s's assets."
                                     % (ctx["film"], ctx["film"]), ok=False)
            return
        if env_from_shot:
            return self._add_environment(name)
        if (code == api.MODEL_CODE and group == env.ENV_TYPE
                and self._looks_like_environment()):
            # An environment asset with an environment_SET is an environment
            # publish (user, 2026-10-26; 2026-10-23 a shed environment went
            # out as Modeling twice and left its image planes behind). No
            # environment_SET: a plain Modeling publish.
            code = env.ENV_CODE         # published as Modeling, by publishTool_env
        if any((r["asset_type"], r["asset"], r["code"]) == (group, name, code)
               for r in self._rows):
            self.status.show_message("%s %s is already in the list." % (name, label), ok=False)
            return
        # Whatever is selected in Maya becomes this row's objects; nothing
        # selected = the whole scene. environment_SET decides an environment.
        selection = [] if code == env.ENV_CODE else cmds.ls(selection=True) or []
        problem = self._check_objects(code, selection, group)
        if problem:
            self.status.show_message(problem, ok=False)
            return
        self._rows.append({"asset_type": group, "asset": name,
                           "code": code, "objects": list(selection),
                           "uuids": cmds.ls(selection, uuid=True) if selection else [],
                           "checked": True,
                           "outputs": self._remembered_outputs(group, name)
                           if code in (api.MODEL_CODE, env.ENV_CODE) else []})
        self._render_table()
        self.status.show_message(
            "Added %s %s: %s" % (name, label,
                                 ", ".join(selection) if selection else "whole scene"))

    def _remembered_outputs(self, asset_type, asset):
        """The formats this asset was last published with (on the H drive)."""
        h_root = self._roots()[0]
        if not (h_root and api.hfs.isdir(h_root)):
            return []
        return outputs.remembered(api.resolve_root(h_root), self.picker.film(),
                                  asset_type, asset)

    @staticmethod
    def _looks_like_environment():
        """True if the open scene has an environment_SET (spec §4c)."""
        return any(cmds.nodeType(n) == "objectSet"
                   for n in cmds.ls(env.ENVIRONMENT_SET) or [])

    @staticmethod
    def _check_objects(code, objects, asset_type=None):
        """Cameras only go to their shot (spec "Cameras"): a Camera row
        takes exactly one camera, an asset row never takes one."""
        if code == cam.CAM_CODE:
            try:
                cam.check_camera(objects)
            except api.PublishError as e:
                return str(e)
            return None
        if code == anim.ANIM_CODE:
            # Publish works out what each thing is (spec item 6a).
            try:
                anim.classify(objects)
            except api.PublishError as e:
                return str(e)
            return None
        if code == env.ENV_CODE:
            # environment_SET decides what goes, not the selection.
            try:
                env.check_environment()
            except api.PublishError as e:
                return str(e)
            return None
        cameras = cam.contains_camera(objects)
        if cameras:
            return ("Cameras are published to their shot, not to an asset: %s\n"
                    "Open the shot scene and use a Camera row." % ", ".join(cameras))
        if code == api.MODEL_CODE:
            try:
                import publishTool_textures as tex
                api.check_not_a_rig(objects)
                tex.collect(api._model_roots(objects))     # missing textures
            except api.PublishError as e:
                return str(e)
        if code == api.RIG_CODE:
            # Rigs must carry a hand-made cache_SET (spec "cache_SET") and
            # control sets (spec "Rig sets: controls and render geo").
            try:
                import publishTool_textures as tex
                api.check_rig_selection(objects)
                api.check_cache_set(objects)
                api.check_control_sets(objects, asset_type)
                tex.collect(objects)        # missing textures
            except api.PublishError as e:
                return str(e)
        return None

    def _set_objects(self):
        selection = cmds.ls(selection=True) or []
        rows = self._selected_rows()
        if not rows or not selection:
            self.status.show_message("Select row(s) in the list and object(s) in Maya first.",
                                     ok=False)
            return
        for r in rows:
            problem = self._check_objects(self._rows[r]["code"], selection,
                                          self._rows[r]["asset_type"])
            if problem:
                self.status.show_message(problem, ok=False)
                return
        for r in rows:
            self._rows[r]["objects"] = list(selection)
            self._rows[r]["uuids"] = cmds.ls(selection, uuid=True)
        self._render_table()

    def _clear_objects(self):
        for r in self._selected_rows():
            if self._rows[r]["code"] == cam.CAM_CODE:
                self.status.show_message("A Camera row always publishes just its camera.",
                                         ok=False)
                continue
            if self._rows[r]["code"] == anim.ANIM_CODE:
                self.status.show_message("An Animation row publishes what you select: select "
                                         "it in Maya and use Set Objects from Selection.", ok=False)
                continue
            if self._rows[r]["code"] == api.RIG_CODE:
                self.status.show_message("A Rigging row publishes the rig's top group: select "
                                         "it in Maya and use Set Objects from Selection.", ok=False)
                continue
            self._rows[r]["objects"] = []
            self._rows[r]["uuids"] = []
        self._render_table()

    def _remove_rows(self):
        """- : take the highlighted rows off; with none highlighted, the row
        for what the picker shows (user, 2026-10-26: "-" left ATKS in the
        list, since nothing was highlighted)."""
        rows = self._selected_rows()
        if not rows:
            picked = (self.picker.group(), self.picker.name(), self.picker.department())
            # An environment row is its asset's Modeling.
            rows = [i for i, r in enumerate(self._rows)
                    if (r["asset_type"], r["asset"], api.MODEL_CODE
                        if r["code"] == env.ENV_CODE else r["code"]) == picked]
        if not rows:
            self.status.show_message("Highlight the rows to take off the list, then press -.",
                                     ok=False)
            return
        for r in reversed(sorted(rows)):
            del self._rows[r]
        self._render_table()

    # -- publish ----------------------------------------------------------

    def _match_project(self):
        mismatch = api.project_mismatch()
        if mismatch:
            try:
                api.set_maya_project(mismatch["scene"]["folder"])
            except api.PublishError as e:
                self.status.show_message(str(e), ok=False)
                return
            self.status.show_message("Maya project set to %s, where the open scene is."
                                     % api.place_label(mismatch["scene"]))
        self.refresh()

    def _publish(self):
        # Signed in to ShotGrid as yourself, or nothing is published (and
        # nothing reaches H) (user 2026-12-07).
        try:
            api.check_signed_in()
        except api.PublishError as e:
            self.status.show_message("Not published. " + str(e), ok=False)
            if isinstance(e, api.NotSignedIn):
                api.offer_sign_in(self, e)      # refuse with the fix (2026-12-09)
            return
        mismatch = api.project_mismatch()
        if mismatch and not picker.confirm_mismatch(
                self, api.mismatch_text(mismatch, "Publish"), "Publish"):
            self.status.show_message("Not published: the open scene isn't in your Maya "
                                     "project.", ok=False)
            return
        if self._missing_caches() and not self._ask_publish_without_caches():
            self.status.show_message("Not published: tick ABC, USD or FBX on the Animation "
                                     "rows (or Cache all as) for caches.", ok=False)
            return
        # The shot is what the timeline shows: back from the preroll view.
        back = anim.show_shot_range()
        self._sync_roll_view()
        if back:
            print("Publish Tool: timeline put back on the shot's range, %d-%d, to publish."
                  % back)
        scene = cmds.file(query=True, sceneName=True)
        if cmds.file(query=True, modified=True):
            # Changes: offer the next version, like renderSub (user,
            # 2026-11-24); saving over stays as the artist's choice. An
            # unchanged scene publishes as it is, with no new working file.
            next_name = os.path.basename(api.version_up_path(scene)) if scene else None
            box = QtWidgets.QMessageBox(self)
            box.setIcon(QtWidgets.QMessageBox.Question)
            box.setWindowTitle("Unsaved changes")
            box.setText("Your scene has unsaved changes.\n"
                        + ("Save it as %s and publish that version?" % next_name if next_name
                           else "Save it now and publish the saved version?"))
            up = box.addButton("Version Up and Publish", QtWidgets.QMessageBox.AcceptRole) \
                if next_name else None
            save = box.addButton("Save Over and Publish" if next_name else "Save and Publish",
                                 QtWidgets.QMessageBox.AcceptRole)
            box.addButton(QtWidgets.QMessageBox.Cancel)
            box.setDefaultButton(up or save)
            box.exec()
            clicked = box.clickedButton()
            if clicked is None or clicked not in [b for b in (up, save) if b]:
                # Never a silent no-op (user, 2026-10-26).
                self.status.show_message("Not published: the scene has unsaved changes. "
                                         "Save it, or press Publish and pick a save.",
                                         ok=False)
                return
            if clicked is up:
                try:
                    api.save_version_up()
                except (api.PublishError, RuntimeError) as e:
                    self.status.show_message("Not published: %s" % e, ok=False)
                    return
            else:
                cmds.file(save=True)
        try:
            self._publish_saved()
        finally:
            # The publish puts the working scene back as it was, but the
            # playblast (isolate select, panel camera) can leave Maya
            # thinking it changed, so after a cancelled publish the next
            # Publish asked to save again (user, 2026-10-26). It was saved
            # just above, so it's still the saved scene.
            cmds.file(modified=False)

    def _publish_saved(self):
        """Publish the ticked rows from the saved scene."""

        scene = cmds.file(query=True, sceneName=True)
        self._sync_objects()    # anything renamed since the last refresh
        frame_count = None if self.timeline_chk.isChecked() else self.frames_spin.value()
        notes = self.notes_edit.toPlainText().strip()
        lines, ok, published, cancelled = [], True, False, False
        failures = []   # for the FailedDialog
        warnings = []   # published, but needs a look (FailedDialog, amber)
        clash = None    # (failure text, uuids): a namespace clash, offered a fix
        _, ctx = self._scene_context()
        in_shot = bool(ctx) and ctx["kind"] == "shot"
        # Only the ticked rows. All the Animation items for one stage go out
        # as ONE publish (one shared version number, spec item 1), so they
        # become a single job here.
        rows = [r for r in self._rows if r["checked"]]
        anim_rows = [r for r in rows if r["code"] == anim.ANIM_CODE]
        jobs = [r for r in rows if r["code"] != anim.ANIM_CODE]
        for _, stage, _ in anim.PUBLISH_FOR:
            items = [r for r in anim_rows if r["publish_for"] == stage]
            if items:
                job = {"asset_type": "shot", "asset": ", ".join(r["asset"] for r in items),
                       "code": anim.ANIM_CODE, "publish_for": stage,
                       "objects": [r["objects"][0] for r in items],
                       # The rows' cache ticks: one publish, so any row's
                       # tick caches every item (2026-11-25: the job
                       # dropped them, so no cache was ever written).
                       "outputs": [k for k in outputs.FORMAT_KEYS
                                   if any(k in (r.get("outputs") or ()) for r in items)],
                       "roll": self._roll()}
                # The shot camera for the same stage goes in the same publish:
                # one movie, one ShotGrid Version (user, 2026-10-28).
                camera = next((r for r in jobs if r["code"] == cam.CAM_CODE
                               and r["publish_for"] == stage and r["objects"]), None)
                if camera:
                    jobs.remove(camera)
                    job["camera"] = camera["objects"][0]
                    job["camera_outputs"] = camera.get("outputs") or []
                    job["asset"] += " + camera"
                jobs.append(job)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        queued = []     # handed to the background: (job id, label)
        # Maya comes back once the files are made; they go to H and
        # ShotGrid in the background (user, 2026-12-11).
        background = handoff.enabled()
        background.__enter__()
        try:
            for row in jobs:
                label = "%s %s" % (row["asset"], row["code"])
                # Anything published under a shot (cameras, characters' anim,
                # ...) always uses the whole timeline (spec "Shot publishes").
                frames = None if row["asset_type"] == "shot" else frame_count
                if row["code"] == env.ENV_CODE and in_shot:
                    # The shot's timeline is locked on, but an environment
                    # is a still: 2 frames, like any asset by default.
                    frames = ENV_SHOT_FRAMES
                if row["code"] == anim.ANIM_CODE:
                    label = "%s %s" % (row["asset"],
                                       anim.PUBLISH_FOR_LABELS[row["publish_for"]])
                review = self._review(label)
                try:
                    if row["code"] == lighting.LIGHT_CODE:
                        plan = lighting.publish_lighting(scene, *self._roots(), notes=notes,
                                                         review=review, label=label)
                    elif row["code"] == cam.CAM_CODE:
                        plan = cam.publish_camera(scene, *self._roots(),
                                                  camera=row["objects"][0],
                                                  frame_count=frames, notes=notes,
                                                  publish_for=row["publish_for"],
                                                  review=review, outputs=row.get("outputs"),
                                                  label=label)
                    elif row["code"] == anim.ANIM_CODE:
                        plan = anim.publish_anim(scene, *self._roots(),
                                                 objects=row["objects"], notes=notes,
                                                 publish_for=row["publish_for"],
                                                 review=review, camera=row.get("camera"),
                                                 caches=row.get("outputs"),
                                                 camera_outputs=row.get("camera_outputs"),
                                                 roll=row.get("roll") or (0, 0),
                                                 label=label)
                        if plan.get("caches"):
                            label += " (Final: %s caches)" % " + ".join(
                                f.upper() for f in plan.get("caches"))
                        elif plan["stage"] == anim.ANIMATION:
                            label += " (no caches: tick ABC or USD on the row for them)"
                    else:
                        plan = api.publish(scene, *self._roots(), code=row["code"],
                                           frame_count=frames, notes=notes,
                                           objects=row["objects"],
                                           target=(row["asset_type"], row["asset"]),
                                           review=review, outputs=row.get("outputs"),
                                           label=label)
                except api.PublishCancelled:
                    lines.append("%s: cancelled after watching the movie, nothing published."
                                 % label)
                    cancelled = True
                    continue
                except api.NamespaceClash as e:
                    lines.append("%s: FAILED — nothing published:\n  %s" % (label, e))
                    clash = clash or ("%s — nothing published:\n%s" % (label, e), e.uuids)
                    ok = False
                    continue
                except Exception as e:
                    lines.append("%s: FAILED — nothing published:\n  %s" % (label, e))
                    failures.append("%s — nothing published:\n%s" % (label, e)
                                    + ("" if isinstance(e, api.PublishError) else
                                       "\n\n" + UNEXPECTED_ERROR_HINT))
                    ok = False
                    continue
                published = True
                if plan.get("queued"):
                    version = "v%03d (%s)" % (plan["version"], plan["login"])
                    if plan.get("camera_plan"):
                        version += ", camera v%03d" % plan["camera_plan"]["version"]
                    lines.append("%s: %s made. Sending it to the H drive and ShotGrid in the "
                                 "background: keep working. Scout shows the upload; Maya "
                                 "says when it's there." % (label, version))
                    queued.append((plan["queued"], label))
                    continue
                more = handoff.describe(plan, label)
                lines += more[0]
                failures += more[1]
                warnings += more[2]
                ok = ok and more[3]
            if published:
                line = self._back_up_studio_library(scene, queued)
                if line:
                    lines.append(line)
        finally:
            background.__exit__(None, None, None)
            QtWidgets.QApplication.restoreOverrideCursor()
        for job_id, label in queued:
            watch(job_id, label)
        if ok and not cancelled:
            # Kept after a failure or cancel so the student doesn't have to
            # retype them.
            self.notes_edit.clear()
        self._render_table()
        self.status.show_message("\n".join(lines), ok=ok)
        if failures or warnings:
            FailedDialog(failures, parent=self, warnings=warnings).exec()
        if clash:
            dialog = NamespaceFixDialog(clash[0], api.plan_namespace_fix(clash[1]), self)
            dialog.exec()
            if dialog.fixed:
                self.status.show_message(
                    "Namespace clashes fixed%s. Press Publish again (it saves first)."
                    % (" (namespaces %s removed)" % ", ".join(dialog.removed)
                       if dialog.removed else ""))

    def _review(self, label):
        """The publish's review step: watch the movie in RV, then Publish or
        Cancel (api.review_before_publish)."""
        def review(movie, plan):
            reason = "" if movie else (getattr(api._shotgrid(), "last_encode_problem", None)
                                       or "RV's rvio wasn't found on this machine.")
            QtWidgets.QApplication.restoreOverrideCursor()
            try:
                dialog = ReviewDialog(movie, "%s v%03d" % (label, plan["version"]), reason, self)
                return dialog.exec() == QtWidgets.QDialog.Accepted
            finally:
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        return review

    def _back_up_studio_library(self, scene, queued):
        """Every publish, iterative or final, backs up the film's Studio
        Library folders to the H drive (spec §4b), in the background like
        the publish (pipeDev/CLAUDE.md 3: sending to H never holds the
        artist up); the job goes on queued. A problem here never undoes the
        publish; it's reported as a line."""
        try:
            h_root, scratch_root = (api.resolve_root(r) for r in self._roots())
            if api.hfs.is_cloud(h_root):
                # It replaces files on H; not on Google Drive yet (OPEN).
                return "Studio Library not backed up (not on Google Drive yet)."
            _, rel = api.find_film_folder(scene)
            args = dict(scratch_root=scratch_root, h_root=h_root, film=rel[0])
            try:
                queued.append((handoff.queue_call("Studio Library backup",
                                                  "pipeStudioLibrary.back_up_job", args),
                               "Studio Library backup"))
                return ""
            except Exception:       # noqa: BLE001 (no background: here, as before)
                return "\n".join(slib.back_up_job(**args)["lines"])
        except Exception as e:
            return "Studio Library not backed up: %s" % e

    def changeEvent(self, event):
        # Re-check the open scene whenever the window is brought forward
        # (H only for a new scene: _on_activated).
        if event.type() == QtCore.QEvent.ActivationChange and self.isActiveWindow():
            self._on_activated()
        # QDialog directly, not super(PublishToolUI, ...): a window left open
        # through a reinstall is an instance of the old class, and the
        # reloaded module's PublishToolUI isn't its type (2026-10-30).
        QtWidgets.QDialog.changeEvent(self, event)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_instance = None


# ---------------------------------------------------------------------------
# Handed-off publishes: say when each is on H and ShotGrid (or failed)
# ---------------------------------------------------------------------------

_WATCH = {"jobs": {}, "timer": None}
WATCH_SECONDS = 3


def watch(job_id, label):
    """Look out for a background publish's result. The timer lives on
    Maya's main window, so it keeps going with the Publish window closed."""
    _WATCH["jobs"][job_id] = label
    timer = _WATCH["timer"]
    try:
        alive = timer is not None and shiboken6.isValid(timer)
    except Exception:       # noqa: BLE001
        alive = False
    if not alive:
        timer = QtCore.QTimer(_maya_main_window())
        timer.timeout.connect(_check_jobs)
        _WATCH["timer"] = timer
    if not timer.isActive():
        timer.start(WATCH_SECONDS * 1000)


def _check_jobs():
    for job_id, label in list(_WATCH["jobs"].items()):
        try:
            done = handoff.result(job_id)
        except Exception as e:      # noqa: BLE001 (keep looking)
            print("Publish: couldn't read %s's result: %s" % (label, e))
            continue
        if done is None:
            continue
        del _WATCH["jobs"][job_id]
        if not done.get("gone"):
            _show_result(done, label)
        handoff.forget(job_id)
    if not _WATCH["jobs"] and _WATCH["timer"] is not None:
        _WATCH["timer"].stop()


def _show_result(done, label):
    text = "\n".join(done.get("lines") or [])
    print("Publish (background): " + text)
    ok = done.get("ok")
    if done.get("quiet") and ok:
        return          # nothing to say (a backup with nothing new)
    headline = done.get("headline") or "%s %s" % (
        label, "is on H and ShotGrid" if ok else "needs a look (Script Editor / dialog)")
    try:
        cmds.inViewMessage(assistMessage="Publish: " + headline,
                           position="topCenter", fade=True, fadeStayTime=4000 if ok else 8000)
    except Exception:       # noqa: BLE001
        pass
    window = globals().get("_instance")
    try:
        if window is not None and shiboken6.isValid(window) and window.isVisible():
            window.status.show_message(text, ok=ok)
            window._render_table()
    except Exception:       # noqa: BLE001
        pass
    if done.get("failures") or done.get("warnings"):
        FailedDialog(done.get("failures") or [], parent=_maya_main_window(),
                     warnings=done.get("warnings") or []).exec()



def show():
    global _instance
    if _instance is not None:
        try:
            _instance.close()
        except RuntimeError:
            pass
    _instance = PublishToolUI()
    _instance.show()
    # Background publishes not reported yet (Maya was closed while they
    # ran, or they're still going): say how they went.
    try:
        for job_id, label in handoff.unreported():
            watch(job_id, label)
    except Exception as e:      # noqa: BLE001
        print("Publish: couldn't look for background publishes: %s" % e)
    return _instance
