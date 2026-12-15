"""
pipingHot's Project design panel (in the Project tab), PySide6: the
film's sequences (Film / Assignment), milestones, departments and own
Tasks; templates on H; Apply to ShotGrid. The work is in sg_design (no Qt).
"""

import os

from PySide6 import QtCore, QtGui, QtWidgets

import h_sync
import sg_design
import sg_owners

SEQ_COLUMNS = ("Name", "Type", "Shots", "Milestone", "Due date")
TYPE_LABELS = (("Film", sg_design.FILM), ("Assignment", sg_design.ASSIGNMENT))


def _app():
    return QtWidgets.QApplication.applicationName() or "pipingHot"


class DateField(QtWidgets.QWidget):
    """A date (YYYY-MM-DD) or none: typed, or picked from a calendar."""

    changed = QtCore.Signal()

    def __init__(self, value=""):
        super().__init__()
        self.edit = QtWidgets.QLineEdit(self.shown(value))
        self.edit.setPlaceholderText("dd/mm/yyyy")
        self.edit.setToolTip("Day first: 30/06/2027, 30-6-27 or 30 June 2027.")
        self.edit.setMaximumWidth(100)
        self.edit.textChanged.connect(self._typed)
        self.edit.editingFinished.connect(self._tidy)
        pick = QtWidgets.QToolButton()
        pick.setText("...")
        pick.setToolTip("Pick a date")
        menu = QtWidgets.QMenu(pick)
        self.calendar = QtWidgets.QCalendarWidget()
        action = QtWidgets.QWidgetAction(menu)
        action.setDefaultWidget(self.calendar)
        menu.addAction(action)
        menu.aboutToShow.connect(self._show)
        self.calendar.clicked.connect(lambda d: (self.edit.setText(d.toString("dd/MM/yyyy")),
                                                 menu.close()))
        pick.setMenu(menu)
        pick.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.edit)
        lay.addWidget(pick)
        lay.addStretch()            # the calendar button stays beside the date

    @staticmethod
    def shown(value):
        """A stored YYYY-MM-DD as staff read it (30/06/2027)."""
        iso = sg_design.parse_date(value)
        return "%s/%s/%s" % (iso[8:], iso[5:7], iso[:4]) if iso else (value or "")

    def set_value(self, value):
        self.edit.setText(self.shown(value))
        self.edit.setStyleSheet("")

    def _typed(self, _text):
        bad = bool(self.edit.text().strip()) and not sg_design.parse_date(self.edit.text())
        self.edit.setStyleSheet("QLineEdit { border: 1px solid #d33; }" if bad else "")
        self.changed.emit()

    def _tidy(self):
        """Once typing's done, show the date the one way (30/06/2027)."""
        iso = sg_design.parse_date(self.edit.text())
        if iso and self.edit.text().strip() != self.shown(iso):
            self.edit.setText(self.shown(iso))

    def _show(self):
        iso = sg_design.parse_date(self.edit.text())
        d = QtCore.QDate.fromString(iso, "yyyy-MM-dd") if iso else QtCore.QDate()
        self.calendar.setSelectedDate(d if d.isValid() else QtCore.QDate.currentDate())

    def value(self):
        """YYYY-MM-DD (what's stored and sent to ShotGrid), '' for none, or
        the text as typed if it isn't a date (the design check names it)."""
        text = self.edit.text().strip()
        return sg_design.parse_date(text) or text


class DesignPanel(QtWidgets.QGroupBox):
    """The film's design. run(fn, *args, done=, failed=, log=) runs work off
    the window's thread; log(text) writes to the Project tab log;
    applied() is called after Apply (Project tab then checks its folders)."""

    def __init__(self, run, log, applied=None):
        super().__init__("Project design: sequences, assignments, milestones, Tasks")
        self.run, self.log, self.applied = run, log, applied
        self.h_root = self.film = self.project_id = None
        self.dirty = False

        # Departments and own Tasks
        self.depts = {}
        dept_row = QtWidgets.QHBoxLayout()
        dept_row.addWidget(QtWidgets.QLabel("Departments:"))
        for name in sg_design.DEPARTMENTS:
            box = QtWidgets.QCheckBox(name)
            box.toggled.connect(self._touched)
            self.depts[name] = box
            dept_row.addWidget(box)
        dept_row.addStretch()
        self.extra = QtWidgets.QLineEdit()
        self.extra.setPlaceholderText("Own shot Tasks, comma separated, e.g. Storyboard, "
                                      "Compositing")
        self.extra.textChanged.connect(self._touched)
        self.tasks_note = QtWidgets.QLabel()
        self.tasks_note.setWordWrap(True)

        # Sequences
        self.seqs = QtWidgets.QTableWidget(0, len(SEQ_COLUMNS))
        self.seqs.setHorizontalHeaderLabels(SEQ_COLUMNS)
        self.seqs.verticalHeader().setVisible(False)
        self.seqs.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.seqs.horizontalHeader().setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeToContents)
        self.seqs.itemChanged.connect(self._touched)
        add_film = QtWidgets.QPushButton("Add film sequence")
        add_film.clicked.connect(lambda: self._add_seq({"type": sg_design.FILM, "shots": 10}))
        add_assign = QtWidgets.QPushButton("Add assignment")
        add_assign.clicked.connect(lambda: self._add_seq({"type": sg_design.ASSIGNMENT}))
        remove_seq = QtWidgets.QPushButton("Remove")
        remove_seq.setToolTip("Takes the row out of the design only: nothing on ShotGrid is "
                              "removed (omit shots in Shots & assets).")
        remove_seq.clicked.connect(lambda: self._remove(self.seqs))

        # Project milestones
        self.miles = QtWidgets.QTableWidget(0, 2)
        self.miles.setHorizontalHeaderLabels(("Project milestone", "Due date"))
        self.miles.verticalHeader().setVisible(False)
        self.miles.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.miles.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.miles.itemChanged.connect(self._touched)
        add_ms = QtWidgets.QPushButton("Add milestone")
        add_ms.clicked.connect(lambda: self._add_milestone({}))
        remove_ms = QtWidgets.QPushButton("Remove")
        remove_ms.clicked.connect(lambda: self._remove(self.miles))

        # Actions
        self.load_tpl = QtWidgets.QPushButton("Start from template...")
        self.load_tpl.clicked.connect(self._load_template)
        self.save_tpl = QtWidgets.QPushButton("Save as template...")
        self.save_tpl.clicked.connect(self._save_template)
        self.save_btn = QtWidgets.QPushButton("Save design")
        self.save_btn.clicked.connect(self.save)
        self.apply_btn = QtWidgets.QPushButton("Apply to ShotGrid...")
        self.apply_btn.setToolTip("Shows what it will make on ShotGrid and asks first.")
        self.apply_btn.clicked.connect(self.apply)
        self.state = QtWidgets.QLabel()
        self.state.setWordWrap(True)
        # The project's due date. Project tab shows it on the Project
        # line; saved as soon as it's a date, on ShotGrid at Apply.
        self.due = DateField()
        self.due.setToolTip("The project's due date: saved straight away, and on ShotGrid as "
                            "a '%s' milestone when you Apply." % sg_design.PROJECT_DUE)
        self.due.changed.connect(self._due_changed)

        seq_buttons = QtWidgets.QVBoxLayout()
        for b in (add_film, add_assign, remove_seq):
            seq_buttons.addWidget(b)
        seq_buttons.addStretch()
        ms_buttons = QtWidgets.QVBoxLayout()
        for b in (add_ms, remove_ms):
            ms_buttons.addWidget(b)
        ms_buttons.addStretch()
        tables = QtWidgets.QHBoxLayout()
        tables.addWidget(self.seqs, 3)
        tables.addLayout(seq_buttons)
        tables.addWidget(self.miles, 2)
        tables.addLayout(ms_buttons)
        actions = QtWidgets.QHBoxLayout()
        for b in (self.load_tpl, self.save_tpl):
            actions.addWidget(b)
        actions.addWidget(self.state, 1)
        actions.addWidget(self.save_btn)
        actions.addWidget(self.apply_btn)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(dept_row)
        lay.addWidget(self.extra)
        lay.addWidget(self.tasks_note)
        lay.addLayout(tables, 1)
        lay.addLayout(actions)
        self._enable()

    # -- film ----------------------------------------------------------------

    def set_film(self, h_root, film):
        self.h_root, self.film, self.project_id = h_root, film, None
        design = sg_design.new_design()
        borrowed = ""
        if film:
            try:                    # the saved design shows whatever ShotGrid says
                design = sg_design.load_design(h_root, film)
            except (OSError, ValueError, KeyError):
                pass
            try:
                self.project_id = h_sync.own_project_id(h_root, film)
            except RuntimeError as e:
                borrowed = str(e)
            except (OSError, ValueError, KeyError):
                pass
        self.show_design(design)
        self.dirty = False
        self._enable()
        if borrowed:
            self.state.setText(borrowed)

    def _enable(self):
        on = bool(self.project_id)
        for w in (self.save_btn, self.apply_btn, self.load_tpl, self.save_tpl):
            w.setEnabled(on)
        # The due date is the project's own (its pipeline.json): editable as
        # soon as a project is picked, ShotGrid or not (user 2026-12-02).
        self.due.setEnabled(bool(self.film))
        self.state.setText("Not saved" if self.dirty else "")

    def _due_changed(self):
        if not self.film:
            return
        try:
            if sg_design.save_due(self.h_root, self.film, self.due.value()):
                self.log("Due date %s saved; it goes to ShotGrid with the next Apply%s."
                         % (self.due.value() or "cleared", "" if self.project_id else
                            " once this project has its own ShotGrid project"))
        except ValueError:
            pass                                # still typing: saved once it's a date
        except OSError as e:
            self.log("Couldn't save the due date: %s" % e)

    def _touched(self, *_):
        self.dirty = True
        self._update_note()
        self._enable()

    def _update_note(self):
        tasks = sg_design.shot_tasks(self.design())
        self.tasks_note.setText("Every shot gets: %s." % (", ".join(tasks) if tasks else
                                                          "no Tasks"))

    # -- design <-> window ---------------------------------------------------

    def show_design(self, design):
        d = sg_design.normal(design)
        for name, box in self.depts.items():
            box.blockSignals(True)
            box.setChecked(name in d["departments"])
            box.blockSignals(False)
        self.extra.blockSignals(True)
        self.extra.setText(", ".join(d["extra_tasks"]))
        self.extra.blockSignals(False)
        self.due.edit.blockSignals(True)
        self.due.set_value(d["due"])
        self.due.edit.blockSignals(False)
        self.seqs.setRowCount(0)
        for seq in d["sequences"]:
            self._add_seq(seq, touch=False)
        self.miles.setRowCount(0)
        for ms in d["milestones"]:
            self._add_milestone(ms, touch=False)
        self._update_note()

    def design(self):
        d = {"departments": [n for n, b in self.depts.items() if b.isChecked()],
             "extra_tasks": [t.strip() for t in self.extra.text().split(",") if t.strip()],
             "sequences": [], "milestones": [], "due": self.due.value()}
        for row in range(self.seqs.rowCount()):
            kind = self.seqs.cellWidget(row, 1).currentData()
            seq = {"name": (self.seqs.item(row, 0).text() if self.seqs.item(row, 0) else "").strip(),
                   "type": kind}
            due = self.seqs.cellWidget(row, 4).value()
            if kind == sg_design.FILM:
                seq["shots"] = self.seqs.cellWidget(row, 2).value()
                ms = self.seqs.cellWidget(row, 3).text().strip()
                if ms:
                    seq["milestone"] = {"name": ms, "due": due}
            else:
                seq["due"] = due
            d["sequences"].append(seq)
        for row in range(self.miles.rowCount()):
            name = (self.miles.item(row, 0).text() if self.miles.item(row, 0) else "").strip()
            d["milestones"].append({"name": name, "due": self.miles.cellWidget(row, 1).value()})
        return sg_design.normal(d)

    def _add_seq(self, seq, touch=True):
        row = self.seqs.rowCount()
        self.seqs.blockSignals(True)
        self.seqs.insertRow(row)
        self.seqs.setItem(row, 0, QtWidgets.QTableWidgetItem(seq.get("name") or ""))
        kind = QtWidgets.QComboBox()
        for label, value in TYPE_LABELS:
            kind.addItem(label, value)
        kind.setCurrentIndex(1 if seq.get("type") == sg_design.ASSIGNMENT else 0)
        shots = QtWidgets.QSpinBox()
        shots.setRange(0, 999)
        shots.setValue(int(seq.get("shots") or 0))
        milestone = QtWidgets.QLineEdit((seq.get("milestone") or {}).get("name") or "")
        milestone.setPlaceholderText("optional, e.g. Layout lock")
        due = DateField(seq.get("due") if seq.get("type") == sg_design.ASSIGNMENT
                        else (seq.get("milestone") or {}).get("due"))
        for col, w in ((1, kind), (2, shots), (3, milestone), (4, due)):
            self.seqs.setCellWidget(row, col, w)
        kind.currentIndexChanged.connect(lambda *_: (self._kind_changed(kind), self._touched()))
        shots.valueChanged.connect(self._touched)
        milestone.textChanged.connect(self._touched)
        due.changed.connect(self._touched)
        self._kind_changed(kind)
        self.seqs.blockSignals(False)
        if touch:
            self.seqs.editItem(self.seqs.item(row, 0))
            self._touched()

    def _kind_changed(self, combo):
        """Assignments: a shot per student (no count), their milestone is Due."""
        for row in range(self.seqs.rowCount()):
            if self.seqs.cellWidget(row, 1) is combo:
                assignment = combo.currentData() == sg_design.ASSIGNMENT
                shots, ms = self.seqs.cellWidget(row, 2), self.seqs.cellWidget(row, 3)
                shots.setSpecialValueText("1 per student" if assignment else "")
                if assignment:
                    shots.setValue(0)
                shots.setEnabled(not assignment)
                ms.setEnabled(not assignment)
                ms.setPlaceholderText(sg_design.DUE if assignment else "optional, e.g. Layout lock")
                if assignment:
                    ms.clear()

    def _add_milestone(self, ms, touch=True):
        row = self.miles.rowCount()
        self.miles.blockSignals(True)
        self.miles.insertRow(row)
        self.miles.setItem(row, 0, QtWidgets.QTableWidgetItem(ms.get("name") or ""))
        due = DateField(ms.get("due"))
        due.changed.connect(self._touched)
        self.miles.setCellWidget(row, 1, due)
        self.miles.blockSignals(False)
        if touch:
            self.miles.editItem(self.miles.item(row, 0))
            self._touched()

    def _remove(self, table):
        rows = sorted(set(i.row() for i in table.selectedIndexes()), reverse=True)
        if not rows and table.currentRow() >= 0:
            rows = [table.currentRow()]
        for row in rows:
            table.removeRow(row)
        if rows:
            self._touched()

    # -- saving, templates ---------------------------------------------------

    def _problems(self, design):
        problems = sg_design.validate(design)
        if problems:
            QtWidgets.QMessageBox.warning(self, _app(), "Fix the design first:\n\n" +
                                          "\n".join(problems))
        return problems

    def save(self):
        design = self.design()
        if self._problems(design):
            return False
        try:
            path = sg_design.save_design(self.h_root, self.film, design)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, _app(), "Couldn't save the design:\n%s" % e)
            return False
        self.dirty = False
        self._enable()
        self.log("Design saved in %s" % path)
        return True

    def _load_template(self):
        names = sg_design.template_names(self.h_root)
        if not names:
            QtWidgets.QMessageBox.information(self, _app(), "No templates on this H yet: design "
                                              "a project, then Save as template.")
            return
        name, ok = QtWidgets.QInputDialog.getItem(self, _app(), "Start from template:", names,
                                                  0, False)
        if not ok:
            return
        if (self.seqs.rowCount() or self.miles.rowCount()) and QtWidgets.QMessageBox.question(
                self, _app(), "Replace this design with %s? (Nothing on ShotGrid changes until "
                "Apply.)" % name) != QtWidgets.QMessageBox.Yes:
            return
        template = sg_design.load_template(self.h_root, name)
        template["due"] = self.due.value()      # the project's own date stays
        self.show_design(template)
        self._touched()
        self.log("Started from template %s: enter this project's dates, then Save / Apply." % name)

    def _save_template(self):
        design = self.design()
        if self._problems(design):
            return
        name, ok = QtWidgets.QInputDialog.getText(
            self, _app(), "Template name (shared with all staff on this H; dates aren't kept):",
            text=self.film or "")
        if not ok or not name.strip():
            return
        try:
            path = sg_design.template_path(self.h_root, name)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, _app(), str(e))
            return
        if os.path.exists(path) and QtWidgets.QMessageBox.question(
                self, _app(), "There's already a template called %s. Replace it?" % name) \
                != QtWidgets.QMessageBox.Yes:
            return
        sg_design.save_template(self.h_root, name, design, note="from %s" % self.film)
        self.log("Template saved: %s" % path)

    # -- Apply -----------------------------------------------------------------

    def apply(self):
        if not self.save():
            return
        self.apply_btn.setEnabled(False)
        self.log("\nComparing the design with ShotGrid...")
        self.run(_plan_job, self.project_id, self.design(), done=self._planned,
                 failed=self._failed, log=self.log)

    def _planned(self, p):
        self._enable()
        lines = sg_design.describe(p)
        if not sg_design.plan_size(p):
            self.log("ShotGrid already matches the design." +
                     ("\n" + "\n".join(lines) if lines else ""))
            if self.applied:
                self.applied()
            return
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(_app())
        box.setIcon(QtWidgets.QMessageBox.Question)
        box.setText("Put the design on ShotGrid?")
        box.setInformativeText("Only adds (assignment shots of students taken off are "
                               "omitted, never deleted). Details below.")
        box.setDetailedText("\n".join(lines))
        box.setStandardButtons(QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel)
        for line in lines:
            self.log("  " + line)
        if box.exec() != QtWidgets.QMessageBox.Yes:
            self.log("Not applied.")
            return
        self.apply_btn.setEnabled(False)
        self.run(_apply_job, self.project_id, p, done=self._applied, failed=self._failed,
                 log=self.log)

    def _applied(self, _):
        self._enable()
        self.log("Applied. Checking the film's folders...")
        if self.applied:
            self.applied()

    def _failed(self, message):
        self._enable()
        self.log("\n" + message)


def _plan_job(project_id, design, log):
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "apply the design (make sequences and shots)")
    return sg_design.plan(design, sg_design.shotgrid_state(sg, project_id), project_id)


def _apply_job(project_id, p, log):
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "apply the design (make sequences and shots)")
    sg_design.apply(sg, project_id, p, log=log)
