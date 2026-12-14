"""
pipingHot's People, Shots & assets and Edit tabs (PySide6). The work itself
is in sg_people, sg_shots and sg_edit (no Qt), so the student app can
share it. Every tab works on the project picked on the Project tab; ShotGrid and
disk work run off the window's thread (MainWindow.run). Anything that
writes asks first and says exactly what it will do.
"""

import json
import os

from PySide6 import QtCore, QtGui, QtWidgets

import h_sync
import sg_edit
import sg_movies
import sg_people
import sg_shots
import sg_signin
import sg_design
import sg_owners
import sheet_csv


def _app():
    return QtWidgets.QApplication.applicationName() or "pipingHot"


def _ask(parent, text):
    return QtWidgets.QMessageBox.question(parent, _app(), text) == QtWidgets.QMessageBox.Yes


def _warn(parent, text):
    QtWidgets.QMessageBox.warning(parent, _app(), text)


def _log_box():
    out = QtWidgets.QPlainTextEdit()
    out.setReadOnly(True)
    out.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
    out.setMaximumBlockCount(5000)
    return out


def _item(text, editable=False, data=None):
    item = QtWidgets.QTableWidgetItem("" if text is None else str(text))
    flags = item.flags()
    item.setFlags(flags | QtCore.Qt.ItemIsEditable if editable else flags & ~QtCore.Qt.ItemIsEditable)
    if data is not None:
        item.setData(QtCore.Qt.UserRole, data)
    return item


def _short(names, limit=12):
    names = list(names)
    return ", ".join(names[:limit]) + (" and %d more" % (len(names) - limit)
                                       if len(names) > limit else "")


class FilmBoundTab(QtWidgets.QWidget):
    """A tab working on the film picked on the Project tab: knows its H, film
    and ShotGrid project, has a status line and a log."""

    def __init__(self, run, settings):
        super().__init__()
        self.run, self.settings = run, settings
        self.h_root = self.film = self.project_id = None
        self.header = QtWidgets.QLabel()
        self.header.setWordWrap(True)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.out = _log_box()
        self._busy = False

    def set_film(self, h_root, film):
        self.h_root, self.film, self.project_id = h_root, film, None
        borrowed = None
        if film:
            try:
                self.project_id = h_sync.own_project_id(h_root, film)
            except RuntimeError as e:
                borrowed = str(e)
            except (OSError, ValueError, KeyError):
                pass
        if not film:
            self.header.setText("Pick a project on the Project tab first.")
        elif borrowed:
            self.header.setText(borrowed)
        elif not self.project_id:
            self.header.setText("%s has no ShotGrid project in its pipeline.json: set it up "
                                "on the Create tab." % film)
        else:
            self.header.setText("Film <b>%s</b> (ShotGrid project id %d)" % (film, self.project_id))
        self.film_changed()

    def film_changed(self):
        pass

    def load(self):
        pass

    def load_when_shown(self):
        """Load from ShotGrid now if the tab is showing, else when it's
        first shown (no ShotGrid calls for tabs nobody opens)."""
        self._stale = True
        if self.isVisible():
            self.showEvent(None)

    def showEvent(self, event):
        if event is not None:
            super().showEvent(event)
        if getattr(self, "_stale", False) and self.ready():
            self._stale = False
            self.load()

    def ready(self):
        return bool(self.project_id) and not self._busy

    def work(self, fn, *args, done=None, say="Working..."):
        """Run fn off the window's thread; the tab's buttons are off meanwhile."""
        self._busy = True
        self.update_buttons()
        self.status.setText(say)

        def finished(result):
            self._busy = False
            self.update_buttons()
            if done:
                done(result)

        def failed(message):
            self._busy = False
            self.update_buttons()
            self.out.appendPlainText("\n" + message)
            self.status.setText("Stopped: see the message below.")
        self.run(fn, *args, done=finished, failed=failed, log=self.out.appendPlainText)

    def update_buttons(self):
        pass


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

def load_people(project_id, log):
    """{"users": everyone on the site, "groups": the permission groups
    students can be given}."""
    sg = h_sync.connect()
    return {"users": sg_people.site_people(sg), "groups": sg_people.permission_groups(sg)}


def check_owner(project_id, what, log):
    """Refuses unless the signed-in person owns the project (or is a
    ShotGrid admin): sg_owners."""
    return sg_owners.require_owner(h_sync.connect(), project_id, what)


def save_people(project_id, add, remove, fill, groups, h_root, film, log):
    """groups: {user id: group (with "who", their name)} from
    sg_people.plan_groups: students added become Artists; owners set
    students' groups on the People tab (user 2026-12-07)."""
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "change the project's people")
    if groups:
        sg_people.set_groups(sg, groups)
        for g in groups.values():
            log("%s is now %s on ShotGrid." % (g.get("who") or "?", g["name"]))
    if fill:
        sg_people.apply_rmit_ids(sg, fill)
        for user, new, how in fill:
            log("RMIT ID %s for %s (%s)" % (new, user["name"], how))
    if add or remove:
        added, removed = sg_people.set_project_people(sg, project_id, add, remove)
        log("Added %d and took %d off the film's ShotGrid project." % (added, removed))
    if add or remove or fill:
        follow_students(sg, project_id, h_root, film, log)


def follow_students(sg, project_id, h_root, film, log):
    """Assignment shots follow the students on the project (decided
    2026-12-02): a shot each in every assignment for students added,
    Omitted for students taken off, restored when they're back."""
    try:
        design = sg_design.load_design(h_root, film)
    except (OSError, ValueError):
        return
    if not any(s["type"] == sg_design.ASSIGNMENT for s in design["sequences"]):
        return
    p = sg_design.plan(design, sg_design.shotgrid_state(sg, project_id), project_id,
                       only_students=True)
    for note in p["notes"]:
        log("Note: " + note)
    if sg_design.plan_size(p):
        sg_design.apply(sg, project_id, p, log=log)
    else:
        log("Assignment shots already match the students.")


class PeopleTab(FilmBoundTab):
    COLUMNS = ("On film", "Name", "ShotGrid login", "RMIT ID", "Group", "Note")

    def __init__(self, run, settings):
        super().__init__(run, settings)
        self.users, self.original, self.groups, self.group_boxes = [], {}, [], {}
        self.harvested = {}
        self.load_btn = QtWidgets.QPushButton("Load from ShotGrid")
        self.load_btn.clicked.connect(self.load)
        self.fill_btn = QtWidgets.QPushButton("Fill in RMIT IDs")
        self.fill_btn.setToolTip("Students' from their ShotGrid login. Staff's: type them in "
                                 "the RMIT ID column.")
        self.fill_btn.clicked.connect(self.fill)
        self.csv_btn = QtWidgets.QPushButton("Class list...")
        self.csv_btn.setToolTip("Tick everyone on a class list (Excel or CSV; or drop it on "
                                "this tab) and save a CSV of who isn't on ShotGrid yet, for "
                                "the ShotGrid site's People page.")
        self.csv_btn.clicked.connect(self.class_list)
        self.add_btn = QtWidgets.QPushButton("Add person...")
        self.add_btn.setToolTip("Add someone on the ShotGrid site to this project: type "
                                "their RMIT ID, login, email or name. Asks first.")
        self.add_btn.clicked.connect(self.add_person)
        self.remove_btn = QtWidgets.QPushButton("Remove")
        self.remove_btn.setToolTip("Take the selected people off this project on ShotGrid "
                                   "(asks first; assignment shots are omitted, never deleted).")
        self.remove_btn.clicked.connect(self.remove_people)
        self.save_btn = QtWidgets.QPushButton("Save changes")
        self.save_btn.clicked.connect(self.save)

        self.table = QtWidgets.QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._changed)


        bar = QtWidgets.QHBoxLayout()
        for w in (self.load_btn, self.add_btn, self.remove_btn, self.fill_btn, self.csv_btn):
            bar.addWidget(w)
        bar.addStretch()
        bar.addWidget(self.save_btn)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(
            "Who's on this project's ShotGrid project, and their RMIT IDs (their pipe login).\n"
            "Add person adds anyone on the ShotGrid site; Remove (or untick) takes them off; "
            "type staff RMIT IDs.\nDrop a class list (Excel or CSV) here to tick everyone "
            "on it. Who isn't on ShotGrid yet goes in a CSV you save,\nto upload on the "
            "ShotGrid site's People page (only the site can add new people)."))
        lay.addWidget(self.header)
        lay.addLayout(bar)
        lay.addWidget(self.status)
        lay.addWidget(self.table, 3)
        lay.addWidget(self.out, 1)
        self.setAcceptDrops(True)
        for w in (self.out, self.table):    # pass dropped files to the tab
            w.setAcceptDrops(False)
        self.update_buttons()

    def film_changed(self):
        self.users = []
        self.table.setRowCount(0)
        self.status.setText("")
        self.update_buttons()
        self.load_when_shown()

    def update_buttons(self):
        on = self.ready()
        self.load_btn.setEnabled(on)
        # Add person works at any stage (user 2026-12-02): it loads first if
        # it has to, and says why if the project can't have people yet.
        self.add_btn.setEnabled(not self._busy)
        self.csv_btn.setEnabled(not self._busy)         # loads first, like Add person
        for b in (self.remove_btn, self.fill_btn, self.save_btn):
            b.setEnabled(on and bool(self.users))

    # -- table -------------------------------------------------------------

    def load(self):
        if self.ready():
            self.work(load_people, self.project_id, done=self._loaded,
                      say="Loading people from ShotGrid...")

    def _loaded(self, data):
        users = self.users = data["users"]
        self.groups = data["groups"]
        self.original, self.group_boxes = {}, {}
        # Students with an empty RMIT ID field: their number from their
        # login / email, shown straight away and saved with the next Save
        # (user 2026-12-07: Jax's wasn't listed). {user id: s1234567}
        self.harvested = {}
        self.table.blockSignals(True)
        self.table.setRowCount(0)          # drops the old rows' group boxes
        self.table.setRowCount(len(users))
        for row, user in enumerate(users):
            on = sg_people.on_project(user, self.project_id)
            rmit = sg_people.normal_id(user.get("sg_rmit_id")) or (user.get("sg_rmit_id") or "")
            self.original[user["id"]] = (on, rmit)
            if not rmit and sg_people.student_id_of(user):
                self.harvested[user["id"]] = sg_people.student_id_of(user)
            check = _item("", data=user["id"])
            check.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
            check.setCheckState(QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
            self.table.setItem(row, 0, check)
            self.table.setItem(row, 1, _item(user.get("name")))
            self.table.setItem(row, 2, _item(user.get("login")))
            self.table.setItem(row, 3, _item(rmit or self.harvested.get(user["id"], ""),
                                             editable=True))
            self.table.setItem(row, 4, _item(sg_people.group_name(user)))
            if sg_people.is_student(user) and self.groups:
                self._group_box(row, user)
            self.table.setItem(row, 5, _item(""))
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self._notes()
        self._filter()
        on = sum(1 for v in self.original.values() if v[0])
        self.status.setText("%d people on this project. Add person adds anyone else on the "
                            "ShotGrid site." % on)
        self.update_buttons()

    def _group_box(self, row, user):
        """Students' group, set by the project's owners (user 2026-12-07);
        staff's is left to the site."""
        box = QtWidgets.QComboBox()
        have = sg_people.group_name(user)
        for g in self.groups:
            box.addItem(g["name"], g)
        if have and box.findText(have) < 0:     # e.g. Admin: shown, never offered
            box.insertItem(0, have, None)
        box.setCurrentIndex(max(0, box.findText(have)) if have else 0)
        box.setToolTip("This student's permission group on ShotGrid (site-wide). Students "
                       "added to a project become Artists; owners can change it here, then "
                       "Save changes.")
        box.currentIndexChanged.connect(lambda _: self._notes())
        self.table.setCellWidget(row, 4, box)
        self.group_boxes[user["id"]] = box

    def _chosen_groups(self):
        """{user id: group} for the students whose group box was changed."""
        by_id = dict((u["id"], u) for u in self.users)
        out = {}
        for uid, box in self.group_boxes.items():
            g = box.currentData()
            if g and g["name"] != sg_people.group_name(by_id[uid]):
                out[uid] = g
        return out

    def _groups_to_set(self, add):
        """What Save sets: chosen groups, and Artist for students added."""
        name = dict((u["id"], u["name"]) for u in self.users)
        plan = sg_people.plan_groups(self.users, add, self._chosen_groups(), self.groups)
        return dict((uid, dict(g, who=name[uid])) for uid, g in plan.items())

    def _row_of(self, user_id):
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0).data(QtCore.Qt.UserRole) == user_id:
                return row
        return -1

    def _state(self):
        """{user id: (ticked, RMIT ID text)} as the table shows now."""
        return dict((self.table.item(r, 0).data(QtCore.Qt.UserRole),
                     (self.table.item(r, 0).checkState() == QtCore.Qt.Checked,
                      self.table.item(r, 3).text().strip()))
                    for r in range(self.table.rowCount()))

    def _changed(self, item):
        self._notes()
        if item.column() == 0:
            self._filter()

    def _notes(self):
        """Say per person what Save will do, and what's wrong."""
        state = self._state()
        typed = dict((uid, rmit) for uid, (_, rmit) in state.items()
                     if rmit != self.original[uid][1])
        plan = sg_people.plan_rmit_ids(self.users, typed)
        filled = dict((u["id"], new) for u, new, _ in plan["fill"])
        clash = set(u["id"] for us in plan["clashes"].values() for u in us)
        bad = set(u["id"] for u, _ in plan["bad"])
        missing = set(u["id"] for u in plan["missing"])
        groups = self._groups_to_set([uid for uid, (on, _) in state.items()
                                      if on and not self.original[uid][0]])
        bold = QtGui.QFont()
        bold.setBold(True)
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            uid = self.table.item(row, 0).data(QtCore.Qt.UserRole)
            on, _ = state[uid]
            notes = []
            if on != self.original[uid][0]:
                notes.append("will be added to the film" if on else "will be taken off the film")
            if uid in groups:
                notes.append("will be %s" % groups[uid]["name"])
            if uid in bad:
                notes.append("not an RMIT ID (s1234567 / e123456)")
            elif uid in clash:
                notes.append("RMIT ID clashes with someone else's")
            elif uid in filled and uid in typed and typed[uid] == self.harvested.get(uid):
                notes.append("RMIT ID from their email: Save keeps it")
            elif uid in filled and uid in typed:
                notes.append("RMIT ID will be saved")
            elif uid in missing:
                notes.append("no RMIT ID: type it in" if on else "no RMIT ID")
            note = self.table.item(row, 5)
            note.setText("; ".join(notes))
            changed = bool(notes) and uid not in missing
            for col in (1, 3, 5):
                self.table.item(row, col).setFont(bold if changed else QtGui.QFont())
        self.table.blockSignals(False)

    def _filter(self):
        """Only the project's people (and anyone ticked to join it): the
        rest of the site is reached with Add person (user 2026-12-02)."""
        state = self._state()
        for row in range(self.table.rowCount()):
            uid = self.table.item(row, 0).data(QtCore.Qt.UserRole)
            self.table.setRowHidden(row, not (state[uid][0] or self.original[uid][0]))

    # -- actions -------------------------------------------------------------

    def _ok_to_change_ids(self, fill):
        """An RMIT ID names every publish its person makes: changing one they
        have published under splits their work across two folders on H (the
        old ones stay where they are). Say so and ask (user 2026-12-09)."""
        changing = [(u, new) for u, new, _ in fill
                    if sg_people.normal_id(u.get("sg_rmit_id"))
                    and sg_people.normal_id(u.get("sg_rmit_id")) != new]
        if not changing:
            return True
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            sg = h_sync.connect()
            published = [(u, new) for u, new in changing
                         if sg_people.has_publishes(sg, u["sg_rmit_id"])]
        except Exception as e:      # noqa: BLE001 (can't check: say so, ask anyway)
            published, unknown = [], str(e)
        else:
            unknown = None
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not published and not unknown:
            return True
        listed = changing if unknown else published
        names = "\n  ".join("%s: %s -> %s" % (u["name"], u["sg_rmit_id"], new)
                            for u, new in listed)
        if unknown:
            text = "Couldn't check whether these people have published (%s):\n  %s" % (
                unknown, names)
        else:
            text = "These people have already published under their RMIT ID:\n  %s" % names
        return _ask(self, text + "\n\nTheir publishes so far stay in folders named after the "
                    "old ID; everything from now on goes under the new one, so their work is "
                    "split in two. Only change it to fix a mistake.\n\nChange it anyway?")

    def fill(self):
        """Students' RMIT IDs from their logins into the table (saved on Save)."""
        count = 0
        self.table.blockSignals(True)
        for user in self.users:
            row = self._row_of(user["id"])
            cell = self.table.item(row, 3)
            sid = sg_people.student_id_of(user)
            if sid and not cell.text().strip():
                cell.setText(sid)
                count += 1
        self.table.blockSignals(False)
        self._notes()
        staff = [u["name"] for u in self.users if not self.table.item(self._row_of(u["id"]), 3)
                 .text().strip() and sg_people.on_project(u, self.project_id)]
        self.status.setText("Filled %d student RMIT ID(s) from their logins (Save to keep them)."
                            % count + ("  Still blank on this film: %s: type theirs in."
                                       % _short(staff) if staff else ""))

    def _tick(self, user_ids, on):
        self.table.blockSignals(True)
        for uid in user_ids:
            self.table.item(self._row_of(uid), 0).setCheckState(
                QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
        self.table.blockSignals(False)
        self._notes()
        self._filter()

    def add_person(self):
        if not self.project_id:
            _warn(self, self.header.text() if self.film else
                  "Pick a project on the Project tab first.")
            return
        text, ok = QtWidgets.QInputDialog.getText(
            self, _app(), "Add to this project: RMIT ID, ShotGrid login, email or name")
        if not ok or not text.strip():
            return
        if not self.users:          # not loaded yet: load, then add
            self.work(load_people, self.project_id,
                      done=lambda users: (self._loaded(users), self._add(text)),
                      say="Loading people from ShotGrid...")
            return
        self._add(text)

    def _add(self, text):
        found = sg_people.find_people(self.users, text)
        if not found:
            _warn(self, "No one on the ShotGrid site matches '%s'.\n\nNew people are added on "
                  "the ShotGrid website (People page): add them there, or drop a class list "
                  "here to make a CSV for its import. Then Load here and add them."
                  % text.strip())
            return
        if len(found) > 1:
            labels = ["%s  (%s)" % (u.get("name"), u.get("login")) for u in found]
            pick, ok = QtWidgets.QInputDialog.getItem(
                self, _app(), "More than one person matches '%s':" % text.strip(), labels, 0,
                False)
            if not ok:
                return
            found = [found[labels.index(pick)]]
        user = found[0]
        row = self._row_of(user["id"])
        if self.original[user["id"]][0]:
            self._tick([user["id"]], True)
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, 1))
            self.status.setText("%s is already on this project." % user["name"])
            return
        # Add and Remove act straight away, after one question (user
        # 2026-12-02: Remove that only unticked looked like it did nothing).
        if self._unsaved():
            _warn(self, "Save changes (or Load from ShotGrid to drop them) first: adding "
                  "%s reloads the list." % user["name"])
            return
        groups = self._groups_to_set([user["id"]])
        if not _ask(self, "Add %s to this project on ShotGrid now?\n\nIf they're a student, "
                    "they get a shot in every assignment.%s" % (user["name"], (
                        "\n\nAs a student they'll be set to %s (from %s)."
                        % (groups[user["id"]]["name"], sg_people.group_name(user) or "no group"))
                        if user["id"] in groups else "")):
            return
        # Their student number from their email goes on too (if the field's empty).
        fill = ([(user, self.harvested[user["id"]], "from their email")]
                if user["id"] in self.harvested else [])
        self.out.appendPlainText("\nAdding %s..." % user["name"])
        self.work(save_people, self.project_id, [user["id"]], [], fill, groups, self.h_root,
                  self.film,
                  done=lambda _: (self.out.appendPlainText("Added %s." % user["name"]),
                                  self.load()),
                  say="Adding %s on ShotGrid..." % user["name"])

    def _edited(self, uid, value):
        """True if the row was changed by hand: a student's number read from
        their email (self.harvested) doesn't count, it's saved whenever."""
        on, rmit = self.original[uid]
        if uid in self.harvested and value == (on, self.harvested[uid]):
            return False
        return value != self.original[uid]

    def _unsaved(self, ignore=()):
        """True if ticks / RMIT IDs were changed and not saved (Add and
        Remove reload the list, which would lose them)."""
        return bool(self._chosen_groups()) or any(
            uid not in ignore and self._edited(uid, value)
            for uid, value in self._state().items())

    def _selected_on_project(self):
        """The selected people who are on the project now (whatever their
        tick: clicking a row's tick box to select it unticks it)."""
        rows = sorted(set(i.row() for i in self.table.selectedIndexes()
                          if not self.table.isRowHidden(i.row())))
        uids = [self.table.item(r, 0).data(QtCore.Qt.UserRole) for r in rows]
        return [u for u in uids if self.original[u][0]]

    def remove_people(self):
        uids = self._selected_on_project()
        if not uids:
            _warn(self, "Select the people to take off this project first (click their names).")
            return
        state = self._state()
        if self._chosen_groups() or any(
                self._edited(uid, value) and not (uid in uids and value[1] in (
                    self.original[uid][1], self.harvested.get(uid)))
                for uid, value in state.items()):
            _warn(self, "Save changes (or Load from ShotGrid to drop them) first: Remove "
                  "reloads the list.")
            return
        name = dict((u["id"], u["name"]) for u in self.users)
        if not _ask(self, "Take %s off this project on ShotGrid now?\n\nStudents' assignment "
                    "shots are omitted, never deleted; their work on H stays."
                    % _short(name[u] for u in uids)):
            return
        self.out.appendPlainText("\nTaking %s off..." % _short(name[u] for u in uids))
        self.work(save_people, self.project_id, [], uids, [], {}, self.h_root, self.film,
                  done=lambda _: (self.out.appendPlainText("Done."), self.load()),
                  say="Taking %d off the project on ShotGrid..." % len(uids))

    # -- class lists: Class list... or drop a spreadsheet (user 2026-12-03) --

    @staticmethod
    def class_lists_in(paths):
        return [p for p in paths
                if os.path.splitext(p)[1].lower() in sg_people.CLASS_LIST_TYPES + (".xls",)]

    def _urls(self, event):
        return [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls()
                if u.isLocalFile()]

    def dragEnterEvent(self, event):
        if not self._busy and self.class_lists_in(self._urls(event)):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = self.class_lists_in(self._urls(event))
        if self._busy or not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        if len(paths) > 1:
            _warn(self, "Drop one class list at a time.")
            return
        self.read_list(paths[0])

    def class_list(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Class list", self.settings.value("class_list_dir", ""),
            "Class lists (*.xlsx *.xlsm *.csv *.txt);;All files (*)")
        if path:
            self.read_list(os.path.normpath(path))

    def read_list(self, path):
        """Ticks everyone on the class list who's on ShotGrid; the rest go in
        a CSV for ShotGrid's People Import, saved where staff choose."""
        if not self.project_id:
            _warn(self, self.header.text() if self.film else
                  "Pick a project on the Project tab first.")
            return
        self.settings.setValue("class_list_dir", os.path.dirname(path))
        try:
            students = sg_people.read_class_list(path)
        except sheet_csv.SheetError as e:
            _warn(self, str(e))
            return
        except (OSError, UnicodeDecodeError) as e:
            _warn(self, "Couldn't read %s:\n%s" % (path, e))
            return
        if not students:
            _warn(self, "No student numbers (s1234567 or 1234567) found in %s." % path)
            return
        # Owners only (sg_owners): checked before anything is ticked or saved.
        self.work(check_owner, self.project_id, "read a class list onto it",
                  done=lambda _: self._class_list_owned(path, students),
                  say="Checking you own this project...")

    def _class_list_owned(self, path, students):
        if not self.users:          # not loaded yet: load, then read it
            self.work(load_people, self.project_id,
                      done=lambda users: (self._loaded(users), self._match_list(path, students)),
                      say="Loading people from ShotGrid...")
            return
        self._match_list(path, students)

    def csv_path(self, class_list, count):
        """Where to save a class list's CSV for ShotGrid (staff choose; None
        if cancelled)."""
        folder = self.settings.value("people_csv_dir", "") or os.path.dirname(class_list)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save the CSV of the %d not on ShotGrid yet" % count,
            os.path.join(folder, sg_people.people_csv_name(class_list)), "CSV (*.csv)")
        if path:
            self.settings.setValue("people_csv_dir", os.path.dirname(path))
        return os.path.normpath(path) if path else None

    def _match_list(self, path, students):
        match = sg_people.match_class_list(students, self.users, self.project_id)
        self.table.blockSignals(True)
        for _, user in match["matched"]:
            self.table.item(self._row_of(user["id"]), 0).setCheckState(QtCore.Qt.Checked)
        self.table.blockSignals(False)
        lines = ["%s: %d students." % (os.path.basename(path), len(students)),
                 "%d are on ShotGrid: ticked for this project." % len(match["matched"])]
        if match["not_on_site"]:
            made = self.csv_path(path, len(match["not_on_site"]))
            if made:
                try:
                    sg_people.new_people_csv(match["not_on_site"], made)
                except OSError as e:
                    made = None
                    self.out.appendPlainText("Couldn't write the CSV for ShotGrid: %s" % e)
            lines.append("\n%d aren't on ShotGrid yet:\n  %s\n\n%s"
                         % (len(match["not_on_site"]), _short(
                             ("%s %s" % (s["id"], s["name"])).strip()
                             for s in match["not_on_site"]),
                            "Their CSV is saved:\n  %s\n\nUpload it on the ShotGrid site's "
                            "People page (each one gets an invite and uses a seat), then Load "
                            "here and tick them." % made if made else
                            "No CSV saved: read the list again to save one."))
            self.out.appendPlainText("Not on ShotGrid yet (from %s):\n%s%s" % (
                os.path.basename(path), "\n".join("  %s  %s  %s" % (s["id"], s["name"], s["email"])
                                                  for s in match["not_on_site"]),
                "\nCSV for ShotGrid's People Import: %s" % made if made else ""))
        if match["not_in_list"]:
            names = [u["name"] for u in match["not_in_list"]]
            lines.append("\n%d students on this project aren't on the list:\n  %s\n\nUntick them "
                         "(take them off the project when you Save)?"
                         % (len(names), _short(names)))
            if _ask(self, "\n".join(lines)):
                self.table.blockSignals(True)
                for user in match["not_in_list"]:
                    self.table.item(self._row_of(user["id"]), 0).setCheckState(QtCore.Qt.Unchecked)
                self.table.blockSignals(False)
        else:
            QtWidgets.QMessageBox.information(self, _app(), "\n".join(lines))
        self._notes()
        self._filter()
        self.status.setText("Class list read: check the ticks, then Save changes.")

    def save(self):
        state = self._state()
        add = [uid for uid, (on, _) in state.items() if on and not self.original[uid][0]]
        remove = [uid for uid, (on, _) in state.items() if not on and self.original[uid][0]]
        typed = dict((uid, rmit) for uid, (_, rmit) in state.items()
                     if rmit != self.original[uid][1])
        plan = sg_people.plan_rmit_ids(self.users, typed)
        if plan["bad"]:
            _warn(self, "These aren't RMIT IDs (s1234567 or e123456):\n  %s" % _short(
                "%s: %s" % (u["name"], t) for u, t in plan["bad"]))
            return
        if plan["clashes"]:
            _warn(self, "Two people can't share an RMIT ID. Fix these first:\n  %s" % "\n  ".join(
                "%s: %s" % (sid, ", ".join(u["name"] for u in us))
                for sid, us in sorted(plan["clashes"].items())))
            return
        fill = [f for f in plan["fill"] if f[0]["id"] in typed]
        name = dict((u["id"], u["name"]) for u in self.users)
        if not self._ok_to_change_ids(fill):
            return
        lines = []
        if add:
            lines.append("Add to the film: %s" % _short(name[i] for i in add))
        if remove:
            lines.append("Take off the film: %s" % _short(name[i] for i in remove))
        if fill:
            lines.append("RMIT IDs: %s" % _short("%s %s" % (u["name"], new) for u, new, _ in fill))
        groups = self._groups_to_set(add)
        if groups:
            lines.append("Permission groups (site-wide): %s" % _short(
                "%s %s" % (g["who"], g["name"]) for _, g in sorted(groups.items())))
        if not lines:
            self.status.setText("Nothing to save.")
            return
        if not _ask(self, "Change ShotGrid?\n\n" + "\n\n".join(lines) +
                    "\n\nStudents added become Artists unless you picked another group; "
                    "staff's groups stay as they are. Assignment shots follow: "
                    "students added get one in every assignment; students taken off have "
                    "theirs omitted (never deleted)."):
            return
        self.out.appendPlainText("\nSaving...")
        self.work(save_people, self.project_id, add, remove, fill, groups, self.h_root,
                  self.film, done=lambda _: (self.out.appendPlainText("Saved."), self.load()),
                  say="Saving to ShotGrid...")


# ---------------------------------------------------------------------------
# Shots & assets
# ---------------------------------------------------------------------------

def load_contents(project_id, h_root, film, log):
    sg = h_sync.connect()
    data = sg_shots.contents(sg, project_id)
    users = sg_people.site_people(sg)
    data["people"] = [u for u in users if sg_people.on_project(u, project_id)]
    data["design"] = film_design(h_root, film)
    return data


def film_design(h_root, film):
    """The film's saved design (Project tab), or None if it has none:
    then shots get every NWF shot's Tasks and assets asset_tasks.py's."""
    try:
        with open(os.path.join(h_root, film, h_sync.FILM_CONFIG), "r") as f:
            raw = json.load(f).get("design")
    except (OSError, ValueError):
        return None
    return sg_design.normal(raw) if raw else None


def make_shots(project_id, sequence, codes, names, log):
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "make shots")
    sg_shots.create_shots(sg, project_id, sequence, codes, log=log, names=names)


def make_assets(project_id, asset_type, names, allowed, log):
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "make assets")
    sg_shots.create_assets(sg, project_id, asset_type, names, log=log, allowed=allowed)


def omit_shots(shot_ids, restore, log):
    count = sg_design.omit_shots(h_sync.connect(), shot_ids, restore=restore)
    log("%s %d shot(s)." % ("Restored" if restore else "Omitted", count))


def make_missing_tasks(project_id, shot_todo, asset_todo, log):
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "make Tasks")
    sg_shots.create_tasks(sg, project_id, shot_todo, "Shot", log=log)
    sg_shots.create_tasks(sg, project_id, asset_todo, "Asset", log=log)


def assign_tasks(task_ids, user_ids, remove, log):
    count = sg_shots.assign(h_sync.connect(), task_ids, user_ids, remove=remove)
    log("%s %d Task(s)." % ("Unassigned on" if remove else "Assigned", count))


class ShotsTab(FilmBoundTab):

    def __init__(self, run, settings):
        super().__init__(run, settings)
        self.data = None
        self.load_btn = QtWidgets.QPushButton("Load from ShotGrid")
        self.load_btn.clicked.connect(self.load)

        # New shots
        self.sequence = QtWidgets.QComboBox()
        self.sequence.setEditable(True)
        self.sequence.setMinimumWidth(120)
        self.first = QtWidgets.QSpinBox()
        self.first.setRange(0, 9990)
        self.first.setValue(10)
        self.count = QtWidgets.QSpinBox()
        self.count.setRange(1, 999)
        self.count.setValue(10)
        self.step = QtWidgets.QSpinBox()
        self.step.setRange(1, 1000)
        self.step.setValue(10)
        self.shot_preview = QtWidgets.QLabel()
        self.shot_preview.setWordWrap(True)
        self.shots_btn = QtWidgets.QPushButton("Create shots")
        self.shots_btn.clicked.connect(self.create_shots)
        for w in (self.first, self.count, self.step):
            w.valueChanged.connect(self._preview)
        self.sequence.editTextChanged.connect(self._preview)
        self.shot_tasks = QtWidgets.QLabel()
        self.shot_tasks.setWordWrap(True)
        shots_box = QtWidgets.QGroupBox("New shots in a film sequence (assignment shots follow "
                                        "the students)")
        form = QtWidgets.QFormLayout(shots_box)
        form.addRow("Sequence:", self.sequence)
        form.addRow(self.shot_tasks)
        nums = QtWidgets.QHBoxLayout()
        for label, w in (("First", self.first), ("How many", self.count), ("Every", self.step)):
            nums.addWidget(QtWidgets.QLabel(label))
            nums.addWidget(w)
        form.addRow(nums)
        form.addRow(self.shot_preview)
        form.addRow(self.shots_btn)

        # New assets
        self.asset_type = QtWidgets.QComboBox()
        self.asset_type.addItems(sg_shots.ASSET_TYPES)
        self.asset_names = QtWidgets.QPlainTextEdit()
        self.asset_names.setPlaceholderText("One name per line, e.g.\nScout\nBackpack")
        self.asset_names.setMaximumHeight(90)
        self.asset_names.textChanged.connect(self._preview)
        self.asset_preview = QtWidgets.QLabel()
        self.asset_preview.setWordWrap(True)
        self.assets_btn = QtWidgets.QPushButton("Create assets")
        self.assets_btn.clicked.connect(self.create_assets)
        self.asset_type.currentIndexChanged.connect(self._preview)
        assets_box = QtWidgets.QGroupBox("New assets (with their department Tasks)")
        form = QtWidgets.QFormLayout(assets_box)
        form.addRow("Type:", self.asset_type)
        form.addRow("Names:", self.asset_names)
        form.addRow(self.asset_preview)
        form.addRow(self.assets_btn)

        # Missing Tasks
        self.tasks_note = QtWidgets.QLabel()
        self.tasks_note.setWordWrap(True)
        self.tasks_btn = QtWidgets.QPushButton("Make missing Tasks")
        self.tasks_btn.clicked.connect(self.make_tasks)
        tasks_box = QtWidgets.QGroupBox("Missing Tasks (shots and assets ShotGrid already has)")
        tl = QtWidgets.QVBoxLayout(tasks_box)
        tl.addWidget(self.tasks_note)
        tl.addWidget(self.tasks_btn)

        # Assign
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("Filter, e.g. SEQ010 or Lighting or Scout")
        self.filter.textChanged.connect(self._filter_tasks)
        self.task_table = QtWidgets.QTableWidget(0, 3)
        self.task_table.setHorizontalHeaderLabels(("Shot / asset", "Task", "Assigned to"))
        self.task_table.verticalHeader().setVisible(False)
        self.task_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.task_table.horizontalHeader().setStretchLastSection(True)
        self.task_table.setSortingEnabled(True)
        self.task_table.itemSelectionChanged.connect(self.update_buttons)
        self.person = QtWidgets.QComboBox()
        self.person.setMinimumWidth(160)
        self.assign_btn = QtWidgets.QPushButton("Assign")
        self.assign_btn.clicked.connect(lambda: self.assign(False))
        self.unassign_btn = QtWidgets.QPushButton("Unassign")
        self.unassign_btn.clicked.connect(lambda: self.assign(True))
        self.omit_btn = QtWidgets.QPushButton("Omit shot(s)")
        self.omit_btn.setToolTip("Takes the selected rows' shots out of the film (status Omit). "
                                 "Never deletes: Restore brings them back.")
        self.omit_btn.clicked.connect(lambda: self.omit(False))
        self.restore_btn = QtWidgets.QPushButton("Restore shot(s)")
        self.restore_btn.clicked.connect(lambda: self.omit(True))
        assign_box = QtWidgets.QGroupBox("Assign Tasks, omit shots (select rows; pick someone on "
                                         "the film to assign)")
        al = QtWidgets.QVBoxLayout(assign_box)
        al.addWidget(self.filter)
        al.addWidget(self.task_table, 1)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.person, 1)
        row.addWidget(self.assign_btn)
        row.addWidget(self.unassign_btn)
        al.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        row.addStretch()
        row.addWidget(self.omit_btn)
        row.addWidget(self.restore_btn)
        al.addLayout(row)

        left = QtWidgets.QVBoxLayout()
        left.addWidget(shots_box)
        left.addWidget(assets_box)
        left.addWidget(tasks_box)
        left.addStretch()
        body = QtWidgets.QHBoxLayout()
        body.addLayout(left, 2)
        body.addWidget(assign_box, 3)
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self.load_btn)
        bar.addWidget(self.status, 1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(
            "Makes sequences, shots, assets and their Tasks on the film's ShotGrid project, and "
            "assigns Tasks. Only adds: nothing on ShotGrid is renamed or removed.\nThen Film "
            "folders > Check builds their folders on H."))
        lay.addWidget(self.header)
        lay.addLayout(bar)
        lay.addLayout(body, 3)
        lay.addWidget(self.out, 1)
        self._preview()
        self.update_buttons()

    def film_changed(self):
        self.data = None
        self.task_table.setRowCount(0)
        self.person.clear()
        self.sequence.clear()
        self.tasks_note.setText("")
        self.status.setText("")
        self.update_buttons()
        self.load_when_shown()

    def update_buttons(self):
        on = self.ready() and self.data is not None
        self.load_btn.setEnabled(self.ready())
        self.shots_btn.setEnabled(on and bool(self._shot_plan()[0]))
        self.assets_btn.setEnabled(on and bool(self._asset_plan()[0]))
        self.tasks_btn.setEnabled(on and bool(self._task_plan()[0] or self._task_plan()[1]))
        selected = bool(self.task_table.selectionModel().selectedRows())
        self.assign_btn.setEnabled(on and selected and self.person.count() > 0)
        self.unassign_btn.setEnabled(on and selected and self.person.count() > 0)
        shots = self._selected_shots() if on and selected else []
        self.omit_btn.setEnabled(any(s.get("sg_status_list") != sg_design.OMITTED for s in shots))
        self.restore_btn.setEnabled(any(s.get("sg_status_list") == sg_design.OMITTED
                                        for s in shots))

    # -- the film's design ---------------------------------------------------

    def _design(self):
        return (self.data or {}).get("design")

    def _names(self):
        """The shot Task names: the design's, or None (every NWF shot's)."""
        return sg_design.shot_tasks(self._design()) if self._design() else None

    def _allowed(self):
        return sg_design.asset_task_names(self._design()) if self._design() else None

    def _assignments(self):
        """Names (lower case) of the assignment sequences: in the design or
        marked Assignment on ShotGrid."""
        names = set(s["name"].lower() for s in (self._design() or {}).get("sequences", [])
                    if s["type"] == sg_design.ASSIGNMENT)
        names.update(s["code"].lower() for s in (self.data or {}).get("sequences", [])
                     if s.get("sg_sequence_type") == sg_design.TYPE_VALUES[sg_design.ASSIGNMENT])
        return names

    def load(self):
        if self.ready():
            self.work(load_contents, self.project_id, self.h_root, self.film, done=self._loaded,
                      say="Loading the film from ShotGrid...")

    def _loaded(self, data):
        self.data = data
        current = self.sequence.currentText()
        self.sequence.blockSignals(True)
        self.sequence.clear()
        self.sequence.addItems([s["code"] for s in data["sequences"]])
        self.sequence.setEditText(current or (data["sequences"][-1]["code"]
                                              if data["sequences"] else "SEQ010"))
        self.sequence.blockSignals(False)
        self.person.clear()
        for u in sorted(data["people"], key=lambda u: (u.get("name") or "").lower()):
            self.person.addItem("%s  (%s)" % (u["name"], u.get("sg_rmit_id") or u.get("login")),
                                u["id"])
        self._fill_tasks()
        self.status.setText("%d sequences, %d shots, %d assets, %d Tasks; %d people on the film."
                            % (len(data["sequences"]), len(data["shots"]), len(data["assets"]),
                               len(data["tasks"]), len(data["people"])))
        self._preview()

    # -- plans --------------------------------------------------------------

    def _shot_plan(self):
        try:
            codes = sg_shots.shot_codes(self.sequence.currentText().strip(), self.first.value(),
                                        self.count.value(), self.step.value())
        except ValueError as e:
            return [], [], str(e)
        new, have = sg_shots.plan_shots(codes, (self.data or {}).get("shots", []))
        return new, have, ""

    def _asset_plan(self):
        names = sg_shots.asset_names(self.asset_names.toPlainText())
        new, have = sg_shots.plan_assets(names, (self.data or {}).get("assets", []))
        return new, have

    def _task_plan(self):
        if not self.data:
            return [], []
        return (sg_shots.plan_shot_tasks(self.data["shots"], self.data["tasks"], self._names()),
                sg_shots.plan_asset_tasks(self.data["assets"], self.data["tasks"],
                                          self._allowed()))

    def _preview(self):
        new, have, error = self._shot_plan()
        if self.sequence.currentText().strip().lower() in self._assignments():
            new, error = [], ("%s is an assignment: its shots are one per student, made from the "
                              "People tab and Project > Apply." % self.sequence.currentText())
        self.shot_tasks.setText("Each gets: %s%s." % (
            ", ".join(sg_shots.task_names(self._names())),
            "" if self._design() else " (no saved design: every NWF shot's Tasks)"))
        self.shot_preview.setText(error or ("Makes %s" % _short(new, 6) if new else "") +
                                  ("%sAlready on ShotGrid (left alone): %s" % (
                                      "\n" if new else "", _short(have, 6)) if have else ""))
        new, have = self._asset_plan()
        self.asset_preview.setText(("Makes %d %s(s)" % (len(new), self.asset_type.currentText()
                                                         .lower()) if new else "") +
                                   ("%sAlready on ShotGrid: %s" % ("\n" if new else "",
                                                                   _short(have, 6))
                                    if have else ""))
        shot_todo, asset_todo = self._task_plan()
        if self.data is not None:
            self.tasks_note.setText(
                "Every shot and asset has its Tasks." if not (shot_todo or asset_todo) else
                "Missing: %d shot Task(s) on %d shot(s), %d asset Task(s) on %d asset(s)." % (
                    len(shot_todo), len(set(s["id"] for s, _ in shot_todo)),
                    len(asset_todo), len(set(a["id"] for a, _ in asset_todo))))
        self.update_buttons()

    # -- actions ------------------------------------------------------------

    def create_shots(self):
        new, have, _ = self._shot_plan()
        seq = self.sequence.currentText().strip()
        if seq.lower() in self._assignments():
            return
        known = [s["code"] for s in self.data["sequences"]]
        names = sg_shots.task_names(self._names())
        if not new or not _ask(self, "Make %d shot(s) in %s%s on ShotGrid?\n\n%s\n\nEach gets "
                               "its Tasks: %s." % (len(new), seq, "" if seq in known else
                                                   " (a new sequence)", _short(new),
                                                   ", ".join(names))):
            return
        self.work(make_shots, self.project_id, seq, new, names, done=self._made,
                  say="Making shots...")

    def create_assets(self):
        new, _ = self._asset_plan()
        kind = self.asset_type.currentText()
        allowed = self._allowed()
        tasks = [t for t in asset_tasks_for(kind) if allowed is None or t in allowed]
        if not new or not _ask(self, "Make %d %s asset(s) on ShotGrid?\n\n%s\n\n%s" % (
                len(new), kind, _short(new),
                "Each gets its Tasks: %s." % ", ".join(tasks) if tasks else
                "%s assets get no department Tasks." % kind)):
            return
        self.work(make_assets, self.project_id, kind, new, allowed, done=self._made,
                  say="Making assets...")

    def make_tasks(self):
        shot_todo, asset_todo = self._task_plan()
        if not _ask(self, "Make %d missing Task(s) on ShotGrid?\n\n%s" % (
                len(shot_todo) + len(asset_todo), _short(
                    "%s %s" % (e["code"], n) for e, n in shot_todo + asset_todo))):
            return
        self.work(make_missing_tasks, self.project_id, shot_todo, asset_todo, done=self._made,
                  say="Making Tasks...")

    def _made(self, _):
        self.out.appendPlainText("Done. Project > Check builds their folders on H.")
        self.asset_names.clear()
        self.load()

    def _fill_tasks(self):
        names = dict((u["id"], u["name"]) for u in self.data["people"])
        shots = dict((s["id"], s) for s in self.data["shots"])
        tasks = [t for t in self.data["tasks"] if t.get("entity") and not t.get("milestone")]
        self.task_table.setSortingEnabled(False)
        self.task_table.setRowCount(len(tasks))
        for row, task in enumerate(sorted(tasks, key=lambda t: ((t["entity"].get("name") or "")
                                                                 .lower(), t["content"] or ""))):
            people = [names.get(u["id"], u.get("name") or "?")
                      for u in task.get("task_assignees") or []]
            entity = task["entity"]
            shot = shots.get(entity["id"]) if entity.get("type") == "Shot" else None
            label = entity.get("name") or ""
            if shot:
                label = "%s / %s" % ((shot.get("sg_sequence") or {}).get("name") or "?", label)
                if shot.get("sg_status_list") == sg_design.OMITTED:
                    label += "  (omitted)"
            item = _item(label, data=task["id"])
            item.setData(QtCore.Qt.UserRole + 1, entity)
            self.task_table.setItem(row, 0, item)
            self.task_table.setItem(row, 1, _item(task["content"]))
            self.task_table.setItem(row, 2, _item(", ".join(people)))
        self.task_table.setSortingEnabled(True)
        self.task_table.resizeColumnsToContents()
        self._filter_tasks()

    def _filter_tasks(self):
        words = self.filter.text().lower().split()
        for row in range(self.task_table.rowCount()):
            text = " ".join(self.task_table.item(row, c).text().lower() for c in range(3))
            self.task_table.setRowHidden(row, not all(w in text for w in words))

    def _selected_shots(self):
        shots = dict((s["id"], s) for s in (self.data or {}).get("shots", []))
        found = {}
        for i in self.task_table.selectionModel().selectedRows():
            if self.task_table.isRowHidden(i.row()):
                continue
            entity = self.task_table.item(i.row(), 0).data(QtCore.Qt.UserRole + 1) or {}
            if entity.get("type") == "Shot" and entity["id"] in shots:
                found[entity["id"]] = shots[entity["id"]]
        return list(found.values())

    def omit(self, restore):
        shots = [s for s in self._selected_shots()
                 if (s.get("sg_status_list") == sg_design.OMITTED) == restore]
        if not shots:
            return
        labels = ["%s/%s" % ((s.get("sg_sequence") or {}).get("name") or "?", s["code"])
                  for s in shots]
        if not _ask(self, "%s %d shot(s)?\n\n%s\n\n%s" % (
                "Restore" if restore else "Omit", len(shots), _short(labels),
                "They come back into the film." if restore else
                "They're taken out of the film (status Omit). Nothing is deleted; their folders "
                "and work stay, and Restore brings them back.")):
            return
        self.work(omit_shots, [s["id"] for s in shots], restore, done=lambda _: self.load(),
                  say="Updating shots...")

    def assign(self, remove):
        rows = [i.row() for i in self.task_table.selectionModel().selectedRows()
                if not self.task_table.isRowHidden(i.row())]
        task_ids = [self.task_table.item(r, 0).data(QtCore.Qt.UserRole) for r in rows]
        user_id = self.person.currentData()
        if not task_ids or user_id is None:
            return
        who = self.person.currentText().split("  (")[0]
        if not _ask(self, "%s %s %s %d Task(s)?" % ("Take" if remove else "Assign", who,
                                                    "off" if remove else "to", len(task_ids))):
            return
        self.work(assign_tasks, task_ids, [user_id], remove, done=lambda _: self.load(),
                  say="Updating Tasks...")


def asset_tasks_for(asset_type):
    import asset_tasks
    return asset_tasks.TASKS_BY_TYPE.get(asset_type.lower(), ())


# ---------------------------------------------------------------------------
# Edit
# ---------------------------------------------------------------------------

def read_edl(project_id, path, fps, log):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        parsed = sg_edit.parse_edl(f.read(), fps)
    sg = h_sync.connect()
    shots = sg_edit.project_shots(sg, project_id)
    matched, unmatched = sg_edit.match_shots(parsed["events"], list(shots))
    return {"title": parsed["title"], "events": parsed["events"], "matched": matched,
            "unmatched": unmatched, "shots": shots}


def film_sequences(project_id, log):
    return sg_edit.project_sequences(h_sync.connect(), project_id)


def publish_edit(project_id, h_root, film, login, edl, cuts, fps, project_file, title,
                 update_shots, movie_folder, movie_file, log):
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "publish an edit")
    return sg_edit.publish_edit(sg, project_id, h_root, film, login, edl, cuts, fps,
                                project_file=project_file, title=title,
                                update_shots=update_shots, movie_folder=movie_folder, log=log,
                                movie_file=movie_file)


def relink_movies(project_id, log):
    """The newest edit's Cuts, linked to each shot's most finished movie so
    RV plays them (user 2026-12-09). Owners only, as publishing an edit."""
    sg = h_sync.connect()
    sg_owners.require_owner(sg, project_id, "relink the edit's movies")
    cuts = sg_edit.newest_edit(sg, project_id)
    if not cuts:
        raise RuntimeError("No edit has been published to this project yet.")
    log("Relinking %s" % ", ".join(c["code"] for c in cuts))
    result = sg_edit.link_movies(sg, project_id, cuts, log=log)
    return dict(result, cuts=[c["code"] for c in cuts])


def check_movies(project_id, folder, which, log):
    return sg_movies.plan(h_sync.connect(), project_id, folder, which)


def pull_movies(rows, folder, log):
    return sg_movies.pull(h_sync.connect(), rows, folder, log=log)


ALL_SEQUENCES = "All sequences"


def default_scratch():
    """Scratch from this computer's pipe settings, or ""."""
    try:
        with open(sg_people.pipe_settings_path(), "r") as f:
            return json.load(f).get("scratch_root") or ""
    except (OSError, ValueError, AttributeError):
        return ""


class EditTab(FilmBoundTab):

    def __init__(self, run, settings):
        super().__init__(run, settings)
        self.plan = None
        login = (sg_signin.load() or {}).get("rmit_id")
        self.login = QtWidgets.QLineEdit(settings.value("edit_login", "") or login or "")
        self.login.setPlaceholderText("e.g. e131988")
        self.login.setMaximumWidth(120)
        self.login.editingFinished.connect(self._paths_changed)
        self.edl = QtWidgets.QLineEdit()
        self.edl.setPlaceholderText("The EDL (CMX 3600) exported from Premiere or Resolve")
        self.project_file = QtWidgets.QLineEdit()
        self.project_file.setPlaceholderText("Optional: the edit's .prproj or Resolve .drp")
        # A movie of the whole cut (user 2026-12-14): to H with the EDL and to
        # ShotGrid as the Cut's own movie.
        self.cut_movie = QtWidgets.QLineEdit()
        self.cut_movie.setPlaceholderText("Optional: a movie of the whole cut (.mp4 / .mov), "
                                          "exported from the edit")
        self.fps = QtWidgets.QDoubleSpinBox()
        self.fps.setRange(1, 120)
        self.fps.setDecimals(3)
        self.fps.setValue(float(settings.value("edit_fps", 24)))
        self.update_shots = QtWidgets.QCheckBox("Also set each shot's cut in/out/duration on "
                                                "ShotGrid")
        self.update_shots.setChecked(True)
        # The Sequence the edit's Cut goes on: picked every time, never
        # guessed (user 2026-12-07). Filled when the EDL is read.
        self.sequence = QtWidgets.QComboBox()
        self.sequence.setMinimumWidth(220)
        self.sequence.currentIndexChanged.connect(lambda *_: self.update_buttons())
        edl_btn = QtWidgets.QPushButton("Choose...")
        edl_btn.clicked.connect(lambda: self._choose(self.edl, "EDL (*.edl);;All files (*)"))
        proj_btn = QtWidgets.QPushButton("Choose...")
        proj_btn.clicked.connect(lambda: self._choose(
            self.project_file, "Edit projects (*.prproj *.drp);;All files (*)"))
        movie_btn = QtWidgets.QPushButton("Choose...")
        movie_btn.clicked.connect(lambda: self._choose(
            self.cut_movie, "Movies (*.mp4 *.mov);;All files (*)"))
        self.read_btn = QtWidgets.QPushButton("Read EDL")
        self.read_btn.clicked.connect(self.read)
        self.publish_btn = QtWidgets.QPushButton("Publish edit")
        self.publish_btn.clicked.connect(self.publish)
        self.relink_btn = QtWidgets.QPushButton("Relink movies")
        self.relink_btn.setToolTip("Point the newest edit's Cut on ShotGrid at each shot's most "
                                   "finished movie, so RV plays it. Use it after shots are "
                                   "published; the EDL isn't published again.")
        self.relink_btn.clicked.connect(self.relink)
        self.dest = QtWidgets.QLabel()
        self.dest.setWordWrap(True)
        self.dest.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        for w in (self.edl, self.project_file, self.cut_movie):
            w.editingFinished.connect(self._paths_changed)
        self.fps.valueChanged.connect(lambda *_: self._paths_changed())

        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(("#", "Clip", "Shot", "Source in-out", "Edit in-out",
                                              "Frames"))
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)

        grid = QtWidgets.QGridLayout()
        grid.addWidget(QtWidgets.QLabel("Your RMIT ID:"), 0, 0)
        grid.addWidget(self.login, 0, 1, QtCore.Qt.AlignLeft)
        grid.addWidget(QtWidgets.QLabel("EDL:"), 1, 0)
        grid.addWidget(self.edl, 1, 1)
        grid.addWidget(edl_btn, 1, 2)
        grid.addWidget(QtWidgets.QLabel("Project file:"), 2, 0)
        grid.addWidget(self.project_file, 2, 1)
        grid.addWidget(proj_btn, 2, 2)
        grid.addWidget(QtWidgets.QLabel("Cut movie:"), 3, 0)
        grid.addWidget(self.cut_movie, 3, 1)
        grid.addWidget(movie_btn, 3, 2)
        grid.addWidget(QtWidgets.QLabel("Frame rate:"), 4, 0)
        grid.addWidget(self.fps, 4, 1, QtCore.Qt.AlignLeft)
        grid.addWidget(QtWidgets.QLabel("Sequence:"), 5, 0)
        grid.addWidget(self.sequence, 5, 1, QtCore.Qt.AlignLeft)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self.read_btn)
        actions.addWidget(self.update_shots)
        actions.addStretch()
        actions.addWidget(self.relink_btn)
        actions.addWidget(self.publish_btn)
        publish_page = QtWidgets.QWidget()
        page = QtWidgets.QVBoxLayout(publish_page)
        page.addWidget(QtWidgets.QLabel(
            "Publishes an edit: the EDL (and the edit project, and a movie of the cut) go to H, "
            "versioned, and the picture cut goes to ShotGrid as one Cut on the sequence you "
            "pick,\nwhere Publish and renderSub read each shot's edit range; the cut's movie "
            "becomes its Version. Clips that aren't shots (music, titles) are left out."))
        page.addLayout(grid)
        page.addLayout(actions)
        page.addWidget(self.dest)
        page.addWidget(self.table)
        self.pages = QtWidgets.QTabWidget()
        self.pages.addTab(publish_page, "Publish an edit")
        self.pages.addTab(self._movies_page(), "Pull movies")
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.header)
        lay.addWidget(self.pages, 3)
        lay.addWidget(self.status)
        lay.addWidget(self.out, 1)
        # Drag and drop the EDL (and the edit project) anywhere on the tab
        # (user 2026-12-02). The text boxes would take a drop as text, so
        # they pass it to the tab instead.
        self.setAcceptDrops(True)
        for w in (self.edl, self.project_file, self.cut_movie, self.login, self.out, self.table,
                  self.scratch):
            w.setAcceptDrops(False)
        self.edl.setPlaceholderText("The EDL (CMX 3600) from Premiere or Resolve: Choose, or "
                                    "drag and drop it here")
        self.update_buttons()

    # -- pull movies (user 2026-12-03) ---------------------------------------

    def _movies_page(self):
        self.movies = None          # the list as last checked
        self.editor = QtWidgets.QComboBox()
        for label, folder in sg_movies.EDITORS:
            self.editor.addItem(label, folder)
        self.editor.setCurrentIndex(max(0, self.editor.findData(
            self.settings.value("edit_software", ""))))
        self.which = QtWidgets.QComboBox()
        self.which.addItems([sg_movies.MOST_FINISHED] + list(sg_movies.DEPARTMENTS))
        self.which.setToolTip("Which department's movie each shot gets. Most finished: "
                              "Lighting if the shot has one, then FX, then Animation, then "
                              "Layout.")
        # Sequence filter (2026-12-14, like Build's): filled from ShotGrid's
        # shots when you Check; changing it only filters the list.
        self.seq_filter = QtWidgets.QComboBox()
        self.seq_filter.addItem(ALL_SEQUENCES)
        self.seq_filter.setToolTip("Show and pull one sequence's shots only.")
        self.seq_filter.currentIndexChanged.connect(lambda *_: self._show_movies())
        # The folder follows the pipe's layout (<scratch>\<film>\<editor>\
        # shotgridMovs); scratch comes from this computer's pipe settings,
        # asked for only when there are none (2026-12-14).
        self.scratch = QtWidgets.QLineEdit(default_scratch()
                                           or self.settings.value("edit_scratch", ""))
        self.scratch.setPlaceholderText("The folder your films are in on scratch, e.g. D:\\")
        scratch_btn = QtWidgets.QPushButton("Choose...")
        scratch_btn.clicked.connect(self._choose_scratch)
        self.check_btn = QtWidgets.QPushButton("Check ShotGrid")
        self.check_btn.clicked.connect(self.check_movies)
        self.pull_btn = QtWidgets.QPushButton("Pull movies")
        self.pull_btn.clicked.connect(self.pull_movies)
        self.movies_dest = QtWidgets.QLabel()
        self.movies_dest.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.movies_table = QtWidgets.QTableWidget(0, 4)
        self.movies_table.setHorizontalHeaderLabels(("Shot", "Movie on ShotGrid", "Department",
                                                     "Yours"))
        self.movies_table.verticalHeader().setVisible(False)
        self.movies_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.movies_table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.movies_table.horizontalHeader().setStretchLastSection(True)
        # Tick shots to pull only those (user 2026-12-07); none = all that need it.
        self.movies_table.itemChanged.connect(lambda *_: self.update_buttons())
        # Picking rows counts as ticking them (2026-12-14: rows were picked,
        # nothing was ticked, every movie was up to date: Pull stayed grey).
        self.movies_table.itemSelectionChanged.connect(self.update_buttons)
        for box in (self.editor, self.which):
            box.currentIndexChanged.connect(lambda *_: self._movies_changed())
        self.scratch.editingFinished.connect(self._movies_changed)

        grid = QtWidgets.QGridLayout()
        grid.addWidget(QtWidgets.QLabel("For:"), 0, 0)
        grid.addWidget(self.editor, 0, 1, QtCore.Qt.AlignLeft)
        grid.addWidget(QtWidgets.QLabel("Department:"), 1, 0)
        grid.addWidget(self.which, 1, 1, QtCore.Qt.AlignLeft)
        grid.addWidget(QtWidgets.QLabel("Sequence:"), 2, 0)
        grid.addWidget(self.seq_filter, 2, 1, QtCore.Qt.AlignLeft)
        scratch_label = QtWidgets.QLabel("Scratch:")
        grid.addWidget(scratch_label, 3, 0)
        grid.addWidget(self.scratch, 3, 1)
        grid.addWidget(scratch_btn, 3, 2)
        if default_scratch():           # the pipe knows: nothing to ask
            for w in (scratch_label, self.scratch, scratch_btn):
                w.hide()
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self.check_btn)
        actions.addStretch()
        actions.addWidget(self.pull_btn)
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.addWidget(QtWidgets.QLabel(
            "Brings each shot's movie from ShotGrid to the edit's folder on scratch. A shot's "
            "file name never changes: a newer movie replaces the old one.\nCheck ShotGrid, "
            "then Pull: tick or pick shots in the list to pull only those, or none to pull every one "
            "that's missing or out of date."))
        lay.addLayout(grid)
        lay.addLayout(actions)
        lay.addWidget(self.movies_dest)
        lay.addWidget(self.movies_table)
        return page

    def _movie_folder(self):
        scratch = self.scratch.text().strip()
        if not (scratch and self.film):
            return None
        return os.path.normpath(sg_movies.movie_folder(scratch, self.film,
                                                       self.editor.currentData()))

    def _choose_scratch(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Your scratch",
                                                          self.scratch.text())
        if path:
            self.scratch.setText(os.path.normpath(path))
            self._movies_changed()

    def _movies_changed(self):
        self.settings.setValue("edit_software", self.editor.currentData())
        self.settings.setValue("edit_scratch", self.scratch.text().strip())
        self.movies = self.all_movies = None
        self.movies_table.setRowCount(0)
        folder = self._movie_folder()
        self.movies_dest.setText("Goes to: %s" % folder if folder else "")
        self.update_buttons()

    def _ticked_movies(self):
        """The rows ticked, or picked, in the table (only shots with a movie
        on ShotGrid can be pulled)."""
        picked = set(i.row() for i in self.movies_table.selectionModel().selectedRows()) \
            if self.movies_table.selectionModel() else set()
        ticked = []
        for row, r in enumerate(self.movies or []):
            item = self.movies_table.item(row, 0)
            if r.get("version") and item is not None and (
                    item.checkState() == QtCore.Qt.Checked or row in picked):
                ticked.append(r)
        return ticked

    def _movies_todo(self):
        """What Pull downloads: the ticked shots (even an up-to-date one:
        ticking it is asking for it again), else every shot that's missing
        or out of date."""
        ticked = self._ticked_movies()
        if ticked:
            return [dict(r, state=sg_movies.OLD) if r["state"] == sg_movies.CURRENT else r
                    for r in ticked]
        return [r for r in self.movies or [] if r["state"] in (sg_movies.MISSING, sg_movies.OLD)]

    def check_movies(self):
        scratch = self.scratch.text().strip()
        if not os.path.isdir(scratch):
            _warn(self, "Can't find your scratch folder:\n%s" % scratch)
            return
        # Movies here get replaced; H is add-only.
        h = os.path.normcase(os.path.normpath(self.h_root or ""))
        here = os.path.normcase(self._movie_folder())
        if self.h_root and (here + os.sep).startswith(h.rstrip("\\/") + os.sep):
            _warn(self, "That's H, not scratch. Movies are only pulled to scratch.")
            return
        self.work(check_movies, self.project_id, self._movie_folder(), self.which.currentText(),
                  done=self._movies_checked, say="Looking for movies on ShotGrid...")

    def _movies_checked(self, rows):
        self.all_movies = rows
        current = self.seq_filter.currentText()
        self.seq_filter.blockSignals(True)
        self.seq_filter.clear()
        self.seq_filter.addItems([ALL_SEQUENCES] + sorted(set(r["sequence"] for r in rows)))
        self.seq_filter.setCurrentIndex(max(0, self.seq_filter.findText(current)))
        self.seq_filter.blockSignals(False)
        self._show_movies()

    def _show_movies(self):
        """The checked list, filtered to the picked sequence."""
        rows = getattr(self, "all_movies", None)
        if rows is None:
            return
        seq = self.seq_filter.currentText()
        if seq != ALL_SEQUENCES:
            rows = [r for r in rows if r["sequence"] == seq]
        self.movies = rows
        self.movies_table.blockSignals(True)
        self.movies_table.setRowCount(len(rows))
        for row, r in enumerate(rows):
            for col, value in enumerate((r["shot"], (r["version"] or {}).get("code"),
                                         r["department"], r["state"])):
                item = _item(value)
                if col == 0 and r["version"]:           # a tick box: pull only the ticked
                    item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
                    item.setCheckState(QtCore.Qt.Unchecked)
                self.movies_table.setItem(row, col, item)
        self.movies_table.blockSignals(False)
        self.movies_table.resizeColumnsToContents()
        none = len([r for r in rows if not r["version"]])
        self.status.setText("%d movie(s) to pull, %d up to date, %d shot(s) with no movie." % (
            len(self._movies_todo()), len(rows) - none - len(self._movies_todo()), none))
        self.update_buttons()

    def pull_movies(self):
        todo, folder = self._movies_todo(), self._movie_folder()
        old = len([r for r in todo if r["state"] == sg_movies.OLD])
        if not _ask(self, "Pull %d movie(s) to:\n  %s%s" % (len(todo), folder, (
                "\n\n%d of them replace the movie that's there." % old) if old else "")):
            return
        self.work(pull_movies, todo, folder, done=self._movies_pulled, say="Pulling movies...")

    def _movies_pulled(self, result):
        pulled, failed = result
        text = "Pulled %d movie(s)." % len(pulled)
        if failed:
            text += " Not pulled: %s (see below)." % _short(s for s, _ in failed)
        self.out.appendPlainText(text)
        self._movies_changed()
        self.status.setText(text)

    # -- drag and drop -------------------------------------------------------

    EDL_TYPES = (".edl",)
    PROJECT_TYPES = (".prproj", ".drp")
    MOVIE_TYPES = sg_edit.MOVIE_TYPES

    @classmethod
    def dropped_files(cls, paths):
        """(edl, edit project) from dropped files: the first of each, or None."""
        edl = next((p for p in paths if p.lower().endswith(cls.EDL_TYPES)), None)
        proj = next((p for p in paths if p.lower().endswith(cls.PROJECT_TYPES)), None)
        return edl, proj

    @classmethod
    def dropped_movie(cls, paths):
        """The first dropped movie (the cut's), or None."""
        return next((p for p in paths if p.lower().endswith(cls.MOVIE_TYPES)), None)

    def _urls(self, event):
        return [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls()
                if u.isLocalFile()]

    def dragEnterEvent(self, event):
        urls = self._urls(event)
        if any(self.dropped_files(urls)) or self.dropped_movie(urls):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        urls = self._urls(event)
        edl, proj = self.dropped_files(urls)
        movie = self.dropped_movie(urls)
        if not (edl or proj or movie):
            event.ignore()
            return
        event.acceptProposedAction()
        if movie:
            self.cut_movie.setText(movie)
        if edl:
            self.edl.setText(edl)
            self.settings.setValue("edit_dir", os.path.dirname(edl))
        if proj:
            self.project_file.setText(proj)
        self._paths_changed()
        if edl and self.ready():
            self.read()                         # dropped: read it straight away
        elif edl:
            self.status.setText("EDL set: pick a project on the Project tab to read it.")

    def film_changed(self):
        self._fill_sequences([])
        self._paths_changed()
        self._movies_changed()
        self.load_when_shown()

    def load(self):
        """The film's sequences for the dropdown, as soon as the tab has a
        film (not only after Read EDL)."""
        self.work(film_sequences, self.project_id, done=self._fill_sequences,
                  say="Getting the film's sequences from ShotGrid...")

    def _choose(self, field, filters):
        start = os.path.dirname(field.text()) or self.settings.value("edit_dir", "")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose", start, filters)
        if path:
            field.setText(os.path.normpath(path))
            self.settings.setValue("edit_dir", os.path.dirname(path))
            self._paths_changed()

    def _login(self):
        return sg_people.normal_id(self.login.text())

    def _paths_changed(self):
        self.plan = None
        self.table.setRowCount(0)
        self.settings.setValue("edit_fps", self.fps.value())
        if self._login():
            self.settings.setValue("edit_login", self._login())
        self._show_dest()
        self.status.setText("")
        self.update_buttons()

    def _show_dest(self):
        if not (self.project_id and self._login() and self.edl.text().strip()):
            self.dest.setText("" if self._login() or not self.login.text() else
                              "Your RMIT ID is s1234567 or e123456.")
            return
        names = sg_edit.publish_names(self.h_root, self.film, self._login(), self.edl.text(),
                                      self.project_file.text().strip() or None,
                                      self.cut_movie.text().strip() or None)
        files = [names["edl"]] + [names[k] for k in ("project", "movie") if names[k]]
        self.dest.setText("Goes to H as:\n  " + "\n  ".join(files))

    def update_buttons(self):
        on = self.ready()
        edl = self.edl.text().strip()
        self.read_btn.setEnabled(on and os.path.isfile(edl))
        self.publish_btn.setEnabled(on and bool(self.plan and self.plan["matched"]) and
                                    bool(self._login()) and self._sequence() is not None)
        self.check_btn.setEnabled(on and bool(self._movie_folder()))
        self.relink_btn.setEnabled(on)
        self.pull_btn.setEnabled(on and bool(self._movies_todo()))
        ticked = len(self._ticked_movies())
        self.pull_btn.setText("Pull %d picked" % ticked if ticked else "Pull movies")
        self.pull_btn.setToolTip(
            "Check ShotGrid first." if self.movies is None else
            "Every shot's movie is up to date. Tick or pick shots to pull them again."
            if not self._movies_todo() else
            "Pulls the ticked or picked shots." if ticked else
            "Pulls every shot whose movie is missing or out of date.")

    def read(self):
        path = self.edl.text().strip()
        if not os.path.isfile(path):
            _warn(self, "Can't find the EDL:\n%s" % path)
            return
        self.work(read_edl, self.project_id, path, self.fps.value(), done=self._read,
                  say="Reading the EDL and matching its clips to the film's shots...")

    PICK = "Pick the sequence this edit is for..."

    def _fill_sequences(self, sequences):
        self.sequence.blockSignals(True)
        self.sequence.clear()
        self.sequence.addItem(self.PICK if sequences else "", None)
        for q in sequences:
            self.sequence.addItem(q.get("code") or "?", q)
        self.sequence.setEnabled(bool(sequences))
        self.sequence.blockSignals(False)

    def _sequence(self):
        """The Sequence picked ({type, id, code}), or None."""
        return self.sequence.currentData()

    def _read(self, plan):
        self.plan = plan
        shot_of = dict((id(e), code) for e, code in plan["matched"])
        rows = sorted(plan["events"], key=lambda e: e["rec_in"])
        start = min((e["rec_in"] for e in rows), default=0)
        grey = QtGui.QBrush(QtGui.QColor(128, 128, 128))
        self.table.setRowCount(len(rows))
        for row, e in enumerate(rows):
            code = shot_of.get(id(e))
            values = (e["event"], e["clip"] or e["reel"], code or "not a shot: left out",
                      "%d-%d" % (e["src_in"], e["src_out"] - 1),
                      "%d-%d" % (e["rec_in"] - start + 1, e["rec_out"] - start),
                      e["rec_out"] - e["rec_in"])
            for col, value in enumerate(values):
                item = _item(value)
                if not code:
                    item.setForeground(grey)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        matched = plan["matched"]
        repeats = sg_edit.repeated_shots(sg_edit.plan_cuts(matched, plan["shots"], 24, {}))
        text = ("%s: %d shot(s), from %s. The Cut goes on the Sequence picked above. " % (
            plan["title"] or os.path.basename(self.edl.text()), len(matched),
            ", ".join(sg_edit.shot_sequences(matched, plan["shots"]))) if matched else
            "No clip in this EDL is one of the film's shots: nothing to publish. ")
        if plan["unmatched"]:
            text += "%d clip(s) aren't shots and are left out. " % len(plan["unmatched"])
        if repeats:
            text += "Used more than once: %s (each use is recorded; the shot's own fields take " \
                    "its first). " % _short(repeats)
        self.status.setText(text)
        self._show_dest()
        self.update_buttons()

    def publish(self):
        login, edl = self._login(), self.edl.text().strip()
        project_file = self.project_file.text().strip() or None
        if project_file and not os.path.isfile(project_file):
            _warn(self, "Can't find the project file:\n%s" % project_file)
            return
        movie_file = self.cut_movie.text().strip() or None
        if movie_file and not os.path.isfile(movie_file):
            _warn(self, "Can't find the cut's movie:\n%s" % movie_file)
            return
        if movie_file and not movie_file.lower().endswith(sg_edit.MOVIE_TYPES):
            _warn(self, "The cut's movie should be an .mp4 or .mov:\n%s" % movie_file)
            return
        names = sg_edit.publish_names(self.h_root, self.film, login, edl, project_file,
                                      movie_file)
        sequence = self._sequence()
        cuts = sg_edit.plan_cuts(self.plan["matched"], self.plan["shots"], self.fps.value(),
                                 sequence)
        if not _ask(self, "Publish this edit as v%03d?\n\nTo H:\n  %s\n\nTo ShotGrid: one Cut on "
                    "%s, %d shot(s)%s." % (names["version"], "\n  ".join(
                        [names["edl"]] + [names[k] for k in ("project", "movie") if names[k]]),
                        sequence.get("code"), sum(len(c["items"]) for c in cuts),
                        (", and the shots' cut in/out" if self.update_shots.isChecked() else "")
                        + (", with the cut's movie as its Version" if movie_file else ""))):
            return
        self.out.appendPlainText("\nPublishing...")
        # Which movie each clip is: the edit software's shotgridMovs on scratch.
        scratch = self.scratch.text().strip() or default_scratch()
        movie_folder = os.path.normpath(sg_movies.movie_folder(
            scratch, self.film, sg_edit.editor_for(project_file))) if scratch else None
        self.work(publish_edit, self.project_id, self.h_root, self.film, login, edl, cuts,
                  self.fps.value(), project_file, self.plan["title"],
                  self.update_shots.isChecked(), movie_folder, movie_file, done=self._published,
                  say="Publishing the edit...")

    def relink(self):
        self.out.appendPlainText("\nRelinking movies...")
        self.work(relink_movies, self.project_id, done=self._relinked,
                  say="Linking the shots' movies to the edit...")

    def _relinked(self, result):
        gaps = len(result["no_movie"])
        self.status.setText("%s: %d shot(s) newly linked, %d already current%s. RV plays it "
                            "from ShotGrid now." % (
                                ", ".join(result["cuts"]), len(result["linked"]),
                                len(result["current"]),
                                ", %d with no movie yet (gaps in RV)" % gaps if gaps else ""))

    def _published(self, names):
        self.out.appendPlainText("Published %s." % names["base"])
        self.cut_movie.clear()          # the next edit's movie is picked afresh
        self.sequence.setCurrentIndex(0)        # the next edit's sequence is picked afresh
        self.status.setText("Published %s. Publish and renderSub now read these shots' "
                            "frames from it (listed below)." % names["base"])
        self.plan = None
        self._show_dest()
        self.update_buttons()
