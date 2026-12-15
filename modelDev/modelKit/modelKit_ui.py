"""modelKit_ui -- the window behind the procedural modelling tools.

A tool subclasses KitWindow and says what goes on its tabs. Live updates,
following the selection, the Editing list, undo and messages happen here.
"""
import time

from PySide6 import QtCore, QtWidgets
from shiboken6 import isValid
import maya.cmds as cmds

from panelGen_surface import PanelGenError
from panelGen_ui import _Check, _Choice, _Number, _Percent, _TargetList, _Whole, _maya_main_window

Check, Choice, Number, Percent, Whole = _Check, _Choice, _Number, _Percent, _Whole


def show(cls):
    """Open a tool's window, closing any earlier one."""
    for old in QtWidgets.QApplication.topLevelWidgets():
        if old.objectName() == cls.WINDOW_NAME:            # by name: the shelf button reloads modules first
            old.close()
            old.deleteLater()
    win = cls(_maya_main_window())
    win.show()
    return win


class KitWindow(QtWidgets.QDialog):
    TITLE = WINDOW_NAME = NEW_LABEL = HELLO = ''
    SOURCE_WORD = 'On'
    LISTS = ()                   # lists that set other sliders when picked: (key, settings function)
    api = defaults = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.TITLE)
        self.setObjectName(self.WINDOW_NAME)
        self.setMinimumWidth(480)
        self._target = None          # the one being edited, as a UUID
        self._source = None          # what it's built on, or what's picked for the next
        self._loading = False
        self._scaled = False         # has anyone chosen a scale?
        self._cost = 0.2             # how long the last rebuild took
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._update_target)
        self.w, self.rows, self._jobs = {}, {}, []

        outer = QtWidgets.QVBoxLayout(self)
        line = QtWidgets.QHBoxLayout()
        self.target_box = _TargetList()
        self.target_box.setToolTip('Which one the sliders change. Selecting one in the scene switches to it too')
        self.target_box.opening.connect(self._list_targets)
        self.target_box.activated.connect(self._target_chosen)
        line.addWidget(QtWidgets.QLabel('Editing'))
        line.addWidget(self.target_box, 1)
        outer.addLayout(line)
        line = QtWidgets.QHBoxLayout()
        self.source_label = QtWidgets.QLabel()
        line.addWidget(QtWidgets.QLabel(self.SOURCE_WORD))
        line.addWidget(self.source_label, 1)
        outer.addLayout(line)
        self.top = QtWidgets.QVBoxLayout()
        outer.addLayout(self.top)
        self.tabs = QtWidgets.QTabWidget()
        outer.addWidget(self.tabs, 1)
        self.build_form()
        self.create_button = QtWidgets.QPushButton('Create')
        self.create_button.setMinimumHeight(30)
        self.create_button.clicked.connect(self._create)
        outer.addWidget(self.create_button)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(34)
        self.status.setAlignment(QtCore.Qt.AlignTop)
        outer.addWidget(self.status)
        for key, get in self.LISTS:
            self.w[key].changed.connect(lambda k=key, g=get: self._list_picked(k, g))
        if 'scale' in self.w:
            self.w['scale'].changed.connect(self._scale_picked)
        self._load(self.defaults)
        self._list_targets()
        self._watch()
        self._say(self.HELLO)
        self.resize(480, min(690, self.screen().availableGeometry().height() - 80))
        self._selection_changed()

    # for each tool to fill in

    def build_form(self):
        raise NotImplementedError

    def visible_rows(self, v):
        """{key: whether that row matters} for these values."""
        return {}

    # building the form

    def tab(self, title):
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        page = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(page)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.ExpandingFieldsGrow)
        area.setWidget(page)
        self.tabs.addTab(area, title)
        return form

    def add(self, form, key, label, widget):
        form.addRow(label, widget)
        if key not in [k for k, _ in self.LISTS]:
            widget.changed.connect(self._changed)
        self.w[key] = widget
        self.rows[key] = (form, widget)

    def add_seed(self, form):
        seed = _Whole(1, 99999)
        shuffle = QtWidgets.QPushButton('Try another')
        shuffle.setToolTip('Same settings, a different roll of the dice')
        shuffle.clicked.connect(lambda: seed.setValue(seed.value() % 99999 + 1))
        row = QtWidgets.QWidget()
        line = QtWidgets.QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(seed)
        line.addWidget(shuffle)
        line.addStretch(1)
        form.addRow('Variation', row)
        seed.changed.connect(self._changed)
        self.w['seed'] = seed

    # settings in and out

    def _params(self):
        return {k: w.value() for k, w in self.w.items()}

    def _load(self, params):
        self._loading = True
        try:
            for key, widget in self.w.items():
                if key in params:
                    widget.setValue(params[key])
        finally:
            self._loading = False
        self._sync()

    def _sync(self):
        for key, on in self.visible_rows(self._params()).items():
            form, widget = self.rows[key]
            form.setRowVisible(widget, bool(on))
        self.source_label.setText(self.api.describe_source(self._source) or 'whatever is selected')

    def _list_picked(self, key, get):
        if not self._loading:
            self._load(get(self.w[key].value()))
            self._changed()

    def _scale_picked(self):
        if not self._loading:
            self._scaled = True

    def _say(self, text, problem=False):
        self.status.setText(text)
        self.status.setStyleSheet('color:#e8a05c;' if problem else '')

    def _target_group(self):
        found = cmds.ls(self._target, long=True) if self._target else []
        return found[0] if found else None

    # switching between the ones in the scene

    def _watch(self):
        for event, job in (('SelectionChanged', self._selection_changed), ('Undo', self._scene_changed),
                           ('Redo', self._scene_changed), ('SceneOpened', self._scene_changed),
                           ('NewSceneOpened', self._scene_changed)):
            self._jobs.append(cmds.scriptJob(event=[event, lambda j=job: isValid(self) and self.isVisible() and j()]))

    def closeEvent(self, event):
        self._flush()
        for job in self._jobs:
            if job and cmds.scriptJob(exists=job):
                cmds.scriptJob(kill=job, force=True)
        self._jobs = []
        super().closeEvent(event)

    def _list_targets(self):
        box = self.target_box
        box.blockSignals(True)
        box.clear()
        box.addItem(self.NEW_LABEL, None)
        for grp in self.api.all_groups():
            box.addItem(grp.rpartition('|')[2], cmds.ls(grp, uuid=True)[0])
        box.setCurrentIndex(max(box.findData(self._target), 0) if self._target else 0)
        box.blockSignals(False)

    def _target_chosen(self, *_):
        uid = self.target_box.currentData()
        found = cmds.ls(uid, long=True) if uid else []
        if found:
            self._edit(found[0])
            cmds.select(found[0])
        else:
            self._release('The next one you create will use these settings.')

    def _flush(self):
        """Finish a slider change that's still waiting, before moving on."""
        if self._timer.isActive():
            self._timer.stop()
            self._update_target()

    def _scene_changed(self):
        self._timer.stop()
        grp = self._target_group()
        if grp:
            self._show_settings(grp)
        else:
            self._target, self._source = None, None
            self._sync()
        self._list_targets()

    def _show_settings(self, grp):
        self._source = self.api.source(grp)
        self._scaled = False                 # the next one made works out its own
        self._load(self.api.settings(grp))

    def _edit(self, grp):
        self._flush()
        self._target = cmds.ls(grp, uuid=True)[0]
        self._show_settings(grp)
        self._list_targets()
        self._say('Editing %s. Move any slider to change it.' % grp.rpartition('|')[2])

    def _release(self, text):
        self._flush()
        self._target, self._source, self._scaled = None, None, False
        self._list_targets()
        self._sync()
        self._say(text)

    def _selection_changed(self):
        raise NotImplementedError

    # actions

    def _changed(self, *_):
        if self._loading:
            return
        self._sync()
        if self._target_group():
            self._timer.start(int(min(60 + self._cost * 400, 700)))

    def _run(self, job):
        """Do some building, and say how it went."""
        start = time.time()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            grp, info = job()
        except PanelGenError as err:
            self._say(str(err), problem=True)
            return False
        except Exception as err:
            self._say('Something went wrong: %s' % err, problem=True)
            raise
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._cost = time.time() - start
        self._target = cmds.ls(grp, uuid=True)[0]
        self._source = self.api.source(grp)
        self._sync()
        self._list_targets()
        self._say('%s:  %s' % (grp.rpartition('|')[2], self.api.describe(self.api.settings(grp), info)))
        return True

    def _create(self):
        raise NotImplementedError

    def _update_target(self):
        grp = self._target_group()
        if grp:
            self._run(lambda: self.api.rebuild(grp, **self._params()))
