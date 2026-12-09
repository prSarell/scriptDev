"""
Build Tool — UI
Two tabs:
  Build Shot  — the list for the shot (or asset) the open scene is saved
                in (spec §4n: no Build into; an untitled scene starts
                empty and Build saves it first). In a shot it starts with
                the department list of the department the scene is saved
                under: that department's newest publish of the shot
                (spec §4o). One row of dropdowns,
                Add to list: Film, Asset or Shot, Department, Type or
                Sequence, Asset or Shot, and on the Shot side Type and
                Item (e.g. Cache, scout_ABC); then Load list (the picked
                department's list for the picked shot), - and +. One click pulls every ticked
                row from the H drive and loads it into the open scene.
                Each rig's Keys dropdown puts one of the scene's shot's
                Layout/Animation keys back on it (roll back).
                The USD tick loads a model or environment published
                with USD as a USD stage instead (spec §4h).
                Building into an asset works the same way: referenced,
                like a shot (user, 2026-10-30: one Build button, no
                context). The mpModel shelf's Convert to Model makes a
                referenced model editable.
  My Scratch  — what's on the scratch drive, how safe it is to remove,
                and removal to the Recycle Bin.

Dev launch (Script Editor, Python tab):

    import sys, importlib
    for p in (r"C:\\Users\\scout\\Documents\\maya\\scriptDev\\pipeDev\\publishDev",
              r"C:\\Users\\scout\\Documents\\maya\\scriptDev\\pipeDev\\buildDev"):
        if p not in sys.path: sys.path.insert(0, p)
    import publishTool_api, pipeEnv, buildTool_api, pipePicker, buildTool_ui
    for m in (publishTool_api, pipeEnv, buildTool_api, pipePicker, buildTool_ui): importlib.reload(m)
    buildTool_ui.show()
"""

import sys
import os

import maya.cmds as cmds
from maya import OpenMayaUI as omui
from PySide6 import QtWidgets, QtCore, QtGui
import shiboken6

_DIR = os.path.dirname(__file__)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

import buildTool_api as api
import pipePicker as picker
pub = api.pub

# One row of dropdowns, Add to list (user, 2026-11-27, spec §4n: "we don't
# need the Build into menu"): Film | Asset or Shot | the department that
# published it | Asset type or Sequence | Asset or Shot, then on the Shot
# side Type and Item, then Load list, - and +. Its Department only picks
# which publish (scout's rig vs scout's model): every department sees
# everything. The list is built into the open scene, whatever the Maya
# project is; the shot or asset is where that scene is saved. The
# department list is LOCKED (user, 2026-10-30; buildTool_api.DEPARTMENTS).
SOURCE_DEPARTMENTS = [(label, code, picker.ANY, True) for label, code in api.DEPARTMENTS]
# Published for a shot itself, not an asset: its own come with it, and
# Add to list's Shot side brings another shot's (user, 2026-11-12).
SHOT_ITEMS = ("camera", "cache", "lights")
# Add to list's Type dropdown, in order (user, 2026-11-25).
# Cache first: when the shot has a cache, Type says Cache (user 2026-12-07:
# "if there is a cache published this menu should say cache"). Lights: a
# shot's Lighting publish (user 2026-12-09), offered only when Department is
# Lighting, since only Lighting publishes it.
SHOT_ITEM_TYPES = (("cache", "Cache"), ("camera", "Camera"), ("lights", "Lights"))
# The list's columns. USD (spec §4h, 2026-11-23): tick to load a model or
# environment as a USD stage instead of a Maya reference.
COL_NAME, COL_TYPE, COL_DEPT, COL_VERSION, COL_USD, COL_KEYS, COL_IN, COL_STATUS = range(8)

STATUS_TEXT = {
    api.SAFE: ("Safe to remove", "#7fbf7f"),
    api.CHANGED: ("Changed since last publish", "#e0a060"),
    api.UNPUBLISHED: ("Not backed up", "#e06060"),
}


def _maya_main_window():
    ptr = omui.MQtUtil.mainWindow()
    return shiboken6.wrapInstance(int(ptr), QtWidgets.QWidget)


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
            print("Build Tool: %s" % text)


def _table(headers):
    table = QtWidgets.QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _heading(text):
    label = QtWidgets.QLabel("<b>%s</b>" % text)
    label.setContentsMargins(0, 6, 0, 0)
    return label


def _cell(text, colour=None):
    item = QtWidgets.QTableWidgetItem(text)
    if colour:
        item.setForeground(QtGui.QColor(colour))
    return item


def _check_cell(text, checked):
    """A row's first cell: its name with the tick that says it's built."""
    item = _cell(text)
    item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
                  | QtCore.Qt.ItemIsUserCheckable)
    item.setCheckState(QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked)
    return item


# ---------------------------------------------------------------------------
# Build Shot tab
# ---------------------------------------------------------------------------

class BuildShotTab(QtWidgets.QWidget):
    """Pick what's published into a list, then Build pulls + loads every
    ticked row into the open scene in one click. The shot or asset is
    where the open scene is saved (spec §4n); an untitled scene is saved
    first (Build asks where)."""

    def __init__(self, get_roots, parent=None):
        super(BuildShotTab, self).__init__(parent)
        self._get_roots = get_roots
        self._target_shot = None     # (film, seq, shot) the open scene is saved in
        # Or (film, asset_type, asset) for a scene saved in an asset: built
        # the same way, referenced (user, 2026-10-30).
        self._target_asset = None
        self._scene = None           # the scene the target was read from
        self._published = []     # everything on the H drive for the list's film
        self._published_film = None
        self._other_films = {}   # film -> list_published, for the picker
        self._shot_keys = {}     # (film, seq, shot) -> api.list_shot_keys
        self._shot_items = {}    # (film, seq, shot, department) -> api.shot_items
        self._dept_lists = {}    # (film, seq, shot, department) -> api.department_publish
        self._department = None  # the department the open scene is saved under (spec §4o)
        self._keys_src = None    # the shot the Keys dropdowns list: the scene's
        self._rows = []          # the list: published entries shown in the table
        self._removed = set()    # keys taken off the list (kept until the shot changes)

        self.target_lbl = QtWidgets.QLabel()
        self.target_lbl.setWordWrap(True)

        # Add to list (see SOURCE_DEPARTMENTS), then Load list, - and +.
        # Type and Item (user, 2026-11-25), Shot side only: what the
        # department published for the shot, then which one.
        self.picker = picker.TargetPicker(SOURCE_DEPARTMENTS, self._items_for,
                                          shot_items=self._picker_shot_items)
        self.picker.dept_combo.setToolTip("Which publish: a model, a rig, an environment... "
                                          "Every department can build everything.")
        self.picker.add_clicked.connect(self._add_asset)
        self.picker.remove_clicked.connect(self._remove_rows)
        # Load list (user, 2026-11-27): the picked department's list for the
        # picked shot (its newest publish, spec §4o) joins this one, the way
        # + adds one row.
        self.load_btn = QtWidgets.QPushButton("Load list")
        self.load_btn.setToolTip("Add the picked department's list for the picked shot (what "
                                 "its newest publish of the shot holds) to this list. Nothing "
                                 "already here is taken off.")
        self.load_btn.clicked.connect(self._load_list)
        row = self.picker.layout()
        row.insertWidget(row.indexOf(self.picker.remove_btn), self.load_btn)

        # The list, filtered by department (user, 2026-10-21).
        self.filter_combo = QtWidgets.QComboBox()
        self.filter_combo.setToolTip("Show only one department's assets in the list. "
                                     "Build still builds the whole list.")
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        show = QtWidgets.QHBoxLayout()
        show.addWidget(QtWidgets.QLabel("Show:"))
        show.addWidget(self.filter_combo)
        # Which cache formats are offered (user, 2026-12-01: "a check box to
        # display types of cache USD alembic FBX"). Remembered per machine.
        # Nothing ticked = every format (user 2026-12-07: "the cache list
        # should show everything unless ABC USD or FBX are checked").
        show.addSpacing(12)
        show.addWidget(QtWidgets.QLabel("Caches:"))
        self.cache_fmt = {}
        shown = self._shown_formats()
        for key, label in (("abc", "ABC"), ("usd", "USD"), ("fbx", "FBX")):
            box = QtWidgets.QCheckBox(label)
            box.setChecked(key in shown)
            box.setToolTip("Only offer %s caches (Add to list's Item and the shot's own "
                           "caches). With none of ABC / USD / FBX ticked, every cache is "
                           "offered. Caches already in the list stay." % label)
            box.toggled.connect(self._on_cache_formats)
            show.addWidget(box)
            self.cache_fmt[key] = box
        show.addStretch(1)
        self.table = _table(["Asset", "Type", "Department", "Version", "USD", "Keys",
                             "In this shot", "Status"])
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.itemChanged.connect(self._on_item_changed)
        self.picker.remove_btn.setToolTip(
            "Take the highlighted assets off the list. Only the list changes: anything "
            "already in your scene stays there.")
        refresh_btn = QtWidgets.QPushButton("Refresh")
        refresh_btn.setToolTip("Look at the H drive again for new publishes. "
                               "Your list and version choices are kept.")
        refresh_btn.clicked.connect(self._on_refresh_clicked)
        repair_btn = QtWidgets.QPushButton("Repair")
        repair_btn.setToolTip("Find references in the open scene whose files are "
                              "missing, and pull those exact versions back from the H drive.")
        repair_btn.clicked.connect(self._repair)
        list_btns = QtWidgets.QHBoxLayout()
        list_btns.addWidget(refresh_btn)
        list_btns.addWidget(repair_btn)
        list_btns.addStretch(1)

        # One button, the same for a shot or an asset (user, 2026-10-30: "we
        # don't want a context sensitive build button").
        build_btn = self.build_btn = QtWidgets.QPushButton("Build")
        build_btn.setToolTip(
            "Brings every ticked row into the open scene (pulled from the H drive into "
            "your scratch publish folder). An untitled scene is saved first: you pick "
            "where, and that shot or asset is the one built.\n"
            "To work on a published model in an asset, Build it, then use Convert on "
            "the mpModel shelf.")
        build_btn.setMinimumHeight(36)
        build_btn.clicked.connect(self._build_shot)

        self.status = StatusLabel()
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.target_lbl)
        layout.addWidget(_heading("Add to the list"))
        layout.addWidget(self.picker)
        layout.addLayout(show)
        layout.addWidget(self.table, 1)
        layout.addLayout(list_btns)
        layout.addWidget(build_btn)
        layout.addWidget(self.status)

    # -- filling ----------------------------------------------------------

    def refresh(self):
        """Read the shot or asset from where the open scene is saved, refill
        the picker's films and load the list."""
        h_root = self._get_roots()[0]
        films = api.list_films(h_root) if h_root else []
        self._read_target()
        target = self._target_shot or self._target_asset
        if target and target[0] not in films:
            films = films + [target[0]]
        self.picker.set_films(films, target[0] if target else None)
        self._load_shot()

    def check_target(self):
        """Another scene opened (or the scene saved somewhere else) since
        the list was made: start again from it. Otherwise the list (and its
        ticks) stays as it is."""
        if (cmds.file(query=True, sceneName=True) or "") != self._scene:
            self.refresh()

    def _read_target(self):
        """_target_shot / _target_asset from where the open scene is saved
        (spec §4n). Untitled, or saved outside the pipe's shot and asset
        folders: neither."""
        self._scene = cmds.file(query=True, sceneName=True) or ""
        place = pub.pipe_place(self._scene)
        target = (place["film"], place["group"], place["name"]) if place else None
        self._target_shot = target if place and place["kind"] == "shot" else None
        self._target_asset = target if place and place["kind"] == "asset" else None
        self._department = api.scene_department(self._scene) if place else None

    def film(self):
        """The list's film (for the My Scratch tab)."""
        return self._film()

    def _film(self):
        """The list's film: the scene's shot or asset's, else (an untitled
        scene) the film it was loaded for, else the picker's."""
        target = self._target_shot or self._target_asset
        if target:
            return target[0]
        return self._published_film or self.picker.film()

    def _asset_dir(self):
        scratch_root = self._get_roots()[1]
        if not (self._target_asset and scratch_root):
            return None
        return api.asset_folder(scratch_root, *self._target_asset)

    def _shot_dir(self):
        """The shot's (or asset's) folder on scratch: Build references into
        either the same way (user, 2026-10-30)."""
        scratch_root = self._get_roots()[1]
        if self._target_shot and scratch_root:
            return api.shot_folder(scratch_root, *self._target_shot)
        return self._asset_dir()

    def _items_for(self, film, code, kind):
        """Add to list's last two dropdowns: the assets with a publish for
        that department (environments, for Environment), or on the Shot
        side the shots with something published by it (its camera, its
        caches), to build here (user, 2026-11-12: "any asset from any shot
        or department")."""
        h_root = self._get_roots()[0]
        if not (h_root and pub.hfs.isdir(h_root)):
            return []
        if kind == picker.SHOT:
            shots = api.list_shots(h_root, film)
            # Google Drive: every shot's scenes and caches asked for at once,
            # not shot by shot (441 requests one at a time took 100 s).
            pub.hfs.warm(os.path.join(api.shot_folder(h_root, film, seq, shot), sub)
                         for seq, shot in shots for sub in ("scenes", "cache"))
            # Also the shots the department has published, for Load list.
            return [(seq, shot) for seq, shot in shots
                    if self._shot_items_for(film, seq, shot, code)
                    or self._dept_list(film, seq, shot, code)]
        found = []
        for p in self._published_in(film):
            item = (p["asset_type"], p["asset"])
            # Once each, even with a Modeling and an old environment publish.
            if (p["code"] == code and p.get("kind") not in SHOT_ITEMS
                    and item not in found):
                found.append(item)
        return found

    def _dept_list(self, film, seq, shot, code):
        """A department's list for a shot (spec §4o): its newest publish's
        contents, or None (read once per load of the list)."""
        key = (film, seq, shot, code)
        if key not in self._dept_lists:
            h_root = self._get_roots()[0]
            self._dept_lists[key] = (api.department_publish(h_root, film, seq, shot, code)
                                     if code and h_root else None)
        return self._dept_lists[key]

    def _list_rows(self, film, seq, shot, contents):
        """Rows for a department's list, taken the way the open scene's
        department takes them (spec §4o): Layout and Animation get rigs
        (referenced) and the rest as published; Lighting, FX and the others
        get an asset's caches in its place when the publish made them (the
        Alembic ticked, other formats listed unticked); Creature gets both.
        Returns ([new row], [name not on H any more])."""
        h_root = self._get_roots()[0]
        shot_h = api.shot_folder(h_root, film, seq, shot)
        by_key = dict((self._key(p), p) for p in self._published_in(film)
                      if p.get("kind") not in SHOT_ITEMS)
        caches = [p for p in self._shot_items_for(film, seq, shot, None)
                  if p.get("kind") == "cache"]

        def cache_entry(rel):
            want = os.path.normcase(os.path.normpath(os.path.join(shot_h, rel)))
            return next((p for p in caches if any(
                os.path.normcase(os.path.normpath(path)) == want
                for path in p["versions"].values())), None)

        have = set(self._key(r) for r in self._rows)
        dept = self._department
        rows, missing = [], []
        for item in api.department_items(contents):
            found = [(fmt, cache_entry(rel)) for fmt, rel in sorted(
                item["caches"].items(), key=lambda kv: api.CACHE_FORMATS.index(kv[0])
                if kv[0] in api.CACHE_FORMATS else 99)]
            if item["key"] and api.takes_asset(dept, bool(found)):
                p = by_key.get(item["key"])
                if not p:
                    missing.append(item["name"] or item["key"].split("/")[1])
                elif item["key"] not in have:
                    row = self._row(p, p["latest"], usd=item["usd"])
                    row["checked"] = row["checked"] or row.get("in_scene") is None
                    rows.append(row)
                    have.add(item["key"])
            if found and api.takes_caches(dept):
                first = next((p for _, p in found if p), None)
                for fmt, p in found:
                    if not p:
                        missing.append("%s (%s cache)" % (item["name"], fmt.upper()))
                    elif self._key(p) not in have:
                        row = self._row(p, p["latest"])
                        if row.get("in_scene") is None:
                            row["checked"] = p is first
                        rows.append(row)
                        have.add(self._key(p))
        return rows, missing

    def _shot_items_for(self, film, seq, shot, code):
        """What a shot published for a department, to build here (camera,
        caches; api.shot_items). The scene's own shot gives its own
        entries, so they're the same rows as the ones it already lists."""
        if self._target_shot and tuple(self._target_shot) == (film, seq, shot):
            return [p for p in self._published if p.get("kind") in SHOT_ITEMS
                    and (code is None
                         or p.get("kind") == "lights" and code == api.LIGHTING_CODE
                         or p.get("kind") == "cache" and p.get("department", "anim") == code
                         or p.get("kind") == "camera" and any(
                             api._camera_published_from(f["map"]) == code
                             for f in p["files"].values()))]
        key = (film, seq, shot, code)
        if key not in self._shot_items:
            self._shot_items[key] = api.shot_items(self._get_roots()[0], film, seq, shot, code)
        return self._shot_items[key]

    # A new name 2026-12-07: the old one (pipeBuildCacheFormats) started on
    # USD only, so everyone starts again from nothing ticked = everything.
    FORMATS_VAR = "pipeBuildCacheFilter"

    @classmethod
    def _shown_formats(cls):
        """The cache format boxes ticked on this machine (none the first
        time: every format offered)."""
        if cmds.optionVar(exists=cls.FORMATS_VAR):
            saved = cmds.optionVar(query=cls.FORMATS_VAR) or ""
            return tuple(k for k in api.CACHE_FORMATS if k in saved.split(","))
        return ()

    def _ticked_formats(self):
        if not getattr(self, "cache_fmt", None):        # still being built
            return self._shown_formats()
        return tuple(k for k, box in self.cache_fmt.items() if box.isChecked())

    def _cache_formats(self):
        """The formats offered: the ones ticked, or all of them when none is
        (user 2026-12-07)."""
        return self._ticked_formats() or api.CACHE_FORMATS

    def _on_cache_formats(self, *_):
        cmds.optionVar(stringValue=(self.FORMATS_VAR, ",".join(self._ticked_formats())))
        if self._published:
            self._refresh_list()
        else:
            self.picker.refill_shot_items(self.picker.item_type(), self.picker.item())

    def _picker_shot_items(self, film, code, seq, shot):
        """Add to list's Type and Item dropdowns (user, 2026-11-25): what
        the department published for the shot, Camera then Cache, and of
        each the ones there are (a cache as scout_ABC, scout_USD...),
        keyed by their list key."""
        h_root = self._get_roots()[0]
        if not (h_root and pub.hfs.isdir(h_root)):
            return []
        items = self._shot_items_for(film, seq, shot, code)
        # Caches: every item's newest, in the formats offered
        # (api.latest_caches); older ones are in the version menu of the row.
        # The ticks only narrow the Item list, never Type (user 2026-12-07:
        # "cache check boxes should not impact the publish type menu"): if
        # they'd leave no cache, every cache is offered.
        caches = [p for p in items if p.get("kind") == "cache"]
        latest = set(id(p) for p in (api.latest_caches(caches, self._cache_formats())
                                     or api.latest_caches(caches)))
        items = [p for p in items if p.get("kind") != "cache" or id(p) in latest]
        found = []
        for kind, label in SHOT_ITEM_TYPES:
            of_kind = [p for p in items if p.get("kind") == kind]
            if of_kind:
                found.append((label, kind, [(self._item_label(p, len(of_kind)), self._key(p))
                                            for p in of_kind]))
        return found

    @staticmethod
    def _item_label(p, count):
        if p.get("kind") == "cache":
            return p.get("label") or p["asset"]
        if p.get("kind") == "lights":
            return "lights"
        return "camera" if count == 1 else p["asset"]

    def _shot_entry(self, film, key, from_shot=None):
        """The published entry for a list key that's a shot's camera or
        cache, or None. from_shot: (seq, shot) if known."""
        h_root = self._get_roots()[0]
        if not from_shot and key.split("/")[0] in (api.CAMERA_TYPE, api.LIGHTS_TYPE):
            name = key.split("/")[1]
            seq = next((q for q, s in api.list_shots(h_root, film) if s == name), None)
            from_shot = (seq, name) if seq else None
        if not from_shot:
            return None
        return next((p for p in self._shot_items_for(film, from_shot[0], from_shot[1], None)
                     if self._key(p) == key), None)

    def _add_other_shot_rows(self, manifest):
        """Rows for other shots' cameras and caches in the open scene (the
        shot's manifest says from which shot)."""
        have = set(self._key(r) for r in self._rows)
        shot_dir = self._shot_dir()
        for key in sorted(manifest):
            if key in have:
                continue
            if (key.startswith(api.CAMERA_TYPE + "/") and self._target_shot
                    and key.split("/")[1] == self._target_shot[2]):
                continue        # the shot's own camera
            from_shot = (manifest.get(key) or {}).get("from_shot")
            p = self._shot_entry(self._film(), key, from_shot)
            if p and api.scene_version(shot_dir, p) is not None:
                self._rows.append(self._row(p, p["latest"]))
                have.add(key)

    def _published_in(self, film):
        if film == self._published_film:
            return self._published
        if film not in self._other_films:
            self._other_films[film] = api.list_buildable(self._get_roots()[0], film)
        return self._other_films[film]

    def _load_shot(self, *args):
        """Re-read the H drive and start the list: in a scene saved in a
        shot, with its department's list and whatever is already there; in
        an asset, with what's there; in an untitled scene, empty."""
        h_root, scratch_root = self._get_roots()
        list_film = self._published_film if self._rows else None
        self._published, self._published_film, self._rows, self._removed = [], None, [], set()
        self._other_films, self._shot_keys, self._keys_src = {}, {}, None
        self._shot_items, self._dept_lists = {}, {}
        self._render_table()
        try:
            pub.check_roots(pub.resolve_root(h_root), pub.resolve_root(scratch_root))
            # No tool works unless you're signed in to ShotGrid (user
            # 2026-12-07: Build worked for someone ShotGrid didn't know).
            # ShotGrid is asked once per window; after that the saved sign-in.
            if getattr(self, "_signed_in_checked", False):
                pub.signed_in()
            else:
                pub.check_signed_in()
                self._signed_in_checked = True
        except pub.PublishError as e:
            self.target_lbl.setText("")
            self.status.show_message(str(e), ok=False)
            # Refuse with the fix (2026-12-09): once per window.
            if isinstance(e, pub.NotSignedIn) and not getattr(self, "_offered_sign_in", False):
                self._offered_sign_in = True
                pub.offer_sign_in(self, e)
            return
        target = self._target_shot or self._target_asset
        if not target:
            film = list_film or self.picker.film()     # a refresh keeps the list's film
            if film:
                self._published = api.list_buildable(h_root, film)
                self._published_film = film
            self.picker.refill()
            self.target_lbl.setText(
                "<b>Untitled scene</b>: the list starts empty." if not self._scene else
                "<b>%s</b> isn't saved in a shot or asset folder." % os.path.basename(self._scene))
            self.status.show_message(
                "Add what you need with +, or a department's list for a shot with Load list. Build "
                "asks where to save the scene first: the shot or asset you save it in is "
                "the one built.", ok=True)
            return
        film, group, name = target
        self.target_lbl.setText("Building into %s <b>%s</b> (%s), in %s" % (
            "shot" if self._target_shot else "asset", name, film,
            os.path.basename(self._scene)))
        self._published = api.list_buildable(h_root, film)
        self._published_film = film
        if self._target_shot:
            # The shot's own camera, if one has been published (spec
            # "Cameras"), and its Final animation caches (one per item).
            self._published += api.list_shot_cameras(h_root, film, group, name)
            self._published += api.list_shot_caches(h_root, film, group, name)
            self._published += api.list_shot_lights(h_root, film, group, name)
        self.picker.refill()

        shot_dir = self._shot_dir()
        manifest = api.read_manifest(shot_dir) if shot_dir else {}
        # The list (spec §4o): what the open scene already has, the shot's
        # own camera, and in a shot the list of the department the scene is
        # saved under: that department's newest publish of the shot.
        # Nothing from any other department's (Add to list, Load list). New
        # rows start at the latest versions (user, 2026-10-19); rows in the
        # scene at the version it has.
        self._rows = []
        for p in self._published:
            if p.get("kind") == "cache":
                continue        # see _add_shot_caches
            if p.get("kind") == "camera" or (
                    shot_dir and api.scene_version(shot_dir, p) is not None):
                self._rows.append(self._row(p, p["latest"]))
        self._add_other_shot_rows(manifest)
        missing = []
        dept = api.DEPT_LABELS.get(self._department, self._department)
        if self._target_shot:
            contents = self._dept_list(film, group, name, self._department)
            if contents:
                rows, missing = self._list_rows(film, group, name, contents)
                self._rows += rows
                list_line = "%s list: <b>%s</b> (%s's newest publish of the shot)" % (
                    dept, os.path.splitext(contents.get("published") or "")[0], dept)
            elif self._department:
                list_line = ("%s list: empty. %s hasn't published %s yet: pick another "
                             "department in Add to list for its list or items." % (
                                 dept, dept, name))
            else:
                list_line = ("No department list: this scene isn't saved in a department's "
                             "folder (scenes\\&lt;department&gt;\\&lt;login&gt;\\).")
            self.target_lbl.setText(self.target_lbl.text() + "<br>" + list_line)
        self._add_shot_caches()
        self._render_table()
        if not self._published:
            self.status.show_message("Nothing has been published for %s yet." % film, ok=False)
        elif missing:
            self.status.show_message("On the %s list but not on the H drive any more: %s"
                                     % (dept, ", ".join(missing)), ok=False)
        else:
            self.status.show_message("")

    def _add_shot_caches(self):
        """The shot's own caches in the open scene join the list (ticked when
        out of date). In an Animation (or FX) scene its own newest caches also join
        unticked, to compare: they're Animation's own publishes. Any other
        department takes them from Animation's list (Load list) or with
        Type and Item (spec §4o: only what that department published)."""
        have = set(self._key(r) for r in self._rows) | self._removed
        latest = set(self._key(p) for p in api.latest_caches(
            [p for p in self._published if p.get("kind") == "cache" and not p.get("from_shot")],
            self._cache_formats()))
        for p in self._published:
            if p.get("kind") != "cache" or self._key(p) in have:
                continue
            row = self._row(p, p["latest"])
            if row.get("in_scene") is None:
                # Not built yet: only the newest caches, to compare (user,
                # 2026-11-30); what the scene has is always listed.
                if (self._key(p) not in latest
                        or p.get("department", "anim") != self._department):
                    continue
                row["checked"] = False
            self._rows.append(row)

    def _row(self, p, chosen, usd=False):
        """A list row. 'in_scene' is what the open scene already has (see
        api.scene_version); such a row starts at that version and is only
        built if the student picks another one ('start' remembers it).
        usd: the department's list loads it as a USD stage (spec §4o)."""
        shot_dir = self._shot_dir()
        in_scene = api.scene_version(shot_dir, p) if shot_dir else None
        if in_scene in p["versions"]:
            chosen = in_scene
        row = dict(p, chosen=chosen, start=chosen, in_scene=in_scene)
        # USD (spec §4h): what the scene has; for an asset new to the scene,
        # what the department's list (or this shot's last build) loaded it as.
        if in_scene is not None:
            usd = bool(api.stage_of(p))
        else:
            entry = api.read_manifest(shot_dir).get(self._key(p)) if shot_dir else None
            usd = usd or bool(entry and entry.get("usd"))
        usd = usd and api.has_usd(p, chosen)
        row.update(usd_chosen=usd, usd_start=usd if in_scene is not None else False)
        # Keys: an asset already in the scene starts at the keys Build put
        # on it, or "keep" if Build didn't (keyed by hand: never wiped
        # unasked). A new one starts at this shot's latest keys.
        if p.get("kind") in SHOT_ITEMS or not self._target_shot:
            keys = None         # keys come from shots
        elif in_scene is not None:
            keys = api.keys_in_scene(p) or api.KEEP_KEYS
        else:
            mine = self._keys_for(row, self._target_shot)
            keys = api.sorted_keys(mine)[0] if mine else api.NO_KEYS
        row.update(keys_chosen=keys, keys_start=keys)
        row["checked"] = not self._left_as_is(row, shot_dir)
        return row

    # -- keys -------------------------------------------------------------

    def _keys_source(self):
        """The shot the Keys dropdowns list: the scene's own, for rolling
        back to an older animation (user, 2026-11-27: no Keys from; another
        shot's animation comes in with Add to list)."""
        return self._target_shot

    def _keys_for(self, p, shot):
        """{keys id: info} published in shot for this row's asset."""
        if not shot or p.get("kind") in SHOT_ITEMS:
            return {}
        if shot not in self._shot_keys:
            h_root = self._get_roots()[0]
            self._shot_keys[shot] = (api.list_shot_keys(h_root, *shot)
                                     if h_root and pub.hfs.isdir(h_root) else {})
        return self._shot_keys[shot].get(self._key(p), {})

    def _keys_info(self, p, kid):
        """info for a keys id, from whichever shot it was published in."""
        if kid in (None, api.KEEP_KEYS, api.NO_KEYS) or not self._target_shot:
            return None
        shot = api.parse_keys_id(kid)[0]
        seq = next((s for s, sh in api.list_shots(self._get_roots()[0], self._target_shot[0])
                    if sh == shot), None) if shot != self._target_shot[2] else self._target_shot[1]
        return self._keys_for(p, (self._target_shot[0], seq, shot)).get(kid) if seq else None

    def _on_keys_changed(self, p, kid):
        """Picking other keys ticks the row; picking back what the scene has
        unticks it again."""
        p["keys_chosen"] = kid
        self._on_version_changed(p, p.get("chosen", p["latest"]))

    def _keys_cell(self, row, p):
        """The Keys dropdown: the scene's shot's publishes for this asset,
        newest first, plus the current choice and what the scene has, Keep,
        and None."""
        self.table.removeCellWidget(row, COL_KEYS)
        if p.get("keys_chosen") is None or p.get("usd_chosen"):
            # A USD stage takes no keys (spec §4h).
            self.table.setItem(row, COL_KEYS, _cell("-"))
            return
        listed = self._keys_for(p, self._keys_src)
        kids = api.sorted_keys(listed)
        for kid in (p["keys_chosen"], p["keys_start"]):
            if kid not in kids and kid not in (api.KEEP_KEYS, api.NO_KEYS):
                kids.append(kid)
        if p.get("in_scene") is not None and api.KEEP_KEYS in (p["keys_chosen"],
                                                               p["keys_start"]):
            kids.append(api.KEEP_KEYS)
        if not kids:
            self.table.setItem(row, COL_KEYS, _cell("-"))
            return
        kids.append(api.NO_KEYS)
        latest = api.sorted_keys(listed)[0] if listed else None
        combo = QtWidgets.QComboBox()
        for kid in kids:
            combo.addItem(api.keys_label(kid, this_shot=self._target_shot[2],
                                         latest=latest), kid)
        combo.setCurrentIndex(max(combo.findData(p["keys_chosen"]), 0))
        combo.setToolTip("Keys from this shot's Layout or Animation publishes, newest "
                         "first: pick an older one to roll back. Build replaces this "
                         "asset's keys with them. For another shot's animation, add "
                         "that shot's items with Add to list.")
        combo.currentIndexChanged.connect(
            lambda i, c=combo, r=p: self._on_keys_changed(r, c.currentData()))
        self.table.setCellWidget(row, COL_KEYS, combo)

    def _left_as_is(self, p, shot_dir):
        """True if a row starts unticked: already in the scene and its
        version and keys not changed in the list. A rig whose file in the
        shot is missing or out of date starts ticked, since building is the fix."""
        if (p.get("in_scene") is None or p.get("chosen") != p.get("start")
                or p.get("keys_chosen") != p.get("keys_start")
                or bool(p.get("usd_chosen")) != bool(p.get("usd_start"))):
            return False
        entry = api.read_manifest(shot_dir).get(api.manifest_key(
            p["asset_type"], p["asset"], p["code"]))
        return api.link_state(shot_dir, entry) not in (api.MISSING, api.STALE)

    def _on_refresh_clicked(self):
        pub.hfs.look_again()        # Google Drive: ask again for new publishes
        # A scene opened from another drive since the tool opened: follow it.
        window = self.window()
        moved = window.follow_open_scene() if hasattr(window, "follow_open_scene") else None
        if moved:
            self.refresh()
            self.status.show_message("Scratch drive set to %s, where the open scene is."
                                     % moved)
            return
        self._refresh_list()

    def _refresh_list(self):
        """Re-read the H drive without losing the list: rows added but not
        built yet stay, and version choices and ticks stay where they
        still exist."""
        kept = [(self._key(r), r.get("chosen"), r["checked"], r.get("keys_chosen"),
                 r.get("from_shot"), r) for r in self._rows]
        usd_kept = dict((self._key(r), bool(r.get("usd_chosen"))) for r in self._rows)
        picked = (self.picker.film(), self.picker.department(), self.picker.group(),
                  self.picker.name())
        picked_item = (self.picker.item_type(), self.picker.item())
        removed = self._removed
        self._renamed = set()       # keys of rows that carried over under the shot's own name
        self._load_shot()
        if not self._published:
            return
        # Taken off the list stays off on a refresh (until the shot changes).
        self._removed = removed
        self._rows = [r for r in self._rows if self._key(r) not in removed]
        by_key = dict((self._key(p), p) for p in self._published)
        in_list = dict((self._key(r), r) for r in self._rows)
        for key, chosen, checked, keys, from_shot, old in kept:
            own = self._own_shot_twin(old, from_shot) if key not in by_key else None
            if own is not None:
                # Added from a shot before the scene was saved in that same
                # shot (Build on an untitled scene saves it first): it's the
                # shot's own camera or cache now, under its own name
                # (2026-11-30: the list was wiped down to the camera).
                usd_kept[self._key(own)] = usd_kept.get(key, False)
                key = self._key(own)
                by_key[key] = own
                self._renamed.add(key)
            if key not in by_key and from_shot and key not in in_list:
                # Another shot's camera or cache added but not built yet.
                fresh = [p for p in self._shot_items_for(self._film(), from_shot[0],
                                                         from_shot[1], None)
                         if self._key(p) == key]
                if fresh:
                    by_key[key] = fresh[0]
            if key not in by_key:
                continue
            row = in_list.get(key)
            if row is None:
                row = self._row(by_key[key], by_key[key]["latest"])
                self._rows.append(row)
            if chosen in row["versions"]:
                row["chosen"] = chosen
            if keys is not None and row.get("keys_chosen") is not None:
                row["keys_chosen"] = keys
            row["usd_chosen"] = usd_kept.get(key, False) and api.has_usd(row, row["chosen"])
            row["checked"] = checked
        self.picker.set_current(*picked)
        self.picker.refill_shot_items(*picked_item)
        self._render_table()
        manifest = api.read_manifest(self._shot_dir()) if self._shot_dir() else {}
        newer = [r["asset"] for r in self._rows
                 if api.newer_available(r, manifest.get(self._key(r)))]
        self.status.show_message(
            "Refreshed. Newer versions available for: %s" % ", ".join(newer)
            if newer else "Refreshed. Everything in this %s is on its latest version."
            % ("shot" if self._target_shot else "asset"))

    def _own_shot_twin(self, row, from_shot):
        """The open shot's own published entry for a row that was added from
        that same shot as 'another shot' (before the scene was saved in
        it): same kind, item and format. None otherwise."""
        if not (from_shot and self._target_shot
                and tuple(from_shot[:2]) == tuple(self._target_shot[1:])):
            return None
        for p in self._published:
            if p.get("from_shot") or p.get("kind") != row.get("kind"):
                continue
            if row.get("kind") == "camera" or (p.get("item") == row.get("item")
                                              and p.get("format") == row.get("format")):
                return p
        return None

    @staticmethod
    def _key(p):
        return api.manifest_key(p["asset_type"], p["asset"], p["code"])

    def _render_table(self):
        shot_dir = self._shot_dir()
        manifest = api.read_manifest(shot_dir) if shot_dir else {}
        self._keys_src = self._keys_source()
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._rows))
        for row, p in enumerate(self._rows):
            self.table.setItem(row, 0, _check_cell(p["asset"], p["checked"]))
            self.table.setItem(row, 1, _cell(p["asset_type"]))
            self.table.setItem(row, 2, _cell(api.DEPT_LABELS.get(p["code"], p["code"])))
            combo = QtWidgets.QComboBox()
            for vid in api.sorted_versions(p):      # newest first, everyone's
                combo.addItem(api.version_label(p, vid), vid)
            combo.setCurrentIndex(max(combo.findData(p.get("chosen", p["latest"])), 0))
            combo.currentIndexChanged.connect(
                lambda i, c=combo, r=p: self._on_version_changed(r, c.currentData()))
            self.table.setCellWidget(row, COL_VERSION, combo)
            self._usd_cell(row, p)
            self._keys_cell(row, p)

            entry = manifest.get(self._key(p))
            if not entry:
                self.table.setItem(row, COL_IN, _cell("-"))
                self.table.setItem(row, COL_STATUS, _cell("Ready to build", "#9fc5ff"))
            else:
                current = api.entry_version_id(entry)
                text = (api.version_label(p, current, mark_latest=False)
                        if current in p["versions"] else "v%03d (old)" % entry["version"])
                if p.get("in_scene") is not None and p.get("usd_start"):
                    text += ", USD"
                elif p.get("in_scene") is not None and p.get("keys_start") not in (
                        None, api.KEEP_KEYS):
                    text += ", keys %s" % api.keys_label(p["keys_start"],
                                                         this_shot=self._target_shot[2])
                self.table.setItem(row, COL_IN, _cell(text))
                state = api.link_state(shot_dir, entry)    # rigs only (spec §4a)
                if p.get("in_scene") is None:
                    self.table.setItem(row, COL_STATUS, _cell("Not in this scene: Build adds it",
                                                     "#9fc5ff"))
                elif state in (api.MISSING, api.STALE):
                    self.table.setItem(row, COL_STATUS, _cell(
                        "Rig file %s in this shot: Build to fix"
                        % ("missing" if state == api.MISSING else "out of date"), "#e0a060"))
                elif api.newer_available(p, entry):
                    self.table.setItem(row, COL_STATUS, _cell(
                        "%s available" % api.version_label(p, p["latest"], mark_latest=False),
                        "#e0a060"))
                else:
                    self.table.setItem(row, COL_STATUS, _cell(
                        "Up to date" + (" (full copy, not linked)" if state == api.COPY else ""),
                        "#7fbf7f"))
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        self._fill_filter()

    def _usd_cell(self, row, p):
        """The USD tick (spec §4h): only for models and environments, and
        only enabled when the chosen version was published with USD."""
        if not api.can_load_usd(p):
            self.table.setItem(row, COL_USD, _cell("-"))
            return
        item = _cell("")
        available = api.has_usd(p, p.get("chosen", p["latest"]))
        flags = QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsUserCheckable
        item.setFlags(flags | QtCore.Qt.ItemIsEnabled if available else flags)
        item.setCheckState(QtCore.Qt.Checked if p.get("usd_chosen") else QtCore.Qt.Unchecked)
        item.setToolTip(
            "Load this version as a USD stage instead of a Maya reference: much lighter "
            "for big environments, but it can't be edited inside or take keys."
            if available else
            "This version was published without USD. Publish it with USD ticked to "
            "load it as USD.")
        self.table.setItem(row, COL_USD, item)

    def _on_item_changed(self, item):
        """A row's tick: only ticked rows are built. The USD tick switches
        the row between Maya reference and USD stage."""
        if item.row() >= len(self._rows):
            return
        p = self._rows[item.row()]
        if item.column() == COL_NAME:
            p["checked"] = item.checkState() == QtCore.Qt.Checked
        elif item.column() == COL_USD and api.can_load_usd(p):
            p["usd_chosen"] = item.checkState() == QtCore.Qt.Checked
            self.table.blockSignals(True)
            self._keys_cell(item.row(), p)
            self.table.blockSignals(False)
            self._on_version_changed(p, p.get("chosen", p["latest"]))

    def _on_version_changed(self, p, vid):
        """Picking another version ticks the row; picking back the one the
        scene has unticks it again. A version without USD can't load as USD."""
        p["chosen"] = vid
        dropped = bool(p.get("usd_chosen") and not api.has_usd(p, vid))
        if dropped:
            p["usd_chosen"] = False
        p["checked"] = not self._left_as_is(p, self._shot_dir())
        rows = [i for i, r in enumerate(self._rows) if r is p]
        if rows:
            item = self.table.item(rows[0], COL_NAME)
            self.table.blockSignals(True)
            item.setCheckState(QtCore.Qt.Checked if p["checked"] else QtCore.Qt.Unchecked)
            self._usd_cell(rows[0], p)
            if dropped:     # the Keys menu comes back (never rebuilt from its own signal)
                self._keys_cell(rows[0], p)
            self.table.blockSignals(False)

    def _fill_filter(self):
        """The Show menu: All, plus each department in the list. Keeps the
        current choice while that department is still in the list."""
        current = self.filter_combo.currentData()
        codes = []
        for p in self._rows:
            if p["code"] not in codes:
                codes.append(p["code"])
        order = [c for _, c in api.DEPARTMENTS] + [api.CAMERA_CODE, api.CACHE_CODE]
        codes.sort(key=lambda c: order.index(c) if c in order else len(order))
        self.filter_combo.blockSignals(True)
        self.filter_combo.clear()
        self.filter_combo.addItem("All departments", None)
        for code in codes:
            self.filter_combo.addItem(api.DEPT_LABELS.get(code, code), code)
        self.filter_combo.setCurrentIndex(max(self.filter_combo.findData(current), 0))
        self.filter_combo.blockSignals(False)
        self._apply_filter()

    def _apply_filter(self, *args):
        code = self.filter_combo.currentData()
        for row, p in enumerate(self._rows):
            self.table.setRowHidden(row, bool(code) and p["code"] != code)

    # -- list -------------------------------------------------------------

    def _same_film(self, film):
        """True if film can join the list: the scene's shot's or asset's
        film, or (an untitled scene) the list's, which an empty list takes
        from the picker. Otherwise says why and returns False."""
        target = self._target_shot or self._target_asset
        if target and film != target[0]:
            self.status.show_message("This %s is in %s: pick from %s's assets."
                                     % ("shot" if self._target_shot else "asset",
                                        target[0], target[0]), ok=False)
            return False
        if not target and film != self._published_film:
            if self._rows:
                self.status.show_message("The list is %s's: one film at a time."
                                         % self._published_film, ok=False)
                return False
            self._published = api.list_buildable(self._get_roots()[0], film)
            self._published_film = film
        return True

    def _add_asset(self):
        """+ : add the publish Add to list points at to the list, ticked."""
        film, code = self.picker.film(), self.picker.department()
        group, name = self.picker.group(), self.picker.name()
        if not (film and code) or not self._same_film(film):
            return
        if self.picker.kind() == picker.SHOT:
            return self._add_shot_item(film, group, name, code, self.picker.item())
        match = [p for p in self._published
                 if p.get("kind") not in SHOT_ITEMS
                 and (p["asset_type"], p["asset"], p["code"]) == (group, name, code)]
        if not match:
            self.status.show_message("Nothing has been published for %s %s yet."
                                     % (name or "this", api.DEPT_LABELS.get(code, code)),
                                     ok=False)
            return
        p = match[0]
        if any(self._key(r) == self._key(p) for r in self._rows):
            self.status.show_message("%s %s is already in the list."
                                     % (name, api.DEPT_LABELS.get(code, code)), ok=False)
            return
        self._removed.discard(self._key(p))
        self._rows.append(self._row(p, p["latest"]))
        if self.filter_combo.currentData() not in (None, code):
            self.filter_combo.setCurrentIndex(0)    # don't add it out of sight
        self._render_table()

    def _add_shot_item(self, film, seq, shot, code, key):
        """+ on Add to list's Shot side: the camera or cache picked in Type
        and Item (user, 2026-11-25), one row, ticked."""
        items = self._shot_items_for(film, seq, shot, code) if seq and shot else []
        if not items:
            self.status.show_message("%s has nothing published by %s to build."
                                     % (shot or "This shot", api.DEPT_LABELS.get(code, code)),
                                     ok=False)
            return
        match = [p for p in items if self._key(p) == key]
        if not match:
            self.status.show_message("Pick what to add from %s in Type and Item." % shot,
                                     ok=False)
            return
        p = match[0]
        name = self._item_label(p, 1)
        if any(self._key(r) == key for r in self._rows):
            self.status.show_message("%s from %s is already in the list." % (name, shot),
                                     ok=False)
            return
        self._removed.discard(key)
        row = self._row(p, p["latest"])
        row["checked"] = True
        self._rows.append(row)
        if self.filter_combo.currentIndex() != 0:
            self.filter_combo.setCurrentIndex(0)    # don't add it out of sight
        self._render_table()
        self.status.show_message("Added %s from %s. Build to bring it in." % (name, shot))

    def _remove_rows(self):
        """Take the selected rows off the list (user, 2026-10-21: list only).
        The open scene and the shot's record aren't touched, so Build Shot
        simply leaves those assets alone."""
        rows = sorted(set(i.row() for i in self.table.selectedIndexes()
                          if not self.table.isRowHidden(i.row())), reverse=True)
        if not rows:
            self.status.show_message("Click the rows to remove first (on their name, "
                                     "not the Version menu).", ok=False)
            return
        gone = []
        for r in rows:
            self._removed.add(self._key(self._rows[r]))
            gone.insert(0, "%s %s" % (self._rows[r]["asset"], api.DEPT_LABELS.get(
                self._rows[r]["code"], self._rows[r]["code"])))
            del self._rows[r]
        self._render_table()
        self.status.show_message("Taken off the list: %s\n(Anything already in your "
                                 "scene stays there.)" % ", ".join(gone))

    def _load_list(self):
        """Load list: the department and shot picked in Add to list give
        that department's list (its newest publish of the shot, spec §4o),
        which joins this one the way + adds a row, taken the way the open
        scene's department takes it (see _list_rows). Rows already here
        stay as they are."""
        film, kind, code = self.picker.film(), self.picker.kind(), self.picker.department()
        seq, shot = self.picker.group(), self.picker.name()
        label = api.DEPT_LABELS.get(code, code)
        if kind == picker.SHOT and film and code and not shot:
            self.status.show_message("%s hasn't published a shot in %s yet, so it has no "
                                     "lists." % (label, film), ok=False)
            return
        if kind != picker.SHOT or not (film and code and seq and shot):
            self.status.show_message("Pick Shot, a department and a shot in Add to list "
                                     "first: Load list adds that department's list for "
                                     "the shot.", ok=False)
            return
        if not self._same_film(film):
            return
        contents = self._dept_list(film, seq, shot, code)
        if not contents and code == api.LIGHTING_CODE:
            # A Lighting publish is the shot's lights, not a list (2026-12-09).
            self.status.show_message("Lighting publishes lights, not a list: pick Type "
                                     "Lights and press + to add %s's." % shot, ok=False)
            return
        if not contents:
            self.status.show_message("%s hasn't published %s, so it has no list for it."
                                     % (label, shot), ok=False)
            return
        rows, missing = self._list_rows(film, seq, shot, contents)
        for row in rows:
            self._removed.discard(self._key(row))
        self._rows += rows
        if self.filter_combo.currentIndex() != 0:
            self.filter_combo.setCurrentIndex(0)
        self._render_table()
        published = os.path.splitext(contents.get("published") or "")[0]
        text = ("Added from %s's %s list (%s): %s." % (
            shot, label, published, ", ".join(r["asset"] for r in rows)) if rows
            else "Everything on %s's %s list is already here." % (shot, label))
        if missing:
            text += "\nNot on the H drive any more: %s" % ", ".join(missing)
        self.status.show_message(text, ok=not missing)

    # -- actions ----------------------------------------------------------

    def _ask_save_path(self):
        """Maya's Save As dialog, starting in the Maya project's scenes
        folder. Returns the path picked, or None."""
        start = cmds.workspace(query=True, rootDirectory=True) or ""
        if os.path.isdir(os.path.join(start, "scenes")):
            start = os.path.join(start, "scenes")
        picked = cmds.fileDialog2(fileFilter="Maya ASCII (*.ma);;Maya Binary (*.mb)",
                                  dialogStyle=2, fileMode=0, startingDirectory=start,
                                  caption="Save the scene: the shot or asset you save it "
                                          "in is the one Build builds")
        return picked[0] if picked else None

    def _save_first(self):
        """An untitled scene (or one saved outside the pipe's folders) is
        saved before building (user, 2026-11-27): the student picks where,
        and that shot or asset is the one built. The list keeps what was
        added, and the department's list for the shot (spec §4o) joins it.
        Returns True if the scene is now in a shot or asset and the build
        can go on at once (nothing new joined the list)."""
        path = self._ask_save_path()
        if not path:
            self.status.show_message("Nothing built: the scene wasn't saved.", ok=False)
            return False
        place = pub.pipe_place(path)
        if not place:
            self.status.show_message(
                "Nothing built: %s isn't in a shot or asset folder. Save it in the shot's "
                "(or asset's) scenes\\<department>\\<login> folder." % path, ok=False)
            return False
        if self._rows and place["film"] != self._film():
            self.status.show_message(
                "Nothing built: the list is %s's, but %s is in %s." % (
                    self._film(), os.path.basename(path), place["film"]), ok=False)
            return False
        cmds.file(rename=path)
        cmds.file(save=True, type="mayaBinary" if path.lower().endswith(".mb")
                  else "mayaAscii")
        before = set(self._key(r) for r in self._rows)
        self._read_target()
        self._refresh_list()
        renamed = getattr(self, "_renamed", set())
        joined = [r["asset"] for r in self._rows
                  if self._key(r) not in before and self._key(r) not in renamed
                  and r["checked"]]
        if joined:
            self.status.show_message(
                "Saved as %s. %s's %s list joined yours (%s): check the ticks, then "
                "Build again." % (os.path.basename(path), place["name"],
                                  api.DEPT_LABELS.get(self._department, self._department),
                                  ", ".join(joined)))
            return False
        return True

    def _build_shot(self):
        if not (self._target_shot or self._target_asset):
            if not any(p["checked"] for p in self._rows):
                self.status.show_message("Nothing ticked to build: add what you need with + "
                                         "or Load list first.", ok=False)
                return
            if not self._save_first():
                return
        shot_dir = self._shot_dir()
        if not shot_dir:
            self.status.show_message("Set the scratch drive first.", ok=False)
            return
        if not any(p["checked"] for p in self._rows):
            self.status.show_message("Nothing ticked to build.", ok=False)
            return

        # Switching an asset between a Maya reference and a USD stage removes
        # the other one (spec §4h): ask first.
        switching = [p for p in self._rows if p["checked"] and p.get("in_scene") is not None
                     and bool(p.get("usd_chosen")) != bool(p.get("usd_start"))]
        if switching:
            text = "\n\n".join(api.switch_message(p, to_usd=bool(p.get("usd_chosen")))
                               for p in switching)
            answer = QtWidgets.QMessageBox.question(
                self, "Build", text + "\n\nSwitch %s?" % ", ".join(p["asset"] for p in switching),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel,
                QtWidgets.QMessageBox.Cancel)
            if answer != QtWidgets.QMessageBox.Yes:
                self.status.show_message("Nothing built.", ok=False)
                return

        # Build never touches the Maya project (spec §4n): references go
        # through $PIPE_SCRATCH, so they resolve whatever it is.
        lines, warnings, replaced, changed_rigs = [], [], [], []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            for p in self._rows:
                if not p["checked"]:
                    continue
                label = "%s %s" % (p["asset"], api.DEPT_LABELS.get(p["code"], p["code"]))
                try:
                    done, warning, old = api.build_asset(shot_dir, p,
                                                         p.get("chosen", p["latest"]),
                                                         usd=bool(p.get("usd_chosen")),
                                                         replace=p in switching,
                                                         ask_extra=self._ask_extra_lights)
                except Exception as e:
                    warnings.append("%s: %s" % (label, e))
                    continue
                p["usd_start"] = bool(p.get("usd_chosen"))
                # Keys go on after the asset: when they were changed, or with
                # an asset new to the scene (then None means nothing to do).
                # A USD stage takes none.
                keys = None if p.get("usd_chosen") else p.get("keys_chosen")
                if keys not in (None, api.KEEP_KEYS) and (
                        keys != p.get("keys_start")
                        or (p.get("in_scene") is None and keys != api.NO_KEYS)):
                    try:
                        keys_done, keys_warning = api.build_keys(
                            shot_dir, p, keys, self._keys_info(p, keys))
                        done += keys_done
                        if keys_warning:
                            warnings.append("%s: %s" % (label, keys_warning))
                        p["keys_start"] = keys
                    except Exception as e:
                        warnings.append("%s: keys not put on: %s" % (label, e))
                p["in_scene"] = p["start"] = p.get("chosen", p["latest"])
                p["checked"] = False        # built: nothing left to do for it
                lines.append("%s: %s" % (label, ", ".join(done)))
                if warning:
                    warnings.append("%s: %s" % (label, warning))
                if old:
                    replaced.append(old)
                    if p["code"] in api.LINKED_CODES and self._target_shot:
                        changed_rigs.append(p)      # other shots follow (spec §4a)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._render_table()
        text = "\n".join(lines)
        if warnings:
            text += "\n\n" + "\n".join(warnings)
        self.status.show_message(text, ok=not warnings)
        replaced += self._offer_other_shots(changed_rigs, shot_dir)
        self._offer_removal(replaced, shot_dir)

    def _ask_extra_lights(self, extras, label):
        """Lights in the scene that a lighting publish doesn't have: the
        Render Presets tool's question (user 2026-12-09: Build gives "the
        same result as using the lighting presets tool locally"). "remove",
        "keep" or None (cancel)."""
        shown = ", ".join(extras[:8]) + (" and %d more" % (len(extras) - 8)
                                         if len(extras) > 8 else "")
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Question)
        box.setWindowTitle("Build lighting")
        box.setText("This shot has %d light(s) that aren't in %s:\n%s\n\nRemove them, so "
                    "the shot's lights match the publish, or keep them as well?"
                    % (len(extras), label, shown))
        remove = box.addButton("Remove them", QtWidgets.QMessageBox.DestructiveRole)
        keep = box.addButton("Keep them", QtWidgets.QMessageBox.AcceptRole)
        box.addButton(QtWidgets.QMessageBox.Cancel)
        box.setDefaultButton(keep)
        box.exec()
        clicked = box.clickedButton()
        return "remove" if clicked is remove else "keep" if clicked is keep else None

    def _offer_other_shots(self, changed_rigs, shot_dir):
        """After a rig update or rollback: every shot follows by default
        (spec §4a), so ask whether the student's other shots should switch
        too. Their scenes load it the next time they're opened. Returns the
        versions those shots no longer use."""
        replaced = []
        for p in changed_rigs:
            vid = p.get("chosen", p["latest"])
            others = api.other_shots_using(shot_dir, p, vid)
            if not others:
                continue
            label = "%s %s" % (p["asset"], api.DEPT_LABELS.get(p["code"], p["code"]))
            box = QtWidgets.QMessageBox(self)
            box.setIcon(QtWidgets.QMessageBox.Question)
            box.setWindowTitle("Other shots")
            box.setText("Switch %s to %s in your other shots too?\n\n%s\n\n"
                        "They load it the next time you open them. Choose 'Only this "
                        "shot' to leave them as they are (e.g. when rolling back one shot)."
                        % (label, api.version_label(p, vid, mark_latest=False),
                           "\n".join("  " + os.path.basename(o) for o in others)))
            every = box.addButton("Every shot", QtWidgets.QMessageBox.AcceptRole)
            box.addButton("Only this shot", QtWidgets.QMessageBox.RejectRole)
            box.setDefaultButton(every)
            box.exec()
            if box.clickedButton() != every:
                continue
            try:
                updated, old = api.update_shots(others, p, vid)
            except Exception as e:
                self.status.show_message(self.status._text + "\n\n%s: other shots not "
                                         "updated: %s" % (label, e), ok=False)
                continue
            replaced += old
            self.status.show_message(self.status._text + "\n\n%s also switched in: %s"
                                     % (label, ", ".join(updated)), ok=True)
        return replaced

    def _offer_removal(self, replaced, shot_dir):
        """After an update: versions no shot uses any more can go to the
        Recycle Bin, but only if the student says so (spec "Clearing old
        versions")."""
        unused = api.unused_versions(replaced, api.maya_dir_of_shot(shot_dir))
        if not unused:
            return
        names = "\n".join("  " + os.path.basename(p) for p in unused)
        answer = QtWidgets.QMessageBox.question(
            self, "Old versions",
            "No longer used by any of your shots:\n\n%s\n\nRemove them from your "
            "scratch drive? They go to the Recycle Bin, and can always be pulled "
            "again from the H drive." % names)
        if answer != QtWidgets.QMessageBox.Yes:
            return
        # Each version's textures go with it.
        unused = [f for path in unused for f in api.version_files(path)]
        if api.send_to_recycle_bin(unused):
            self.status.show_message(self.status._text + "\n\nRemoved %d old version(s)."
                                     % len(unused), ok=True)
        else:
            self.status.show_message(self.status._text + "\n\nCouldn't remove some old "
                                     "versions (open in another program?).", ok=False)

    def _repair(self):
        h_root, _ = self._get_roots()
        if not h_root or not pub.hfs.isdir(h_root):
            self.status.show_message("Set the H drive first.", ok=False)
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            fixed, not_fixed = api.repair_scene(h_root)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not fixed and not not_fixed:
            self.status.show_message("Repair: nothing missing in this scene.")
            return
        self.status.show_message("Repair:\n" + "\n".join(fixed + not_fixed), ok=not not_fixed)


# ---------------------------------------------------------------------------
# My Scratch tab
# ---------------------------------------------------------------------------

class ScratchTab(QtWidgets.QWidget):

    def __init__(self, get_roots, get_film, parent=None):
        super(ScratchTab, self).__init__(parent)
        self._get_roots = get_roots
        self._get_film = get_film
        self._items = []

        intro = QtWidgets.QLabel(
            "Everything on your scratch drive that holds files. Removing sends "
            "the files to the Recycle Bin; folders are kept.")
        intro.setWordWrap(True)
        self.table = _table(["Item", "Kind", "Size", "Latest publish", "Status"])
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.total_lbl = QtWidgets.QLabel()

        refresh_btn = QtWidgets.QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        remove_btn = QtWidgets.QPushButton("Remove from Scratch...")
        remove_btn.clicked.connect(self._remove_selected)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(refresh_btn)
        buttons.addStretch(1)
        buttons.addWidget(remove_btn)

        self.status = StatusLabel()
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.total_lbl)
        layout.addLayout(buttons)
        layout.addWidget(self.status)

    def refresh(self):
        h_root, scratch_root = self._get_roots()
        film = self._get_film()
        self.table.setRowCount(0)
        self._items = []
        if not (film and scratch_root and os.path.isdir(scratch_root)):
            self.total_lbl.setText("")
            return
        self._items = api.scratch_items(scratch_root, h_root, film)
        self.table.setRowCount(len(self._items))
        for row, item in enumerate(self._items):
            text, colour = STATUS_TEXT[item["status"]]
            self.table.setItem(row, 0, _cell(item["label"]))
            self.table.setItem(row, 1, _cell(item["kind"]))
            self.table.setItem(row, 2, _cell(api.format_size(item["size"])))
            self.table.setItem(row, 3, _cell(item["latest"]))
            self.table.setItem(row, 4, _cell(text, colour))
        self.table.resizeColumnsToContents()
        total = sum(i["size"] for i in self._items)
        self.total_lbl.setText("%d item(s), %s on scratch for %s."
                               % (len(self._items), api.format_size(total), film))

    def _remove_selected(self):
        rows = sorted(set(i.row() for i in self.table.selectedIndexes()))
        if not rows:
            self.status.show_message("Pick an item to remove first.", ok=False)
            return
        item = self._items[rows[0]]
        try:
            api.removal_check(item["folder"], *self._get_roots())
        except api.BuildError as e:
            self.status.show_message(str(e), ok=False)
            return

        name = os.path.basename(item["folder"])
        summary = ("%d file(s), %s, from:\n%s\n\nThey go to the Recycle Bin, and the "
                   "folders are kept." % (len(item["files"]), api.format_size(item["size"]),
                                          item["folder"]))
        if item["status"] == api.SAFE:
            answer = QtWidgets.QMessageBox.question(
                self, "Remove from Scratch",
                "Remove '%s' from your scratch drive?\n\n%s\n\nEverything here is "
                "published or can be pulled again." % (name, summary))
            if answer != QtWidgets.QMessageBox.Yes:
                return
        else:
            # Risky: show exactly what isn't backed up, and make them type the name.
            shown = "\n".join(os.path.relpath(f, item["folder"]) for f in item["risky"][:12])
            if len(item["risky"]) > 12:
                shown += "\n... and %d more" % (len(item["risky"]) - 12)
            reason = ("These files changed after the last publish"
                      if item["status"] == api.CHANGED else
                      "These files aren't published or backed up anywhere")
            typed, ok = QtWidgets.QInputDialog.getText(
                self, "Remove from Scratch — not backed up",
                "WARNING: %s:\n\n%s\n\nRemoving '%s' moves %s\n\n"
                "Type %s to confirm:" % (reason, shown, name, summary, name))
            if not ok:
                return
            if typed.strip() != name:
                self.status.show_message("Name didn't match — nothing was removed.", ok=False)
                return

        if not self._close_scene_if_inside(item["folder"]):
            return
        if api.send_to_recycle_bin(item["files"]):
            self.status.show_message("Moved %d file(s) for '%s' to the Recycle Bin."
                                     % (len(item["files"]), name))
        else:
            self.status.show_message("Some files couldn't be moved to the Recycle Bin "
                                     "(open in another program?). Check %s." % item["folder"],
                                     ok=False)
        self.refresh()

    def _close_scene_if_inside(self, folder):
        scene = cmds.file(query=True, sceneName=True) or ""
        inside = os.path.normcase(os.path.normpath(scene)).startswith(
            os.path.normcase(os.path.normpath(folder)) + os.sep)
        if not inside:
            return True
        if cmds.file(query=True, modified=True):
            answer = QtWidgets.QMessageBox.question(
                self, "Open scene",
                "The open scene is in this folder and has unsaved changes.\n"
                "Close it WITHOUT saving and continue?")
            if answer != QtWidgets.QMessageBox.Yes:
                return False
        cmds.file(new=True, force=True)
        return True


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class BuildToolUI(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super(BuildToolUI, self).__init__(parent or _maya_main_window())
        self.setWindowTitle("Build Tool")
        self.setObjectName("buildToolUI")
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.Window)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.resize(760, 480)

        # Same drive settings as the Publish tool.
        roots = QtWidgets.QFormLayout()
        self.root_edits = {}
        for key, label, hint in (
                (pub.H_DRIVE, "H drive:", "where publishes are, e.g. H:\\  or  F:\\"),
                (pub.SCRATCH, "Scratch drive:", "where you work, e.g. D:\\")):
            edit = QtWidgets.QLineEdit(pub.get_root(key))
            edit.setPlaceholderText(hint)
            edit.editingFinished.connect(lambda k=key: self._on_root_edited(k))
            browse_btn = QtWidgets.QPushButton("Browse...")
            browse_btn.clicked.connect(lambda checked=False, k=key: self._browse_root(k))
            row = QtWidgets.QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(browse_btn)
            roots.addRow(label, row)
            self.root_edits[key] = edit

        self.build_tab = BuildShotTab(self._roots)
        self.scratch_tab = ScratchTab(self._roots, self.build_tab.film)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self.build_tab, "Build Shot")
        self.tabs.addTab(self.scratch_tab, "My Scratch")
        self.tabs.currentChanged.connect(self._on_tab_changed)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(roots)
        layout.addWidget(self.tabs, 1)
        self.refresh()

    def _root(self, key):
        return pub.resolve_root(self.root_edits[key].text().strip())

    def _roots(self):
        return self._root(pub.H_DRIVE), self._root(pub.SCRATCH)

    def _on_root_edited(self, key):
        if self._root(key):
            pub.set_root(key, self._root(key))
            # Show what's kept (a pasted Drive link shows as gdrive:<id>).
            kept = pub.get_root(key)
            if kept and kept != self.root_edits[key].text().strip():
                self.root_edits[key].setText(kept)
        self.refresh()

    def _browse_root(self, key):
        name = "H drive" if key == pub.H_DRIVE else "scratch drive"
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Choose the %s (the drive, or its film folder)" % name, self._root(key))
        if path:
            self.root_edits[key].setText(os.path.normpath(path))
            self._on_root_edited(key)

    def refresh(self):
        moved = self.follow_open_scene()
        self.build_tab.refresh()
        if self.tabs.currentWidget() is self.scratch_tab:
            self.scratch_tab.refresh()
        if moved:
            self.build_tab.status.show_message(
                "Scratch drive set to %s, where the open scene is." % moved)

    def follow_open_scene(self):
        """The scratch drive follows the open scene (spec "Scratch drive
        follows the work"); the saved setting is only the fallback.
        Returns the new scratch drive if it changed, else None."""
        moved = pub.follow_open_scene(*self._roots())
        if moved:
            self.root_edits[pub.SCRATCH].setText(moved)
        return moved

    def _on_tab_changed(self, index):
        # Scanning scratch walks every file, so only do it when the tab is shown.
        if self.tabs.widget(index) is self.scratch_tab:
            self.scratch_tab.refresh()
        else:
            self.build_tab._load_shot()

    def changeEvent(self, event):
        # Builds go into the open scene: if another one was opened while
        # the window was in the background, follow it.
        if event.type() == QtCore.QEvent.ActivationChange and self.isActiveWindow():
            self.build_tab.check_target()
        # QDialog directly: a window left open through a reinstall is an
        # instance of the old class (see publishTool_ui's changeEvent).
        QtWidgets.QDialog.changeEvent(self, event)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_instance = None


def show():
    global _instance
    if _instance is not None:
        try:
            _instance.close()
        except RuntimeError:
            pass
    _instance = BuildToolUI()
    _instance.show()
    return _instance
