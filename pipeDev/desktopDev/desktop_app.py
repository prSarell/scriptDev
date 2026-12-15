"""
pipingHot: the staff desktop tool's window (DESKTOP_TOOL.md).

For teachers (staff) only; a similar student app comes later. Plain
Python 3 + PySide6, no Maya: Windows and macOS. The work itself lives in
the window-free modules (h_sync.py, ...), so the student app and the
command line can share it.

Tabs:
    Create            a new project (class, film or major project): its
                      folder on H and its own ShotGrid project.
    Project           pick the project the other tabs edit; its medium, due
                      date, thumbnail and design; build what ShotGrid has
                      that H doesn't (h_sync). Only ever adds.
    People            staff and students on the film's ShotGrid project,
                      class-list CSVs, RMIT IDs, this computer's RMIT ID.
    Shots & assets    sequences, shots, assets and their Tasks; assigning.
    Edit              an EDL (+ edit project) to H, and a Cut per sequence
                      to ShotGrid; pulls the shots' movies to scratch.
The other tabs are in desktop_tabs.py; the work without the window in
h_sync, sg_people, sg_shots, sg_edit and sg_movies.

ShotGrid: the shared script key for now (DECIDED 2026-12-02), found the
same way as h_sync.py (find_config). Never shown. Teachers will sign in
through Autodesk's own page before it goes to every teacher.

Run (development):
    pipeDev/desktopDev/.venv/bin/python pipeDev/desktopDev/desktop_app.py
Set up that environment once with setup_desktop_env.sh (macOS) or .bat.
"""

import os
import sys
import json
import traceback

from PySide6 import QtCore, QtGui, QtWidgets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_sync  # noqa: E402
import desktop_tabs  # noqa: E402
import updater  # noqa: E402
import design_panel  # noqa: E402
import sg_signin  # noqa: E402
import sg_owners  # noqa: E402
import sg_people  # noqa: E402

APP_NAME = "pipingHot"
ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "pipingHot.png")
# Kept from its first name (mpPipe Desktop), so saved settings (where H is) carry over.
SETTINGS = ("RMIT", "mpPipeDesktop")


# ---------------------------------------------------------------------------
# Running ShotGrid and disk work off the window's thread
# ---------------------------------------------------------------------------

class _Signals(QtCore.QObject):
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    log = QtCore.Signal(str)


class _Job(QtCore.QRunnable):
    """fn(*args, log=...) on a pool thread; its log lines, result or error
    come back to the window as signals."""

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args, self.signals = fn, args, _Signals()

    def run(self):
        try:
            self.signals.done.emit(self.fn(*self.args, log=self.signals.log.emit))
        except (SystemExit, RuntimeError) as e:     # messages for the user (h_sync)
            self.signals.failed.emit(str(e))
        except Exception as e:              # noqa: BLE001 (shown, never swallowed)
            traceback.print_exc()
            self.signals.failed.emit("%s: %s" % (type(e).__name__, e))


def shotgrid_site():
    """The ShotGrid site the shared key is for, or None if there's no key."""
    try:
        with open(h_sync.find_config(), "r") as f:
            return json.load(f).get("site_url")
    except SystemExit:
        return None


# The jobs (no Qt in here)

def check_film(h_root, film, log):
    sg = h_sync.connect()
    shots, assets = h_sync.shotgrid_contents(sg, h_sync.own_project_id(h_root, film))
    plan = h_sync.plan_sync(h_root, film, shots, assets)
    h_sync.report(plan, log=log)
    return plan


def plan_size(plan):
    return sum(len(plan.get(k) or []) for k in ("build", "library", "work", "apps", "skeleton"))


def build_film(h_root, film, plan, log):
    h_sync.apply_sync(h_root, film, plan, log=log)


def load_projects(log):
    return h_sync.shotgrid_projects(h_sync.connect())


def set_thumbnail(h_root, film, source, log):
    """The image kept on H (numbered, add only) and made the ShotGrid
    project's thumbnail. Refuses a project borrowing another's ShotGrid
    project before anything is copied."""
    project_id = h_sync.own_project_id(h_root, film)
    path = h_sync.save_thumbnail(h_root, film, source)
    log("Thumbnail kept on H: %s" % path)
    h_sync.connect().upload_thumbnail("Project", project_id, path)
    log("Thumbnail set on ShotGrid project %d." % project_id)
    return path


def clear_thumbnail(h_root, film, log):
    """Clear the project's thumbnail: a 'cleared' marker on H (its images
    stay) and no image on its ShotGrid project (user 2026-12-02: right
    click to clear it if you don't like the image you dropped)."""
    marker = h_sync.clear_thumbnail(h_root, film)
    if marker:
        log("Thumbnail cleared on H (the images stay): %s" % os.path.basename(marker))
    try:
        project_id = h_sync.own_project_id(h_root, film)
    except RuntimeError:
        return marker                   # borrowing: nothing of its own on ShotGrid
    h_sync.connect().update("Project", project_id, {"image": None})
    log("Thumbnail cleared on ShotGrid project %d." % project_id)
    return marker


# The tab's main button: Create, Build (user 2026-12-03: "a nice green button").
GREEN_BUTTON = ("QPushButton { background: #2e9e4f; color: white; font-weight: bold;"
                " padding: 5px 22px; border: none; border-radius: 4px; }"
                "QPushButton:hover { background: #36b45b; }"
                "QPushButton:disabled { background: palette(mid); color: palette(window); }")


def create_film(h_root, film, project, relink, medium, thumbnail, log):
    """make_film, every software folder, then the thumbnail dropped on
    Create (if any). The project stays made if the thumbnail fails: drop
    it again on the Project tab."""
    film = make_film(h_root, film, project, relink, medium, log)
    # Every software folder straight away (user 2026-12-03: a new project
    # should get "the folder structure with all the software folders").
    # Only adds; shots and assets still come from Check / Build.
    skeleton = h_sync.film_skeleton(h_root, film)
    if skeleton:
        h_sync.apply_sync(h_root, film, {"build": [], "skeleton": skeleton}, log=log)
    if thumbnail:
        try:
            set_thumbnail(h_root, film, thumbnail, log)
        except Exception as e:      # noqa: BLE001 (said, never swallowed)
            log("The thumbnail wasn't set (%s): drop it on the Project tab." % e)
    return film


def dropped_image(event):
    """The first image file dropped, or None."""
    paths = [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls()
             if u.isLocalFile()]
    return next((p for p in paths if p.lower().endswith(h_sync.THUMBNAIL_TYPES)), None)


def thumbnail_box(tip):
    box = QtWidgets.QLabel()
    box.setFixedSize(176, 99)
    box.setAlignment(QtCore.Qt.AlignCenter)
    box.setWordWrap(True)
    box.setStyleSheet("QLabel { border: 2px dashed palette(mid); border-radius: 6px; }")
    box.setToolTip(tip)
    box.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
    return box


def show_image(box, path, empty_text):
    image = QtGui.QPixmap(path) if path else QtGui.QPixmap()
    if image.isNull():
        box.setPixmap(QtGui.QPixmap())
        box.setText(empty_text)
    else:
        box.setPixmap(image.scaled(box.size() - QtCore.QSize(6, 6), QtCore.Qt.KeepAspectRatio,
                                   QtCore.Qt.SmoothTransformation))


# ---------------------------------------------------------------------------
# Create tab (the first tab): new projects only
# ---------------------------------------------------------------------------

class CreateTab(QtWidgets.QWidget):
    """Makes a new project (a class, a film or a major project): its type,
    medium, folder code, name and thumbnail, all on one line with a green
    Create button (user 2026-12-03). Create always makes a new ShotGrid
    project for it (no picking one: "if you are using the create page you
    are always building a new project"). The other tabs edit projects; this
    one only creates them. A project already on H that shares another's
    ShotGrid project is relinked to its new one."""

    # (H, folder) once a project is made: Project tab picks it.
    created = QtCore.Signal(str, str)

    def __init__(self, run, settings):
        super().__init__()
        self.run, self.settings = run, settings
        self.h_root = settings.value("h_root", "") or ""
        self.linked = {}
        self.taken = set()          # ShotGrid's project names (lower case), once loaded
        self.busy = False
        self.film = None
        self.relink = False
        self.thumbnail = None       # dropped here; sent once the project is made

        self.kind = QtWidgets.QComboBox()
        for code, (label, _) in h_sync.PROJECT_TYPES.items():
            self.kind.addItem(label, code)
        self.kind.setCurrentIndex(list(h_sync.PROJECT_TYPES).index("SHF"))
        self.medium = QtWidgets.QComboBox()
        self.medium.addItem("(not set)", "")
        for medium in h_sync.MEDIUMS:
            self.medium.addItem(medium, medium)
        self.code = QtWidgets.QLineEdit()
        self.code.setPlaceholderText("e.g. NUL")
        self.code.setMaxLength(8)
        self.code.setFixedWidth(90)
        self.project_name = QtWidgets.QLineEdit()
        self.project_name.setPlaceholderText("e.g. Nullarbor, or 3D Character Performance 2027")
        self.project_name.setToolTip("The project's name on ShotGrid.")
        self.project_name.setMinimumWidth(200)
        self.create_btn = QtWidgets.QPushButton("Create")
        self.create_btn.setStyleSheet(GREEN_BUTTON)
        self.create_btn.clicked.connect(self._create)
        # The thumbnail on Create too (user 2026-12-03): kept until Create.
        self.thumb = thumbnail_box("Drop an image here for the new project's thumbnail: kept on "
                                   "H and set on its ShotGrid project when you Create it. "
                                   "Right click to clear it.")
        self.thumb.customContextMenuRequested.connect(self._thumb_menu)
        self.setAcceptDrops(True)
        self.where = QtWidgets.QLabel()
        self.preview = QtWidgets.QLabel()
        self.preview.setWordWrap(True)
        self.out = QtWidgets.QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))

        # The project line: a label over each box, Create at the end.
        line = QtWidgets.QGridLayout()
        boxes = (("It's a", self.kind), ("Made in", self.medium), ("Code", self.code),
                 ("Name", self.project_name))
        for col, (label, box) in enumerate(boxes):
            line.addWidget(QtWidgets.QLabel(label), 0, col)
            line.addWidget(box, 1, col)
        line.addWidget(self.create_btn, 1, len(boxes))
        line.setColumnStretch(len(boxes) - 1, 1)
        for w in (self.code, self.project_name, self.out):    # would take a dropped image as text
            w.setAcceptDrops(False)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel(
            "A new class, film or major project: its folder on H (<CODE>_<TYPE>), its own new "
            "ShotGrid project and its thumbnail.\nThen pick it on the Project tab for its due "
            "date, design and folders, and add its people on People."))
        left.addWidget(self.where)
        left.addLayout(line)
        left.addWidget(self.preview)
        left.addStretch()
        top = QtWidgets.QHBoxLayout()
        top.addLayout(left, 1)
        top.addWidget(self.thumb, 0, QtCore.Qt.AlignTop)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.out, 1)
        self._show_thumbnail()

        self.code.textChanged.connect(self._update)
        self.kind.currentIndexChanged.connect(self._update)
        self.project_name.textChanged.connect(self._update)
        self.set_film(self.h_root, "")
        self._load_projects()

    # -- H and ShotGrid's project names --------------------------------------

    def set_film(self, h_root, film):
        """Project tab's H (its project isn't used here)."""
        self.h_root = h_root or ""
        ok = bool(self.h_root) and os.path.isdir(self.h_root)
        self.linked = h_sync.films_by_project(self.h_root) if ok else {}
        self.where.setText("On H: %s" % self.h_root if ok else
                           "Set where H is on the Project tab first." if not self.h_root else
                           "Can't find H at %s. Is it connected?" % self.h_root)
        self._update()

    def _load_projects(self):
        """ShotGrid's project names, so a name already used is said before
        Create (create_project refuses it anyway). Not reaching ShotGrid
        here doesn't stop anything: Create says so if it still can't."""
        self.run(load_projects, done=self._projects_loaded, failed=lambda message: None)

    def _projects_loaded(self, projects):
        self.taken = {p["name"].strip().lower() for p in projects}
        self._update()

    # -- what Create would do -------------------------------------------------

    def _update(self):
        button = self.create_btn
        name = self.project_name.text().strip()
        ok = not self.busy and os.path.isdir(self.h_root) and bool(name)
        self.relink = False
        try:
            self.film = h_sync.film_folder_name(self.code.text(), self.kind.currentData())
        except ValueError as e:
            self.film = None
            self.preview.setText(str(e) if self.code.text().strip() else
                                 "Type the project's code (three letters, e.g. NUL).")
            button.setEnabled(False)
            return
        path = os.path.join(self.h_root, self.film)
        notes = []
        if os.path.isfile(os.path.join(path, h_sync.FILM_CONFIG)):
            try:
                now = h_sync.film_project_id(self.h_root, self.film)
            except (OSError, ValueError, KeyError):
                now = None
            shared = [f for f in self.linked.get(now, []) if f != self.film]
            if shared:
                self.relink = True
                notes.append("It's already on H but shares ShotGrid project %s with %s: Create "
                             "gives it its own (its design stays)." % (now, ", ".join(shared)))
            else:
                notes.append("It's already set up: pick it on the Project tab to edit it.")
                ok = False
        elif os.path.isdir(path):
            notes.append("It's already on H: only its pipeline.json is added.")
        if not name:
            notes.append("Give the project a name (its name on ShotGrid).")
        elif name.lower() in self.taken:
            notes.append("ShotGrid already has a project called %s: choose another name." % name)
            ok = False
        else:
            notes.append("Makes ShotGrid project '%s' (uses no seats; add people on the People "
                         "tab)." % name)
        self.preview.setText("Folder: %s\n%s" % (path, "\n".join(notes)))
        button.setEnabled(ok)

    def chosen(self):
        """(folder, {"new": name, "kind": code}, relink, medium)."""
        return (self.film, {"new": self.project_name.text().strip(),
                            "kind": self.kind.currentData()},
                self.relink, self.medium.currentData())

    # -- Create ----------------------------------------------------------------

    def _create(self):
        film, project, relink, medium = self.chosen()
        if not film:
            return
        if QtWidgets.QMessageBox.question(
                self, APP_NAME, "%s %s and make ShotGrid project '%s'?"
                % ("Relink" if relink else "Create", os.path.join(self.h_root, film),
                   project["new"])) != QtWidgets.QMessageBox.Yes:
            return
        self._set_busy(True)
        self.out.appendPlainText("=== %s ===" % film)
        self.run(create_film, self.h_root, film, project, relink, medium, self.thumbnail,
                 done=self._created, failed=self._failed, log=self.out.appendPlainText)

    def _created(self, film):
        self._set_busy(False)
        self.out.appendPlainText("Done: %s is picked on the Project tab.\n" % film)
        self.code.clear()
        self.project_name.clear()
        self.thumbnail = None
        self._show_thumbnail()
        self.set_film(self.h_root, film)
        self._load_projects()           # the new name is taken now
        self.created.emit(self.h_root, film)

    def _failed(self, message):
        self._set_busy(False)
        self.out.appendPlainText(message + "\n")
        QtWidgets.QMessageBox.warning(self, APP_NAME, message)

    # -- thumbnail (held until Create) -------------------------------------

    def _show_thumbnail(self):
        show_image(self.thumb, self.thumbnail, "Drop an image here for the project's thumbnail")

    def _thumb_menu(self, pos):
        menu = QtWidgets.QMenu(self)
        clear = menu.addAction("Clear thumbnail")
        clear.setEnabled(bool(self.thumbnail) and not self.busy)
        if menu.exec(self.thumb.mapToGlobal(pos)) is clear:
            self.thumbnail = None
            self._show_thumbnail()

    def dragEnterEvent(self, event):
        if not self.busy and dropped_image(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        source = dropped_image(event)
        if self.busy or not source:
            event.ignore()
            return
        event.acceptProposedAction()
        self.thumbnail = source
        self._show_thumbnail()

    def _set_busy(self, on):
        self.busy = on
        for w in (self.kind, self.medium, self.code, self.project_name):
            w.setEnabled(not on)
        self._update()


def make_film(h_root, film, project, relink, medium, log):
    """The project on H, making its ShotGrid project first if it's new."""
    if "new" in project:
        # Whoever makes it owns it (sg_owners; user 2026-12-07), from their
        # ShotGrid sign-in: no sign-in, no new project.
        sg = h_sync.connect()
        sg_owners.ensure_fields(sg, log=log)
        project = h_sync.create_project(sg, project["new"], project.get("kind"), log=log,
                                        fields=sg_owners.new_project_fields(sg))
        log("Made ShotGrid project %s (id %d)." % (project["name"], project["id"]))
    path = h_sync.new_film(h_root, film, project["id"], project["name"], relink=relink)
    if medium:
        h_sync.set_medium(h_root, film, medium)
    log("%s %s\nLinked to ShotGrid project %s (id %d)."
        % ("Relinked" if relink else "Made", path, project["name"], project["id"]))
    return film


def load_owners(h_root, film, log):
    """The project's owners and what the signed-in person may do
    (sg_owners.standing), with the staff who could be added."""
    project_id = h_sync.own_project_id(h_root, film)
    sg = h_sync.connect()
    s = sg_owners.standing(sg, project_id)
    s["staff"] = [{"id": u["id"], "name": u["name"]} for u in sg_people.site_people(sg)
                  if sg_people.is_staff(u)]
    return dict(s, film=film, project_id=project_id)


def change_owner(project_id, person, remove, log):
    sg = h_sync.connect()
    if remove:
        sg_owners.remove_owner(sg, project_id, person, log=log)
    else:
        sg_owners.ensure_fields(sg, log=log)
        sg_owners.add_owner(sg, project_id, person, log=log)


# ---------------------------------------------------------------------------
# Project tab (was Film folders, then Project Build; user 2026-12-03, 2026-12-07): edits the picked project
# ---------------------------------------------------------------------------

class FilmTab(QtWidgets.QWidget):
    # (H, film) whenever the film changes: the other tabs work on it.
    film_picked = QtCore.Signal(str, str)

    def __init__(self, run, settings):
        super().__init__()
        self.run, self.settings, self.plan = run, settings, None

        self.h_root = QtWidgets.QLineEdit(settings.value("h_root", ""))
        self.h_root.setPlaceholderText("The folder that holds the film folders, e.g. G:\\H")
        choose = QtWidgets.QPushButton("Choose...")
        choose.clicked.connect(self._choose_h)
        self.h_root.editingFinished.connect(self._h_changed)

        self.film = QtWidgets.QComboBox()
        self.film.setMinimumWidth(200)
        self.film.currentIndexChanged.connect(self._film_changed)
        # What it's made in (user 2026-12-02); saved as soon as it's picked.
        self.medium = QtWidgets.QComboBox()
        self.medium.addItem("Medium...", "")
        for medium in h_sync.MEDIUMS:
            self.medium.addItem(medium, medium)
        self.medium.setToolTip("What this project is made in: Stop-motion, 2D, 3D, AI or a "
                               "mashup. Saved in its pipeline.json straight away.")
        self.medium.currentIndexChanged.connect(self._medium_changed)

        self.check_btn = QtWidgets.QPushButton("Check against ShotGrid")
        self.check_btn.clicked.connect(self._check)
        self.build_btn = QtWidgets.QPushButton("Build")
        self.build_btn.setStyleSheet(GREEN_BUTTON)
        self.build_btn.setToolTip("Make the folders Check found on H (asks first; only adds).")
        self.build_btn.setEnabled(False)
        self.build_btn.clicked.connect(self._build)
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        # Owners (sg_owners; user 2026-12-07): only they (and ShotGrid
        # admins) change the project. Any owner adds one; only the creator
        # takes one off.
        self.owners = None
        self.owners_lbl = QtWidgets.QLabel()
        self.owners_lbl.setWordWrap(True)
        self.add_owner_btn = QtWidgets.QPushButton("Add owner...")
        self.add_owner_btn.setToolTip("Give another staff member the same say over this "
                                      "project as you (e.g. a teacher sharing the class).")
        self.add_owner_btn.clicked.connect(self._add_owner)
        self.remove_owner_btn = QtWidgets.QPushButton("Remove owner...")
        self.remove_owner_btn.setToolTip("Only the project's creator (or a ShotGrid admin) can "
                                         "take an owner off. The creator always stays.")
        self.remove_owner_btn.clicked.connect(self._remove_owner)

        self.out = QtWidgets.QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.out.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)

        grid = QtWidgets.QGridLayout()
        grid.addWidget(QtWidgets.QLabel("H drive:"), 0, 0)
        grid.addWidget(self.h_root, 0, 1)
        grid.addWidget(choose, 0, 2)
        # The project's thumbnail: drop an image on it (user 2026-12-02).
        self.thumb = thumbnail_box("Drop an image here for the project's thumbnail: kept on H "
                                   "and set on its ShotGrid project. Right click to clear it.")
        self.thumb.customContextMenuRequested.connect(self._thumb_menu)
        grid.addWidget(self.thumb, 0, 3, 2, 1)
        self.setAcceptDrops(True)
        for w in (self.h_root, self.out):        # would take a dropped image as text
            w.setAcceptDrops(False)
        # The project's design (sequences, assignments, milestones, Tasks):
        # Apply puts it on ShotGrid, then Check shows the folders it needs.
        self.design = design_panel.DesignPanel(run, self.out.appendPlainText,
                                               applied=self._check)
        # "Project" (a class, a film or a major project; user 2026-12-02).
        grid.addWidget(QtWidgets.QLabel("Project:"), 1, 0)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.film)
        row.addWidget(self.medium)
        row.addSpacing(16)
        row.addWidget(QtWidgets.QLabel("Due:"))
        row.addWidget(self.design.due)       # saved with the design (Save design / Apply)
        row.addStretch()
        # Check and a green Build at the end of the Project line, as on
        # Create (user 2026-12-03).
        row.addWidget(self.check_btn)
        row.addWidget(self.build_btn)
        grid.addLayout(row, 1, 1, 1, 2)
        grid.addWidget(QtWidgets.QLabel("Owners:"), 2, 0)
        owners_row = QtWidgets.QHBoxLayout()
        owners_row.addWidget(self.owners_lbl, 1)
        owners_row.addWidget(self.add_owner_btn)
        owners_row.addWidget(self.remove_owner_btn)
        grid.addLayout(owners_row, 2, 1, 1, 2)
        grid.addWidget(self.summary, 3, 1, 1, 2)
        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        split.addWidget(self.design)
        split.addWidget(self.out)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(
            "Design the project (sequences, assignments, milestones, Tasks) and Apply it to "
            "ShotGrid; then Check / Build makes the folders on H for everything that\n"
            "doesn't have one yet. Folders only ever add: nothing on H is changed or deleted."))
        lay.addLayout(grid)
        lay.addWidget(split, 1)
        self._load_films()

    # -- H and film --------------------------------------------------------

    def _choose_h(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Where is H?", self.h_root.text())
        if path:
            self.h_root.setText(os.path.normpath(path))
            self._h_changed()

    def _h_changed(self):
        self.settings.setValue("h_root", self.h_root.text().strip())
        self._load_films()

    def _load_films(self, select=None):
        h_root = self.h_root.text().strip()
        self.film.blockSignals(True)
        self.film.clear()
        films = h_sync.films_on(h_root) if h_root and os.path.isdir(h_root) else []
        self.film.addItems(films)
        want = select or self.settings.value("film", "")
        if want in films:
            self.film.setCurrentText(want)
        self.film.blockSignals(False)
        if h_root and not os.path.isdir(h_root):
            self._say("Can't find H at %s. Is it connected?" % h_root)
        elif h_root and not films:
            self._say("No projects on this H yet: make one on the Create tab.")
        else:
            self._say("")
        self._film_changed()

    def _film_changed(self):
        self.plan = None
        self.build_btn.setEnabled(False)
        if self.film.currentText():
            self.settings.setValue("film", self.film.currentText())
        film = self.film.currentText()
        medium = h_sync.film_medium(self.h_root.text().strip(), film) if film else ""
        self.medium.blockSignals(True)
        self.medium.setCurrentIndex(max(0, self.medium.findData(medium)))
        self.medium.setEnabled(bool(film))
        self.medium.blockSignals(False)
        self._set_enabled(True)
        self.design.set_film(self.h_root.text().strip(), self.film.currentText())
        self._show_thumbnail()
        self._load_owners()
        self.film_picked.emit(self.h_root.text().strip(), self.film.currentText())

    # -- owners ------------------------------------------------------------

    def _load_owners(self):
        self.owners = None
        self.add_owner_btn.setEnabled(False)
        self.remove_owner_btn.setEnabled(False)
        film = self.film.currentText()
        if not film:
            self.owners_lbl.setText("")
            return
        self.owners_lbl.setText("Loading...")
        self.run(load_owners, self.h_root.text().strip(), film, done=self._owners_loaded,
                 failed=self._owners_failed, log=self.out.appendPlainText)

    def _owners_loaded(self, s):
        if s["film"] != self.film.currentText():
            return                          # picked another project meanwhile
        self.owners = s
        names = ", ".join(o["name"] + (" (creator)" if s["creator"] and
                                       o["id"] == s["creator"]["id"] else "")
                          for o in s["owners"]) or "none yet"
        if s["is_owner"]:
            you = "you're an owner"
        elif s["me"]["admin"]:
            you = "you're a ShotGrid admin"
        else:
            you = "view only: ask an owner to add you"
        self.owners_lbl.setText("%s  <i>(%s)</i>" % (names, you))
        self.add_owner_btn.setEnabled(s["can_change"])
        self.remove_owner_btn.setEnabled(s["can_remove"] and len(s["owners"]) > 1)

    def _owners_failed(self, message):
        self.owners_lbl.setText(message.strip().splitlines()[0] if message.strip() else "")

    def _pick_person(self, title, people):
        names = [p["name"] for p in people]
        name, ok = QtWidgets.QInputDialog.getItem(self, APP_NAME, title, names, 0, False)
        return people[names.index(name)] if ok and name in names else None

    def _add_owner(self):
        s = self.owners
        have = set(o["id"] for o in s["owners"])
        person = self._pick_person("Add an owner to %s (staff on ShotGrid):" % s["name"],
                                   [p for p in s["staff"] if p["id"] not in have])
        if person and QtWidgets.QMessageBox.question(
                self, APP_NAME, "Make %s an owner of %s?\n\nThey'll be able to do everything "
                "you can here: make shots, assets and Tasks, publish edits, change the "
                "project's people and add more owners." % (person["name"], s["name"])
                ) == QtWidgets.QMessageBox.Yes:
            self.run(change_owner, s["project_id"], person, False,
                     done=lambda _: self._load_owners(), failed=self._failed,
                     log=self.out.appendPlainText)

    def _remove_owner(self):
        s = self.owners
        creator = (s["creator"] or {}).get("id")
        person = self._pick_person("Take an owner off %s:" % s["name"],
                                   [o for o in s["owners"] if o["id"] != creator])
        if person and QtWidgets.QMessageBox.question(
                self, APP_NAME, "Take %s off %s's owners?" % (person["name"], s["name"])
                ) == QtWidgets.QMessageBox.Yes:
            self.run(change_owner, s["project_id"], person, True,
                     done=lambda _: self._load_owners(), failed=self._failed,
                     log=self.out.appendPlainText)

    # -- Check and Build ---------------------------------------------------

    def _check(self):
        h_root, film = self.h_root.text().strip(), self.film.currentText()
        if not film:
            return
        self.plan = None
        self.build_btn.setEnabled(False)
        self._set_enabled(False)
        self._say("Checking %s against ShotGrid..." % film)
        self.out.appendPlainText("=== %s ===" % film)
        self.run(check_film, h_root, film, done=self._checked, failed=self._failed,
                 log=self.out.appendPlainText)

    def _checked(self, plan):
        self._set_enabled(True)
        total = plan_size(plan)
        self.plan = plan if total else None
        self.build_btn.setEnabled(bool(total))
        projects = len(plan.get("build") or [])
        self._say("To build: %d new shot/asset project(s) and %d other folder(s)."
                  % (projects, total - projects) if total
                  else "Nothing new: H has a folder for everything in ShotGrid.")

    def _build(self):
        h_root, film, plan = self.h_root.text().strip(), self.film.currentText(), self.plan
        if not plan:
            return
        answer = QtWidgets.QMessageBox.question(
            self, APP_NAME, "Build %d folder(s) in %s?\n\nOnly adds: nothing on H is changed "
            "or deleted." % (plan_size(plan), os.path.join(h_root, film)))
        if answer != QtWidgets.QMessageBox.Yes:
            return
        self.build_btn.setEnabled(False)
        self._set_enabled(False)
        self._say("Building...")
        self.out.appendPlainText("\nBuilding...")
        self.run(build_film, h_root, film, plan, done=self._built, failed=self._failed,
                 log=self.out.appendPlainText)

    def _built(self, _):
        self.plan = None
        self._set_enabled(True)
        self.out.appendPlainText("Done.")
        self._say("Built. Check again to confirm nothing's left.")

    def _failed(self, message):
        self._set_enabled(True)
        self.out.appendPlainText("\n" + message)
        self._say("Stopped: see the message below.")

    # -- thumbnail -----------------------------------------------------------

    def _show_thumbnail(self, path=None):
        film = self.film.currentText()
        path = path or (h_sync.latest_thumbnail(self.h_root.text().strip(), film)
                        if film else None)
        show_image(self.thumb, path,
                   "Drop an image here for the project's thumbnail" if film else "")

    def _thumb_menu(self, pos):
        film = self.film.currentText()
        menu = QtWidgets.QMenu(self)
        clear = menu.addAction("Clear thumbnail")
        clear.setEnabled(bool(film and h_sync.latest_thumbnail(self.h_root.text().strip(),
                                                               film)))
        if menu.exec(self.thumb.mapToGlobal(pos)) is clear:
            self._clear_thumbnail()

    def _clear_thumbnail(self):
        film = self.film.currentText()
        self.out.appendPlainText("\nClearing %s's thumbnail..." % film)
        self.run(clear_thumbnail, self.h_root.text().strip(), film,
                 done=lambda _: self._show_thumbnail(),
                 failed=lambda message: (self._show_thumbnail(),
                                         QtWidgets.QMessageBox.warning(self, APP_NAME, message)),
                 log=self.out.appendPlainText)

    def dragEnterEvent(self, event):
        if self.film.currentText() and dropped_image(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        source = dropped_image(event)
        film = self.film.currentText()
        if not (source and film):
            event.ignore()
            return
        event.acceptProposedAction()
        self._show_thumbnail(source)            # shown now; kept + sent below
        self.out.appendPlainText("\nThumbnail for %s: %s" % (film, source))
        self.run(set_thumbnail, self.h_root.text().strip(), film, source,
                 done=lambda path: self._show_thumbnail(path),
                 failed=lambda message: (self._show_thumbnail(),
                                         QtWidgets.QMessageBox.warning(self, APP_NAME, message)),
                 log=self.out.appendPlainText)

    def _medium_changed(self):
        film = self.film.currentText()
        if not film:
            return
        try:
            if h_sync.set_medium(self.h_root.text().strip(), film, self.medium.currentData()):
                self.out.appendPlainText("%s: medium %s saved." % (
                    film, self.medium.currentData() or "cleared"))
        except (OSError, ValueError) as e:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Couldn't save the medium:\n%s" % e)

    def _set_enabled(self, on):
        self.check_btn.setEnabled(on and bool(self.film.currentText()))
        self.film.setEnabled(on)
        self.h_root.setEnabled(on)

    def _say(self, text):
        self.summary.setText(text)


# ---------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------

class MainWindow(QtWidgets.QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        # The code it started with: if the files change under it (the pipe's
        # installer, an update), it refuses to act until restarted.
        self.code_stamp = updater.code_stamp()
        self.stale = False
        self.settings = QtCore.QSettings(*SETTINGS)
        self.pool = QtCore.QThreadPool.globalInstance()
        self._jobs = set()
        self.busy = 0
        tabs = QtWidgets.QTabWidget()
        # Create makes projects; the other tabs edit the one picked on
        # Project tab (user 2026-12-03).
        create_tab = CreateTab(self.run, self.settings)
        tabs.addTab(create_tab, "Create")
        film_tab = FilmTab(self.run, self.settings)
        self.film_tab = film_tab
        tabs.addTab(film_tab, "Project")
        film_tab.film_picked.connect(create_tab.set_film)

        def created(h_root, film):
            film_tab._load_films(select=film)
            tabs.setCurrentWidget(film_tab)
            film_tab._check()
        create_tab.created.connect(created)
        for name, cls in (("People", desktop_tabs.PeopleTab),
                          ("Shots && assets", desktop_tabs.ShotsTab),
                          ("Edit", desktop_tabs.EditTab)):
            tab = cls(self.run, self.settings)
            film_tab.film_picked.connect(tab.set_film)
            tab.set_film(film_tab.h_root.text().strip(), film_tab.film.currentText())
            tabs.addTab(tab, name)
        # Nothing works until you're signed in with an RMIT ID (user
        # 2026-12-09): the tabs sit behind the sign-in screen, so no folder
        # or publish is ever named after anything but your RMIT ID.
        self.gate = self._gate_screen()
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self.gate)
        self.pages.addWidget(tabs)
        self.setCentralWidget(self.pages)
        site = shotgrid_site()
        self.statusBar().showMessage(
            "ShotGrid: %s (shared key)" % site if site else
            "No ShotGrid settings found: put %s in ~/.mpPipe/" % h_sync.CONFIG_NAMES[0])
        # Signing in as yourself (user 2026-12-07): every pipe tool, in Maya
        # too, connects with this sign-in (sg_signin.py).
        self.signed_lbl = QtWidgets.QLabel()
        self.sign_btn = QtWidgets.QPushButton()
        self.sign_btn.clicked.connect(self._sign_clicked)
        self.statusBar().addPermanentWidget(self.signed_lbl)
        self.statusBar().addPermanentWidget(self.sign_btn)
        # Opens on the sign-in screen when nobody is signed in (user
        # 2026-12-07: "make pipingHot ask me to sign in on start").
        self._show_signed_in(sg_signin.load())
        if sg_signin.load():
            self.run(lambda log: sg_signin.check(), done=self._show_signed_in,
                     failed=self._sign_in_lapsed)
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        else:
            self.resize(900, 620)
        # Its own updates (terminal installs only, see updater.py).
        self.update_btn = QtWidgets.QPushButton()
        self.update_btn.hide()
        self.update_btn.clicked.connect(self._update)
        self.statusBar().addPermanentWidget(self.update_btn)
        self.restart_btn = QtWidgets.QPushButton("Restart pipingHot (updated)")
        self.restart_btn.setToolTip("pipingHot's files were updated after it opened. It "
                                    "keeps running the old code until it restarts.")
        self.restart_btn.setStyleSheet("font-weight: bold;")
        self.restart_btn.hide()
        self.restart_btn.clicked.connect(self._restart)
        self.statusBar().addPermanentWidget(self.restart_btn)
        self.stale_timer = QtCore.QTimer(self)
        self.stale_timer.timeout.connect(self._check_stale)
        self.stale_timer.start(20000)
        version = updater.installed_version()
        if version:
            self.setWindowTitle("%s  (%s)" % (APP_NAME, version))
            self.run(lambda log: updater.check(), done=self._update_found)

    # -- signing in to ShotGrid --------------------------------------------------

    def _gate_screen(self):
        """What pipingHot shows until you're signed in with an RMIT ID."""
        page = QtWidgets.QWidget()
        self.gate_text = QtWidgets.QLabel()
        self.gate_text.setWordWrap(True)
        self.gate_text.setAlignment(QtCore.Qt.AlignCenter)
        self.gate_sign = QtWidgets.QPushButton("Sign in to ShotGrid")
        self.gate_sign.clicked.connect(self._sign_clicked)
        # Signed in, but no RMIT ID on your ShotGrid person: type it, once.
        self.gate_id = QtWidgets.QLineEdit()
        self.gate_id.setPlaceholderText("e.g. e131988 or s1234567")
        self.gate_id.setMaximumWidth(160)
        self.gate_id.returnPressed.connect(self._claim_id)
        self.gate_save = QtWidgets.QPushButton("Save my RMIT ID")
        self.gate_save.clicked.connect(self._claim_id)
        self.gate_out = QtWidgets.QPushButton("Sign out")
        self.gate_out.clicked.connect(self._sign_clicked)
        row = QtWidgets.QHBoxLayout()
        row.addStretch()
        for w in (self.gate_sign, self.gate_id, self.gate_save, self.gate_out):
            row.addWidget(w)
        row.addStretch()
        logo = QtWidgets.QLabel()
        logo.setPixmap(QtGui.QPixmap(ICON).scaled(96, 96, QtCore.Qt.KeepAspectRatio,
                                                  QtCore.Qt.SmoothTransformation))
        logo.setAlignment(QtCore.Qt.AlignCenter)
        lay = QtWidgets.QVBoxLayout(page)
        lay.addStretch()
        lay.addWidget(logo)
        lay.addWidget(self.gate_text)
        lay.addLayout(row)
        lay.addStretch()
        return page

    def _show_gate(self, session, problem=None):
        """The tabs if you're signed in with an RMIT ID, else the sign-in
        screen saying what's missing."""
        ready = bool(session and session.get("rmit_id"))
        self.pages.setCurrentIndex(1 if ready else 0)
        if ready:
            return
        no_id = bool(session)
        for w in (self.gate_id, self.gate_save, self.gate_out):
            w.setVisible(no_id)
        self.gate_sign.setVisible(not no_id)
        self.gate_sign.setEnabled(True)
        if no_id:
            self.gate_text.setText(
                "You're signed in as %s, but your ShotGrid person has no RMIT ID, so the pipe "
                "can't name your work.\n\nType your RMIT ID (e123456 staff, s1234567 "
                "students). It goes on ShotGrid once; after that only a teacher can change "
                "it, on the People tab." % session["name"])
        else:
            self.gate_text.setText(
                ("%s\n\n" % problem.splitlines()[0] if problem else "") +
                "Sign in to ShotGrid (%s) as yourself.\n\nYour browser opens on the ShotGrid "
                "site: sign in there and click Approve. pipingHot and the pipe's tools in Maya "
                "don't work without it." % sg_signin.site_name(sg_signin.SITE))

    def _claim_id(self):
        """Put your own RMIT ID on your ShotGrid person (only while it's
        empty: sg_people.claim_rmit_id), then carry on signed in."""
        session = sg_signin.load()
        if not session:
            self._show_signed_in(None)
            return
        typed = self.gate_id.text()
        self.gate_save.setEnabled(False)

        def claimed(rmit_id):
            self.gate_save.setEnabled(True)
            session["rmit_id"] = rmit_id
            sg_signin.save(session)
            self._show_signed_in(session)

        def failed(message):
            self.gate_save.setEnabled(True)
            QtWidgets.QMessageBox.warning(self, APP_NAME, message)
        self.run(lambda log: sg_people.claim_rmit_id(h_sync.connect(), session["id"], typed),
                 done=claimed, failed=failed)

    def _show_signed_in(self, session, problem=None):
        self._show_gate(session, problem)
        self.sign_btn.setEnabled(True)
        # Someone else signed in (or out): what they may do changes.
        who = (session or {}).get("id")
        if hasattr(self, "_signed_as") and who != self._signed_as:
            self.film_tab._load_owners()
        self._signed_as = who
        if session:
            self.signed_lbl.setText("Signed in: %s (%s) on %s" % (
                session["name"], session.get("rmit_id") or "no RMIT ID on ShotGrid",
                sg_signin.site_name(session["site"])))
            self.sign_btn.setText("Sign out")
        else:
            self.signed_lbl.setText("Not signed in to ShotGrid" + (
                ": %s" % problem.splitlines()[0] if problem else ""))
            self.sign_btn.setText("Sign in to ShotGrid")

    def _sign_in_lapsed(self, message):
        """The saved sign-in no longer works (expired, signed out on the
        site): say so and ask again. Can't reach ShotGrid: just say so."""
        self._show_signed_in(None, message)
        if "expired" in message.lower():
            self._ask_to_sign_in(message.splitlines()[0])

    def _ask_to_sign_in(self, why=None):
        if sg_signin.load() and not why:
            return
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setText((why + "\n\n" if why else "") +
                    "Sign in to ShotGrid (%s) as yourself.\n\nYour browser opens on the "
                    "ShotGrid site: sign in there and click Approve. The pipe's tools in Maya "
                    "use this sign-in, and don't work without it." %
                    sg_signin.site_name(sg_signin.SITE))
        sign = box.addButton("Sign in", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("Not now", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(sign)
        box.exec()
        if box.clickedButton() is sign:
            if why:
                sg_signin.sign_out()        # the old one is dead: start fresh
            self._sign_clicked()

    def _sign_clicked(self):
        session = sg_signin.load()
        if session:
            if QtWidgets.QMessageBox.question(
                    self, APP_NAME, "Sign %s out of ShotGrid on this computer?\n\nThe pipe's "
                    "tools in Maya stop working until someone signs in again." % session["name"]) \
                    == QtWidgets.QMessageBox.Yes:
                sg_signin.sign_out()
                self._show_signed_in(None)
            return
        self.sign_btn.setEnabled(False)
        self.signed_lbl.setText("Sign in to %s in your browser, then click Approve..." %
                                sg_signin.site_name(sg_signin.SITE))
        self.gate_sign.setEnabled(False)
        self.run(lambda log: sg_signin.sign_in(log=log), done=self._signed_in,
                 failed=lambda message: self._show_signed_in(None, message))

    def _signed_in(self, session):
        self._show_signed_in(session)       # no RMIT ID: the sign-in screen asks for it

    # -- its own updates ------------------------------------------------------

    def _update_found(self, latest):
        if latest:
            self.latest = latest
            self.update_btn.setText("Update to %s" % latest)
            self.update_btn.setToolTip("A newer pipingHot is out. Updating takes a minute; "
                                       "then pipingHot restarts.")
            self.update_btn.show()

    def _update(self):
        if self.busy:
            QtWidgets.QMessageBox.information(self, APP_NAME, "Wait for the current job to "
                                                              "finish, then update.")
            return
        if QtWidgets.QMessageBox.question(
                self, APP_NAME, "Update pipingHot to %s?\n\nIt restarts afterwards." % self.latest) \
                != QtWidgets.QMessageBox.Yes:
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Updating...")
        self.run(lambda log: updater.update(log=log), done=self._updated,
                 failed=self._update_failed, log=self.statusBar().showMessage)

    def _updated(self, version):
        self.settings.setValue("geometry", self.saveGeometry())
        updater.restart()
        QtWidgets.QApplication.instance().quit()

    def _update_failed(self, message):
        self.update_btn.setEnabled(True)
        self.update_btn.setText("Update to %s" % self.latest)
        QtWidgets.QMessageBox.warning(self, APP_NAME, "The update didn't finish, so pipingHot "
                                      "is as it was:\n\n%s\n\nOr paste the install command "
                                      "into a terminal again." % message)

    # -- updated while open --------------------------------------------------------

    def _check_stale(self):
        """True (and the Restart button shown) once pipingHot's files differ
        from the ones it started with."""
        if not self.stale and updater.code_changed(self.code_stamp):
            self.stale = True
            if hasattr(self, "restart_btn"):
                self.restart_btn.show()
            self.statusBar().showMessage("pipingHot was updated: restart it to use the new "
                                         "version.")
        return self.stale

    def _restart(self):
        if self.busy:
            QtWidgets.QMessageBox.information(self, APP_NAME, "Wait for the current job to "
                                                              "finish, then restart.")
            return
        self._updated(None)

    def _refuse_stale(self):
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, APP_NAME,
                                    "pipingHot was updated after this window opened, and it is "
                                    "still running the old code.\n\nRestart it to use the new "
                                    "version. Nothing was done.", parent=self)
        restart = box.addButton("Restart now", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("Not now", QtWidgets.QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is restart:
            self._restart()

    def run(self, fn, *args, done=None, failed=None, log=None):
        # Refuse, with a fix (pipeDev/CLAUDE.md 6): never act with old code
        # once the files have changed (2026-12-14, edits v005 + v006).
        if self._check_stale():
            if failed:      # puts the tab back as it was; Restart is in the status bar
                failed("pipingHot was updated after this window opened, and it is still "
                       "running the old code. Nothing was done: restart it (the button at "
                       "the bottom right), then try again.")
            else:
                self._refuse_stale()
            return
        job = _Job(fn, *args)
        self._jobs.add(job)
        self.busy += 1

        def finish(*_):
            self.busy -= 1
            self._jobs.discard(job)
        job.signals.done.connect(finish, QtCore.Qt.QueuedConnection)
        job.signals.failed.connect(finish, QtCore.Qt.QueuedConnection)
        if done:
            job.signals.done.connect(done)
        if failed:
            job.signals.failed.connect(failed)
        if log:
            job.signals.log.connect(log)
        self.pool.start(job)

    def closeEvent(self, event):
        if self.busy and QtWidgets.QMessageBox.question(
                self, APP_NAME, "Still working. Quit anyway? A build stopped part way "
                "through only leaves some folders unbuilt; Check again to finish it.") \
                != QtWidgets.QMessageBox.Yes:
            event.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        event.accept()


def main():
    if sys.platform == "win32":
        # Its own taskbar entry and icon, not Python's.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RMIT.pipingHot")
            # Started from the desktop icon on Maya's Python (a console
            # program): hide its console. Never a terminal it shares.
            kernel = ctypes.windll.kernel32
            console = kernel.GetConsoleWindow()
            if console and kernel.GetConsoleProcessList((ctypes.c_uint * 2)(), 2) == 1:
                ctypes.windll.user32.ShowWindow(console, 0)
        except Exception:
            pass
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QtGui.QIcon(ICON))    # window, taskbar and Dock
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
