"""
pipingHot: the staff desktop tool's window (DESKTOP_TOOL.md).

For teachers (staff) only; a similar student app comes later. Plain
Python 3 + PySide6, no Maya: Windows and macOS. The work itself lives in
the window-free modules (h_sync.py, ...), so the student app and the
command line can share it.

Tabs:
    Film folders      set up a new film on H, and build what ShotGrid has
                      that H doesn't (h_sync). Only ever adds.
    People            staff and students on the film's ShotGrid project,
                      class-list CSVs, RMIT IDs, this computer's RMIT ID.
    Shots & assets    sequences, shots, assets and their Tasks; assigning.
    Edit              an EDL (+ edit project) to H, and a Cut per sequence
                      to ShotGrid.
The other tabs are in desktop_tabs.py; the work without the window in
h_sync, sg_people, sg_shots and sg_edit.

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


# ---------------------------------------------------------------------------
# New film
# ---------------------------------------------------------------------------

class NewFilmDialog(QtWidgets.QDialog):
    """A new project (a class, a film or a major project): its type, its
    folder's code and its ShotGrid project (made new, or one made on the
    site). One ShotGrid project per project on H: one another project uses
    can't be picked. A project already sharing another's can be relinked."""

    NEW = "new project"     # the combo's data for "make one" (Qt copies dicts)

    def __init__(self, parent, h_root, run):
        super().__init__(parent)
        self.setWindowTitle("New project")
        self.h_root = h_root
        self.linked = h_sync.films_by_project(h_root) if os.path.isdir(h_root) else {}
        self.project = QtWidgets.QComboBox()
        self.project.addItem("Loading ShotGrid projects...")
        self.project.setEnabled(False)
        self.project_name = QtWidgets.QLineEdit()
        self.project_name.setPlaceholderText("e.g. Nullarbor, or 3D Character Performance 2027")
        self.code = QtWidgets.QLineEdit()
        self.code.setPlaceholderText("e.g. NWF")
        self.code.setMaxLength(8)
        # What it is comes first (user 2026-12-02): class, film or major project.
        self.kind = QtWidgets.QComboBox()
        for code, (label, _) in h_sync.PROJECT_TYPES.items():
            self.kind.addItem(label, code)
        self.kind.setCurrentIndex(list(h_sync.PROJECT_TYPES).index("SHF"))
        self.medium = QtWidgets.QComboBox()
        self.medium.addItem("(not set)", "")
        for medium in h_sync.MEDIUMS:
            self.medium.addItem(medium, medium)
        self.preview = QtWidgets.QLabel()
        self.preview.setWordWrap(True)
        form = QtWidgets.QFormLayout()
        form.addRow("It's a:", self.kind)
        form.addRow("Made in:", self.medium)
        form.addRow("Code:", self.code)
        form.addRow("ShotGrid project:", self.project)
        form.addRow("New project's name:", self.project_name)
        form.addRow("", self.preview)
        self.form = form
        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok
                                                  | QtWidgets.QDialogButtonBox.Cancel)
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("Create project")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(
            "Makes the project's folder on H (<CODE>_<TYPE>) and its pipeline.json, which\n"
            "links it to its own ShotGrid project (a new one, or one made on the site).\n"
            "Then design it, Apply it to ShotGrid, and Check / Build its folders."))
        lay.addLayout(form)
        lay.addWidget(self.buttons)
        self.code.textChanged.connect(self._update)
        self.kind.currentIndexChanged.connect(self._update)
        self.project.currentIndexChanged.connect(self._update)
        self.project_name.textChanged.connect(self._update)
        self.film = None
        self.relink = False
        self._update()
        run(load_projects, done=self._projects_loaded, failed=self._projects_failed)

    def _projects_loaded(self, projects):
        self.project.clear()
        self.project.addItem("New ShotGrid project", self.NEW)
        for p in projects:
            used = self.linked.get(p["id"])
            self.project.addItem("%s  (id %d)%s" % (
                p["name"], p["id"], "  - used by %s" % ", ".join(used) if used else ""), p)
        self.project.setEnabled(True)
        self._update()

    def _projects_failed(self, message):
        self.project.clear()
        self.project.addItem("Couldn't reach ShotGrid")
        self.preview.setText(message)

    def _update(self):
        p = self.project.currentData() if self.project.isEnabled() else None
        new = p == self.NEW
        self.form.setRowVisible(self.project_name, new)
        ok = p is not None and (not new or bool(self.project_name.text().strip()))
        self.relink = False
        try:
            self.film = h_sync.film_folder_name(self.code.text(), self.kind.currentData())
        except ValueError as e:
            self.film = None
            self.preview.setText(str(e) if self.code.text().strip() else "")
            self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(False)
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
                             "project relinks it (its design stays)." % (now, ", ".join(shared)))
            else:
                notes.append("It's already set up: pick it from the Project list instead.")
                ok = False
        elif os.path.isdir(path):
            notes.append("It's already on H: only its pipeline.json is added.")
        if p and not new:
            other = [f for f in self.linked.get(p["id"], []) if f != self.film]
            if other:
                notes.append("%s is %s's ShotGrid project: each project needs its own (two on "
                             "one would share every shot and asset)."
                             % (p["name"], ", ".join(other)))
                ok = False
        if new and ok:
            notes.append("Makes ShotGrid project '%s' (uses no seats; add people on the "
                         "People tab)." % self.project_name.text().strip())
        self.preview.setText("Folder: %s\n%s" % (path, "\n".join(notes)))
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(ok)

    def chosen(self):
        """(folder, {id, name} or {"new": name, "kind": code}, relink, medium)."""
        p = self.project.currentData()
        if p == self.NEW:
            p = {"new": self.project_name.text().strip(), "kind": self.kind.currentData()}
        return self.film, p, self.relink, self.medium.currentData()


def make_film(h_root, film, project, relink, medium, log):
    """The project on H, making its ShotGrid project first if it's new."""
    if "new" in project:
        project = h_sync.create_project(h_sync.connect(), project["new"], project.get("kind"),
                                        log=log)
        log("Made ShotGrid project %s (id %d)." % (project["name"], project["id"]))
    path = h_sync.new_film(h_root, film, project["id"], project["name"], relink=relink)
    if medium:
        h_sync.set_medium(h_root, film, medium)
    log("%s %s\nLinked to ShotGrid project %s (id %d)."
        % ("Relinked" if relink else "Made", path, project["name"], project["id"]))
    return film


# ---------------------------------------------------------------------------
# Film folders tab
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
        self.new_btn = QtWidgets.QPushButton("New project...")
        self.new_btn.setToolTip("A new class, film or major project, with its own ShotGrid "
                                "project.")
        self.new_btn.clicked.connect(self._new_film)

        self.check_btn = QtWidgets.QPushButton("Check against ShotGrid")
        self.check_btn.clicked.connect(self._check)
        self.build_btn = QtWidgets.QPushButton("Build")
        self.build_btn.setEnabled(False)
        self.build_btn.clicked.connect(self._build)
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)

        self.out = QtWidgets.QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.out.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)

        grid = QtWidgets.QGridLayout()
        grid.addWidget(QtWidgets.QLabel("H drive:"), 0, 0)
        grid.addWidget(self.h_root, 0, 1)
        grid.addWidget(choose, 0, 2)
        # The project's thumbnail: drop an image on it (user 2026-12-02).
        self.thumb = QtWidgets.QLabel()
        self.thumb.setFixedSize(176, 99)
        self.thumb.setAlignment(QtCore.Qt.AlignCenter)
        self.thumb.setWordWrap(True)
        self.thumb.setStyleSheet("QLabel { border: 2px dashed palette(mid); border-radius: 6px; }")
        self.thumb.setToolTip("Drop an image here for the project's thumbnail: kept on H and "
                              "set on its ShotGrid project.")
        self.thumb.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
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
        row.addWidget(self.new_btn)
        row.addSpacing(16)
        row.addWidget(QtWidgets.QLabel("Due:"))
        row.addWidget(self.design.due)       # saved with the design (Save design / Apply)
        row.addStretch()
        grid.addLayout(row, 1, 1, 1, 2)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self.check_btn)
        actions.addWidget(self.build_btn)
        actions.addWidget(self.summary, 1)
        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        split.addWidget(self.design)
        bottom = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addLayout(actions)
        bl.addWidget(self.out, 1)
        split.addWidget(bottom)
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
            self._say("No projects on this H yet: use New project...")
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
        self.film_picked.emit(self.h_root.text().strip(), self.film.currentText())

    def _new_film(self):
        h_root = self.h_root.text().strip()
        if not os.path.isdir(h_root):
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Choose where H is first.")
            return
        dialog = NewFilmDialog(self, h_root, self.run)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        film, project, relink, medium = dialog.chosen()
        self.out.setPlainText("")
        self.run(make_film, h_root, film, project, relink, medium,
                 done=lambda film: (self._load_films(select=film), self._check()),
                 failed=lambda message: QtWidgets.QMessageBox.warning(self, APP_NAME, message),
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
        image = QtGui.QPixmap(path) if path else QtGui.QPixmap()
        if image.isNull():
            self.thumb.setPixmap(QtGui.QPixmap())
            self.thumb.setText("Drop an image here for the project's thumbnail" if film else "")
        else:
            self.thumb.setPixmap(image.scaled(self.thumb.size() - QtCore.QSize(6, 6),
                                              QtCore.Qt.KeepAspectRatio,
                                              QtCore.Qt.SmoothTransformation))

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

    def _dropped_image(self, event):
        paths = [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls()
                 if u.isLocalFile()]
        return next((p for p in paths if p.lower().endswith(h_sync.THUMBNAIL_TYPES)), None)

    def dragEnterEvent(self, event):
        if self.film.currentText() and self._dropped_image(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        source = self._dropped_image(event)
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
        self.new_btn.setEnabled(on)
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
        self.settings = QtCore.QSettings(*SETTINGS)
        self.pool = QtCore.QThreadPool.globalInstance()
        self._jobs = set()
        self.busy = 0
        tabs = QtWidgets.QTabWidget()
        film_tab = FilmTab(self.run, self.settings)
        tabs.addTab(film_tab, "Film folders")
        for name, cls in (("People", desktop_tabs.PeopleTab),
                          ("Shots && assets", desktop_tabs.ShotsTab),
                          ("Edit", desktop_tabs.EditTab),
                          ("Spreadsheets", desktop_tabs.SheetsTab)):
            tab = cls(self.run, self.settings)
            film_tab.film_picked.connect(tab.set_film)
            tab.set_film(film_tab.h_root.text().strip(), film_tab.film.currentText())
            tabs.addTab(tab, name)
        self.setCentralWidget(tabs)
        site = shotgrid_site()
        self.statusBar().showMessage(
            "ShotGrid: %s (shared key)" % site if site else
            "No ShotGrid settings found: put %s in ~/.mpPipe/" % h_sync.CONFIG_NAMES[0])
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
        version = updater.installed_version()
        if version:
            self.setWindowTitle("%s  (%s)" % (APP_NAME, version))
            self.run(lambda log: updater.check(), done=self._update_found)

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

    def run(self, fn, *args, done=None, failed=None, log=None):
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
