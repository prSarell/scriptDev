"""
Scout window: every render in a project, and what can be done to it
(see scout_api.py). Runs on its own, outside Maya, so it stays open while
Maya closes and opens:

    mayapy scout_ui.py              (the mpLighting shelf's Scout button does this)

Pick the project (a film folder on scratch); the table lists its renders
from renderSub's ledger, newest first, refreshed every few seconds. Batch
renders on this machine can be paused, resumed, killed and restarted (the
frames still missing); any render with finished frames loads in RV, and a
finished one publishes to the H drive and ShotGrid.
"""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6 import QtCore, QtGui, QtWidgets

import scout_api as api

rs = api.rs
TITLE = "Scout"
TICK_MS = 3000
FILTERS = (("active", "Running and waiting"), ("today", "Today"), ("week", "Last 7 days"),
           ("all", "Everything"), ("cleared", "Cleared"))
COLUMNS = ("Status", "Shot", "Version", "Artist", "Department", "How", "Frames", "Started",
           "Machine", "Render ID")
HOW_LABELS = {rs.BATCH: "background", rs.SEQUENCE: "in Maya", rs.FLOW: "cloud",
              api.UPLOAD: "upload to H"}
STATUS_COLOURS = {rs.RENDERING: "#5fa8ff", rs.QUEUED: "#b0b0b0", rs.PAUSED: "#f0b040",
                  rs.DONE: "#62c370", rs.FAILED: "#ff6b6b", rs.CANCELLED: "#c08080",
                  rs.INTERRUPTED: "#e08a50", rs.hfs.UPLOADING: "#5fa8ff",
                  rs.hfs.DONE: "#62c370", rs.hfs.FAILED: "#ff6b6b", api.UPLOAD_STOPPED: "#e08a50"}
# Still going: Clear leaves these, Show > Running and waiting lists them.
BUSY = rs.ACTIVE + (rs.hfs.UPLOADING,)
BUTTONS = ((api.PAUSE, "Pause", "Suspend the render's Render.exe, or hold an upload to H after "
                                "the file it's sending; Resume carries on where it stopped."),
           (api.RESUME, "Resume", "Carry on with a paused render or upload."),
           (api.KILL, "Kill", "Stop the render (or take it out of the queue): the frames that "
                              "finished stay and can be published. Stop an upload: a render's "
                              "asks whether to keep the frames on H or delete them."),
           (api.RESTART, "Restart", "Render the frames still missing from a stopped render, "
                                    "into the same version; or carry on a stopped render upload."),
           (api.RV, "Load in RV", "Show the finished frames in RV."),
           (api.PUBLISH, "Publish...", "Publish to the H drive and ShotGrid, with notes "
                                          "(or a test render as a movie only)."))


def _started(row):
    text = (row.get("info") or {}).get("started") or row.get("started") or ""
    return text[5:16].replace("T", " ")


def _age_days(row):
    import datetime
    text = (row.get("info") or {}).get("started") or row.get("started")
    try:
        return (datetime.datetime.now() - datetime.datetime.fromisoformat(text)).total_seconds() / 86400
    except (TypeError, ValueError):
        return 999


class ScoutWindow(QtWidgets.QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(1180, 640)
        self.settings = api.read_settings()
        self.rows = []
        self.workers = []           # publishes running: (process, result path, version)
        self._build()
        self.load_projects()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)

    # ------------------------------------------------------------------ layout
    def _build(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Project"))
        self.project = QtWidgets.QComboBox()
        self.project.setMinimumWidth(260)
        self.project.currentIndexChanged.connect(lambda *_: self._project_changed())
        top.addWidget(self.project)
        add = QtWidgets.QPushButton("Add Project...")
        add.setToolTip("Add a film folder that isn't on this computer's own drives "
                       "(another scratch folder, a USB drive).")
        add.clicked.connect(self.add_project)
        top.addWidget(add)
        top.addSpacing(20)
        top.addWidget(QtWidgets.QLabel("Show"))
        self.filter = QtWidgets.QComboBox()
        for key, label in FILTERS:
            self.filter.addItem(label, key)
        self.filter.setCurrentIndex(max(0, [k for k, _ in FILTERS].index(
            self.settings.get("filter", "week"))))
        self.filter.currentIndexChanged.connect(lambda *_: self._filter_changed())
        top.addWidget(self.filter)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Find: shot, artist, version or render ID")
        self.search.textChanged.connect(lambda *_: self.show_rows())
        top.addWidget(self.search, 1)
        layout.addLayout(top)

        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        # Several can be picked, to delete them together; the other buttons
        # act on one.
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.show_selected)
        self.table.doubleClicked.connect(lambda *_: self.do(api.RV))
        layout.addWidget(self.table, 3)

        buttons = QtWidgets.QHBoxLayout()
        self.buttons = {}
        for action, label, tip in BUTTONS:
            b = QtWidgets.QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, a=action: self.do(a))
            buttons.addWidget(b)
            self.buttons[action] = b
        buttons.addStretch(1)
        for label, call in (("Open Folder", self.open_folder), ("Copy Render ID", self.copy_id),
                            ("Show Log", self.show_log)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(call)
            buttons.addWidget(b)
            self.buttons[label] = b
        buttons.addSpacing(16)
        for label, call, tip in (
                ("Delete...", self.delete_selected,
                 "Delete the picked renders from scratch and take them off the list "
                 "(Delete key). Anything published stays on the H drive and ShotGrid."),
                ("Clear", self.clear_finished,
                 "Take the picked finished jobs off the list (running, waiting and paused "
                 "ones stay). Nothing is deleted: Show > Cleared lists them again.")):
            b = QtWidgets.QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(call)
            buttons.addWidget(b)
            self.buttons[label] = b
        QtGui.QShortcut(QtGui.QKeySequence.Delete, self.table, self.delete_selected)
        layout.addLayout(buttons)

        self.details = QtWidgets.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumBlockCount(400)
        layout.addWidget(self.details, 1)
        self.status = self.statusBar()

    # ------------------------------------------------------------------ projects
    def load_projects(self):
        extra = self.settings.get("projects", [])
        found = api.find_projects(extra)
        current = self.settings.get("project")
        self.project.blockSignals(True)
        self.project.clear()
        for path in found:
            self.project.addItem(os.path.basename(path), path)
            self.project.setItemData(self.project.count() - 1, path, QtCore.Qt.ToolTipRole)
        index = next((n for n, p in enumerate(found) if current and rs._same(p, current)), 0)
        self.project.setCurrentIndex(index)
        self.project.blockSignals(False)
        self.refresh()

    def add_project(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Pick a film folder (e.g. D:\\NWF_SHF)")
        if not path:
            return
        if not os.path.isdir(api.ledger_of(path)):
            return QtWidgets.QMessageBox.information(
                self, TITLE, "%s has no renders yet (no maya\\data\\renderSub\\renders folder). "
                "Pick the film folder itself, e.g. D:\\NWF_SHF." % path)
        projects = self.settings.setdefault("projects", [])
        if not any(rs._same(p, path) for p in projects):
            projects.append(os.path.normpath(path))
        self.settings["project"] = os.path.normpath(path)
        self._save_settings()
        self.load_projects()

    def _project_changed(self):
        self.settings["project"] = self.project.currentData()
        self._save_settings()
        self.refresh()

    def _filter_changed(self):
        self.settings["filter"] = self.filter.currentData()
        self._save_settings()
        self.show_rows()

    def _save_settings(self):
        try:
            api.write_settings(self.settings)
        except OSError:
            pass

    # ------------------------------------------------------------------ the table
    def tick(self):
        self.refresh()
        self._check_workers()

    def refresh(self):
        project = self.project.currentData()
        self.rows = api.project_jobs(project) if project else []
        self._settle_stale()
        self.show_rows()
        states = api.services()
        if states:
            parts = []
            for s in states:
                q = api.read_queue(s["maya"])
                parts.append("Maya %s: %s, %d waiting" % (
                    s["maya"], "rendering" if q.get("running") else "idle", len(q.get("waiting", []))))
            self.status.showMessage("Render service running (%s)" % "; ".join(parts))
        else:
            self.status.showMessage("Render service not running: it starts when a render is sent "
                                    "to it (renderSub's background render, or Restart here).")

    def _settle_stale(self):
        """Renders nothing is running any more get their real status, off
        the window's thread (a finished one gets its movie made)."""
        busy = self.__dict__.setdefault("_settling", set())
        for row in self.rows:
            if api.stale(row) and row["folder"] not in busy:
                busy.add(row["folder"])
                row["status"], row["actions"] = "checking", []

                def run(r=row):
                    try:
                        api.settle_row(r)
                    except Exception:
                        pass
                    finally:
                        busy.discard(r["folder"])
                threading.Thread(target=run, daemon=True).start()
            elif row["folder"] in busy:
                row["status"], row["actions"] = "checking", []

    def _cleared_ids(self):
        """Render IDs taken off this project's list with Clear (this machine's
        window only: files, ledger and other people's Scout are untouched)."""
        return self.settings.setdefault("cleared", {}).setdefault(
            os.path.normcase(os.path.normpath(self.project.currentData() or "")), [])

    def _visible(self, row):
        key = self.filter.currentData()
        if (key == "cleared") != (row.get("render_id") in self._cleared_ids()):
            return False
        if key == "active" and row["status"] not in BUSY:
            return False
        if key == "today" and _age_days(row) > 1:
            return False
        if key == "week" and _age_days(row) > 7:
            return False
        text = self.search.text().strip().lower()
        if text:
            hay = " ".join(str(row.get(k) or "") for k in ("shot", "login", "version", "render_id"))
            return text in hay.lower()
        return True

    def show_rows(self):
        keep_ids = set(r.get("render_id") for r in self.selected_rows())
        self.shown = [r for r in self.rows if self._visible(r)]
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.shown))
        for n, row in enumerate(self.shown):
            info = row.get("info") or {}
            values = (api.describe(row), row.get("shot"), row.get("version"), row.get("login"),
                      rs.department_label(row.get("department")) if row.get("department") else "",
                      HOW_LABELS.get(row.get("how"), row.get("how") or ""),
                      "%d / %d%s" % (row["frames_done"], row["total"],
                                     " files" if row.get("kind") == api.UPLOAD else ""),
                      _started(row),
                      (row.get("where") or {}).get("machine", ""), row.get("render_id"))
            for c, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value or ""))
                if c == 0:
                    colour = STATUS_COLOURS.get(row["status"])
                    if colour:
                        item.setForeground(QtGui.QBrush(QtGui.QColor(colour)))
                    if info.get("watermarked"):
                        item.setToolTip("Rendered with Arnold's watermark (no batch licence)")
                self.table.setItem(n, c, item)
        selection = QtCore.QItemSelection()
        for n, row in enumerate(self.shown):
            if row.get("render_id") in keep_ids:
                selection.select(self.table.model().index(n, 0),
                                 self.table.model().index(n, len(COLUMNS) - 1))
        self.table.selectionModel().select(selection, QtCore.QItemSelectionModel.ClearAndSelect)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.show_selected()

    def selected_rows(self):
        model = self.table.selectionModel()
        shown = getattr(self, "shown", [])
        picked = sorted(i.row() for i in model.selectedRows()) if model else []
        return [shown[n] for n in picked if n < len(shown)]

    def selected_row(self):
        """The picked render, when exactly one is picked."""
        rows = self.selected_rows()
        return rows[0] if len(rows) == 1 else None

    def show_selected(self):
        row = self.selected_row()
        allowed = row["actions"] if row else []
        for action, _, _ in BUTTONS:
            self.buttons[action].setEnabled(action in allowed)
        upload = bool(row) and row.get("kind") == api.UPLOAD
        for label in ("Open Folder", "Copy Render ID", "Show Log"):
            self.buttons[label].setEnabled(bool(row) and (label == "Copy Render ID" or not upload))
        self.buttons["Delete..."].setEnabled(bool(self.selected_rows()))
        self.buttons["Clear"].setEnabled(bool(self._clearable()))
        if not row:
            self.details.setPlainText("")
            return
        if row.get("render_id") == getattr(self, "_log_id", None):
            return                  # Show Log's text stays until another render is picked
        self._log_id = None
        if upload:
            lines = api.upload_details(row)
            if self.details.toPlainText() != lines:
                self.details.setPlainText(lines)
            return
        lines = rs.describe_render(dict(row, frames_found=row["frames_done"]))
        if isinstance(lines, (list, tuple)):
            lines = "\n".join(lines)
        info = row.get("info") or {}
        if info.get("how") == rs.BATCH and not api.controllable(info):
            lines += "\nRendered on %s: control it from Scout on that machine." % (
                (info.get("where") or {}).get("machine"))
        elif info.get("how") in (rs.FLOW, rs.SEQUENCE):
            lines += "\n%s render: Scout shows it; it's run from renderSub." % HOW_LABELS[info["how"]]
        text = self.details.toPlainText()
        if text != lines:
            self.details.setPlainText(lines)

    # ------------------------------------------------------------------ actions
    def do(self, action):
        row = self.selected_row()
        if not row or action not in row["actions"]:
            return
        if row.get("kind") == api.UPLOAD:
            return self._control_upload(row, action)
        info = row["info"]
        if action == api.RV:
            return self._rv(info)
        if action == api.PUBLISH:
            return self._publish(info)
        if action == api.KILL:
            done = rs.frames_done(info, running=info.get("status") == rs.RENDERING)
            if QtWidgets.QMessageBox.question(
                    self, TITLE, "Kill %s %s?\n\n%d frame(s) have finished; they stay, and can "
                    "be published or restarted from." % (info["shot"], info["version"], done)) \
                    != QtWidgets.QMessageBox.Yes:
                return
        if action == api.RESTART:
            left = [f for f in info["frames"] if f not in rs.finished_frames(info)]
            if QtWidgets.QMessageBox.question(
                    self, TITLE, "Restart %s %s?\n\nRenders the %d frame(s) still missing (%s) "
                    "into the same version, in the background." % (
                        info["shot"], info["version"], len(left), rs.seq_string(left))) \
                    != QtWidgets.QMessageBox.Yes:
                return
        try:
            api.send(info.get("maya"), action, info["folder"])
        except api.ScoutError as e:
            return QtWidgets.QMessageBox.warning(self, TITLE, str(e))
        self.status.showMessage("Sent %s to the render service for %s." % (action, info["version"]), 4000)
        QtCore.QTimer.singleShot(1500, self.refresh)

    def _control_upload(self, row, action):
        """Pause / Resume / Kill / Restart an upload to H (user, 2026-12-13:
        "when you kill an upload you get a pop up asking if you want to keep
        or delete the uploaded frames")."""
        name = "%s %s" % (row["shot"], row["version"])
        delete = False
        if action == api.KILL:
            done = row["frames_done"]
            if api.is_render_upload(row):
                box = QtWidgets.QMessageBox(self)
                box.setWindowTitle(TITLE)
                box.setText("Kill the upload of %s?\n\n%d of %d file(s) are on the H drive. "
                            "Keep them, so Restart carries on from there, or delete them from "
                            "the H drive?" % (name, done, row["total"]))
                keep = box.addButton("Keep the frames", QtWidgets.QMessageBox.AcceptRole)
                gone = box.addButton("Delete the frames", QtWidgets.QMessageBox.DestructiveRole)
                box.addButton(QtWidgets.QMessageBox.Cancel)
                box.exec()
                if box.clickedButton() not in (keep, gone):
                    return
                delete = box.clickedButton() is gone
                if row["status"] == api.UPLOAD_STOPPED and not delete:
                    return      # stopped already; its frames stay for Restart
            elif QtWidgets.QMessageBox.question(
                    self, TITLE, "Kill the upload of %s?\n\nWhat it has sent is taken back "
                    "off the H drive, so nothing is published: publish again for it." % name) \
                    != QtWidgets.QMessageBox.Yes:
                return
        if action == api.RESTART and QtWidgets.QMessageBox.question(
                self, TITLE, "Restart the upload of %s?\n\nIt carries on from the frames "
                "already on the H drive, in the background, then makes the ShotGrid "
                "Version." % name) != QtWidgets.QMessageBox.Yes:
            return
        try:
            work = api.control_upload(row, action, delete=delete)
        except Exception as e:      # noqa: BLE001 (say why)
            return QtWidgets.QMessageBox.warning(self, TITLE, str(e))
        if work:
            self.workers.append(work + (row["version"],))
        self.status.showMessage("%s: %s." % (name, {
            api.PAUSE: "pausing after the file it's sending",
            api.RESUME: "carrying on",
            api.KILL: "stopping after the file it's sending" if work is None
                      else "taking its frames off the H drive",
            api.RESTART: "restarting in the background"}.get(action, action)), 5000)
        QtCore.QTimer.singleShot(1500, self.refresh)

    def _rv(self, info):
        self.status.showMessage("Loading %s in RV..." % info["version"], 6000)

        def run():
            problem = api.load_in_rv(info)
            if problem:
                QtCore.QMetaObject.invokeMethod(self, "_rv_problem", QtCore.Qt.QueuedConnection,
                                                QtCore.Q_ARG(str, problem))
        threading.Thread(target=run, daemon=True).start()

    @QtCore.Slot(str)
    def _rv_problem(self, problem):
        QtWidgets.QMessageBox.warning(self, TITLE, problem)

    def _publish(self, info):
        done = rs.finished_frames(info)
        part = "" if len(done) == len(info["frames"]) else \
            "\n(%s: the %d of %d frame(s) that finished)" % (info["status"], len(done), len(info["frames"]))
        answer = PublishDialog.ask(self, "Publish %s %s to the H drive and ShotGrid%s" % (
            info["shot"], info["version"], part))
        if not answer:
            return
        notes, movie_only = answer
        try:
            proc, result = api.start_worker(info.get("maya"), api.PUBLISH, info["folder"], notes,
                                            movie_only=movie_only)
        except api.ScoutError as e:
            return QtWidgets.QMessageBox.warning(self, TITLE, str(e))
        self.workers.append((proc, result, info["version"]))
        self.status.showMessage("Publishing %s%s (loading Maya in the background)..." % (
            info["version"], " as a movie only" if movie_only else ""))

    def _check_workers(self):
        for work in list(self.workers):
            proc, result, version = work
            if proc.poll() is None:
                continue
            self.workers.remove(work)
            out = api.read_result(result) or {
                "ok": False, "message": "The publish of %s stopped without saying why "
                                        "(exit %s)." % (version, proc.returncode)}
            for path in [result] + ([result[:-5] + ".log"] if out.get("ok") else []):
                try:
                    os.remove(path)     # a failure's log stays
                except OSError:
                    pass
            box = QtWidgets.QMessageBox.information if out.get("ok") else QtWidgets.QMessageBox.warning
            box(self, TITLE, out.get("message") or "")
            self.refresh()

    def open_folder(self):
        row = self.selected_row()
        if row and os.path.isdir(row.get("folder") or ""):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(row["folder"]))

    def copy_id(self):
        row = self.selected_row()
        if row and row.get("render_id"):
            QtWidgets.QApplication.clipboard().setText(row["render_id"])
            self.status.showMessage("Copied %s" % row["render_id"], 3000)

    def delete_selected(self, ask=True):
        """Delete the picked renders from scratch and the list (user,
        2026-11-20: "remove or clear unwanted renders"). Running ones are
        left, with why."""
        rows = self.selected_rows()
        if not rows:
            return
        project = self.project.currentData()
        can = [r for r in rows if not api.why_not_delete(r)]
        refused = [api.why_not_delete(r) for r in rows if api.why_not_delete(r)]
        if not can:
            return QtWidgets.QMessageBox.warning(self, TITLE, "\n".join(refused))
        names = ["%s %s" % (r.get("shot"), r.get("version")) for r in can]
        lost = [r for r in can if r["exists"] and r["frames_done"] and not r.get("published")
                and r.get("kind") != api.UPLOAD
                and not (r.get("info") or {}).get("published")]
        text = "Delete %d job(s) from scratch?\n\n%s" % (
            len(can), "\n".join(names[:12]) + ("\n...and %d more" % (len(names) - 12)
                                               if len(names) > 12 else ""))
        if lost:
            text += "\n\n%d of them were never published: their frames will be gone." % len(lost)
        text += "\n\nAnything published stays on the H drive and ShotGrid (an upload only leaves the list)."
        if refused:
            text += "\n\nLeft alone:\n" + "\n".join(refused)
        if ask and QtWidgets.QMessageBox.question(self, TITLE, text) != QtWidgets.QMessageBox.Yes:
            return
        problems = []
        for r in can:
            try:
                api.delete_render(project, r)
            except api.ScoutError as e:
                problems.append(str(e))
        self.table.clearSelection()
        self.refresh()
        self.status.showMessage("Deleted %d render(s)." % (len(can) - len(problems)), 5000)
        if problems:
            QtWidgets.QMessageBox.warning(self, TITLE, "\n\n".join(problems))

    def _clearable(self):
        """Jobs Clear would take off the list: the picked ones (user,
        2026-12-10: "it should only clear the jobs the artist selects") that
        aren't running, waiting or paused (2026-12-08: "a clear button to
        clear away old jobs from the UI"), and not cleared already."""
        if not self.project.currentData():
            return []
        cleared = self._cleared_ids()
        return [r for r in self.selected_rows()
                if r.get("render_id") not in cleared
                and (not r["exists"] or r["status"] not in BUSY + ("checking",))]

    def clear_finished(self, ask=True):
        """Take the picked finished jobs off the list. Ones already deleted from scratch
        leave the ledger; the rest are only hidden in this window (their
        frames stay, for RV or Publish from Show > Cleared)."""
        done = self._clearable()
        if not done:
            return
        if ask and QtWidgets.QMessageBox.question(
                self, TITLE, "Take the %d picked finished job(s) off the list?\n\nNothing is deleted: "
                "Show > Cleared lists them again." % len(done)) != QtWidgets.QMessageBox.Yes:
            return
        project, cleared = self.project.currentData(), self._cleared_ids()
        for r in done:
            if not r["exists"]:
                api.forget(project, r)
            elif r.get("render_id"):
                cleared.append(r["render_id"])
        on_scratch = set(r.get("render_id") for r in self.rows if r["exists"])
        cleared[:] = [i for i in cleared if i in on_scratch]    # drop IDs of renders since deleted
        self._save_settings()
        self.table.clearSelection()
        self.refresh()
        self.status.showMessage("Cleared %d job(s) off the list." % len(done), 5000)

    def show_log(self):
        row = self.selected_row()
        if not row or not row["exists"]:
            return
        tail = rs.log_tail(row["info"], lines=40)
        self._log_id = row.get("render_id")
        self.details.setPlainText(tail or "No render log (in-Maya and cloud renders don't write one).")


class PublishDialog(QtWidgets.QDialog):
    """Publish's notes, and renderSub's Movie only box: a test render goes
    to ShotGrid as the movie alone and its frames are deleted from scratch
    once ShotGrid has it (user, 2026-12-13). Off every time."""

    MOVIE_ONLY = "Movie only (test render): ShotGrid gets the movie, the frames are deleted"

    def __init__(self, parent, heading):
        super(PublishDialog, self).__init__(parent)
        self.setWindowTitle(TITLE)
        lay = QtWidgets.QVBoxLayout(self)
        self.heading = QtWidgets.QLabel(heading + "\n\nNotes:")
        self.notes = QtWidgets.QPlainTextEdit()
        self.movie_only = QtWidgets.QCheckBox(self.MOVIE_ONLY)
        self.movie_only.toggled.connect(self._toggled)
        self._base = heading
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok
                                             | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for w in (self.heading, self.notes, self.movie_only, buttons):
            lay.addWidget(w)
        self.resize(480, 260)

    def _toggled(self, on):
        text = self._base.replace("to the H drive and ShotGrid", "to ShotGrid as a movie only") \
            if on else self._base
        self.heading.setText(text + "\n\nNotes:")

    def answer(self):
        return self.notes.toPlainText(), self.movie_only.isChecked()

    @classmethod
    def ask(cls, parent, heading):
        """(notes, movie_only), or None when cancelled."""
        dialog = cls(parent, heading)
        return dialog.answer() if dialog.exec() == QtWidgets.QDialog.Accepted else None


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    app.setApplicationName(TITLE)
    window = ScoutWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
