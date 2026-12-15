"""ropeGen_ui -- window for the rope, cable and chain tool.

    import ropeGen_ui; ropeGen_ui.show()
"""
import time

from PySide6 import QtCore, QtWidgets
from shiboken6 import isValid, wrapInstance
from maya import OpenMayaUI as omui
import maya.cmds as cmds

import ropeGen_core as core
import ropeGen_api as api

TITLE = 'Rope, Cable & Chain'
WINDOW_NAME = 'ropeGenWindow'
NEW_LABEL = 'New rope, cable or chain'
_win = None


def _maya_main_window():
    ptr = omui.MQtUtil.mainWindow()
    return wrapInstance(int(ptr), QtWidgets.QWidget) if ptr else None


def show():
    global _win
    parent = _maya_main_window()
    # found by name, not from _win: the shelf button reloads this module first
    for old in QtWidgets.QApplication.topLevelWidgets():
        if old.objectName() == WINDOW_NAME:
            old.close()
            old.deleteLater()
    _win = RopeGenUI(parent)
    _win.show()
    return _win


# ── widgets ──────────────────────────────────────────────────────────────────

class _Number(QtWidgets.QWidget):
    """Number box with a slider. The box may go past the slider's range."""
    changed = QtCore.Signal()

    def __init__(self, low, high, decimals=1, suffix=' cm', curve=1.0, limit=None, tip=''):
        super().__init__()
        self._low, self._high, self._curve = low, high, curve
        self.box = QtWidgets.QDoubleSpinBox()
        self.box.setDecimals(decimals)
        self.box.setRange(low, limit or high)
        self.box.setSuffix(suffix)
        self.box.setKeyboardTracking(False)
        self.box.setFixedWidth(100)
        self.box.setSingleStep(10 ** -decimals * (5 if decimals else 1))
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.setRange(0, 1000)
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.box)
        row.addWidget(self.slider, 1)
        self.setToolTip(tip)
        self.box.valueChanged.connect(self._from_box)
        self.slider.valueChanged.connect(self._from_slider)

    def _from_box(self, value):
        u = (min(value, self._high) - self._low) / (self._high - self._low)
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(max(u, 0.0) ** (1 / self._curve) * 1000)))
        self.slider.blockSignals(False)
        self.changed.emit()

    def _from_slider(self, pos):
        self.box.setValue(self._low + (self._high - self._low) * (pos / 1000.0) ** self._curve)

    def value(self):
        return self.box.value()

    def setValue(self, value):
        self.box.setValue(value)


class _Choice(QtWidgets.QComboBox):
    changed = QtCore.Signal()

    def __init__(self, items, tip=''):
        super().__init__()
        for key, label in items:
            self.addItem(label, key)
        self.setToolTip(tip)
        self.currentIndexChanged.connect(lambda *_: self.changed.emit())

    def setItems(self, items):
        """Swap the choices, staying on the same one if it's still there."""
        items = [(k, label) for k, label in items]
        if [self.itemData(k) for k in range(self.count())] == [k for k, _ in items]:
            return
        was = self.currentData()
        self.blockSignals(True)
        self.clear()
        for key, label in items:
            self.addItem(label, key)
        self.setCurrentIndex(max(self.findData(was), 0))
        self.blockSignals(False)

    def value(self):
        return self.currentData()

    def setValue(self, key):
        self.setCurrentIndex(max(self.findData(key), 0))


class _Check(QtWidgets.QCheckBox):
    changed = QtCore.Signal()

    def __init__(self, label, tip=''):
        super().__init__(label)
        self.setToolTip(tip)
        self.toggled.connect(lambda *_: self.changed.emit())

    def value(self):
        return self.isChecked()

    def setValue(self, on):
        self.setChecked(bool(on))


class _Whole(QtWidgets.QSpinBox):
    changed = QtCore.Signal()

    def __init__(self, low, high, step=1, tip=''):
        super().__init__()
        self.setRange(low, high)
        self.setSingleStep(step)
        self.setFixedWidth(100)
        self.setKeyboardTracking(False)
        self.setToolTip(tip)
        self.valueChanged.connect(lambda *_: self.changed.emit())


class _FittingList(QtWidgets.QWidget):
    """One row per knot or joiner: what it is, and a slider for where it goes."""
    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self._rows = []
        self._items = []
        self._area = QtWidgets.QScrollArea()
        self._area.setWidgetResizable(True)
        self._area.setFrameShape(QtWidgets.QFrame.NoFrame)
        self._inside = QtWidgets.QWidget()
        self._column = QtWidgets.QVBoxLayout(self._inside)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(2)
        self._column.addStretch(1)
        self._area.setWidget(self._inside)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._area)

    def setItems(self, items):
        self._items = items
        for kind, _ in self._rows:
            kind.setItems(items)

    def value(self):
        return [[kind.value(), where.value()] for kind, where in self._rows]

    def setValue(self, rows):
        while len(self._rows) > len(rows):
            kind, _ = self._rows.pop()
            kind.parentWidget().deleteLater()
        while len(self._rows) < len(rows):
            kind = _Choice(self._items)
            kind.setFixedWidth(150)
            where = _Number(0, 100, 1, suffix=' %', tip='How far along it goes')
            where.box.setFixedWidth(70)
            row = QtWidgets.QWidget()
            line = QtWidgets.QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(kind)
            line.addWidget(where, 1)
            self._column.insertWidget(len(self._rows), row)
            kind.changed.connect(self.changed)
            where.changed.connect(self.changed)
            self._rows.append((kind, where))
        for (kind, where), (k, x) in zip(self._rows, rows):
            for w, v in ((kind, k), (where, x)):
                w.blockSignals(True)
                w.setValue(v)
                w.blockSignals(False)
        self._area.setFixedHeight(min(max(len(rows), 1), 5) * 28 + 4)


class _TargetList(QtWidgets.QComboBox):
    """Everything this tool has made, for switching between them."""
    opening = QtCore.Signal()

    def showPopup(self):
        self.opening.emit()                  # up to date each time it's opened
        super().showPopup()


# ── window ───────────────────────────────────────────────────────────────────

class RopeGenUI(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setObjectName(WINDOW_NAME)
        self.setMinimumWidth(460)
        self._target = None          # the one being edited, as a UUID
        self._curve = ''
        self._loading = False
        self._cost = 0.2             # how long the last rebuild took
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._update_target)

        self.w = {}
        self.rows = {}
        outer = QtWidgets.QVBoxLayout(self)
        line = QtWidgets.QHBoxLayout()
        self.target_box = _TargetList()
        self.target_box.setToolTip('Which one the sliders change. Selecting one in the scene switches to it too')
        self.target_box.opening.connect(self._list_targets)
        self.target_box.activated.connect(self._target_chosen)
        line.addWidget(QtWidgets.QLabel('Editing'))
        line.addWidget(self.target_box, 1)
        outer.addLayout(line)
        # the settings scroll if the screen is short; the buttons never do
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.settings = QtWidgets.QWidget()
        self.scroll.setWidget(self.settings)
        outer.addWidget(self.scroll, 1)
        layout = QtWidgets.QVBoxLayout(self.settings)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # what it is
        form = self._section(layout, 'What to make')
        self._add(form, 'type', 'Type', _Choice([(k, core.TYPES[k]['label']) for k in core.TYPE_ORDER]))
        self._add(form, 'length', 'Length', _Number(10, 5000, 1, curve=2.0, limit=200000,
                                                    tip='1 Maya unit = 1 cm, so 1000 is ten metres'))
        self._add(form, 'thickness', 'Thickness', _Number(0.1, 20, 2, curve=2.0, limit=500))
        self._add(form, 'strands', 'Strands', _Whole(2, 8, tip='How many strands are twisted together'))
        self._add(form, 'weave', 'Weave', _Choice([(k, core.WEAVES[k]) for k in core.WEAVE_ORDER]))
        self._add(form, 'carriers', 'Braid strands', _Whole(4, 32, 4, tip='More strands give a finer braid'))
        self._add(form, 'twist', 'Twist', _Number(1.5, 8, 2, suffix=' x', tip=(
            'Length of one full turn, in rope thicknesses. Low is a tight lay, high is a loose one')))
        self._add(form, 'leftHanded', '', _Check('Left-hand twist'))

        # how it lies
        form = self._section(layout, 'How it lies')
        self._add(form, 'pattern', 'Pattern', _Choice([(k, core.PATTERNS[k]) for k in core.PATTERN_ORDER]))
        self.curve_button = QtWidgets.QPushButton('Use selected curve')
        self.curve_button.clicked.connect(self._pick_curve)
        form.addRow('Curve', self.curve_button)
        self.rows['curve'] = (form, self.curve_button)

        self.w['messy'] = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.w['messy'].setRange(0, 100)
        self.w['messy'].valueChanged.connect(self._changed)
        messy = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(messy)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QtWidgets.QLabel('Neat'))
        row.addWidget(self.w['messy'], 1)
        row.addWidget(QtWidgets.QLabel('Messy'))
        form.addRow('Tidiness', messy)

        self.w['seed'] = QtWidgets.QSpinBox()
        self.w['seed'].setRange(1, 99999)
        self.w['seed'].setFixedWidth(100)
        self.w['seed'].setKeyboardTracking(False)
        self.w['seed'].valueChanged.connect(self._changed)
        shuffle = QtWidgets.QPushButton('Try another')
        shuffle.setToolTip('Same settings, a different tangle')
        shuffle.clicked.connect(lambda: self.w['seed'].setValue(self.w['seed'].value() % 99999 + 1))
        seed = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(seed)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.w['seed'])
        row.addWidget(shuffle)
        row.addStretch(1)
        form.addRow('Variation', seed)

        self._add(form, 'coilDiameter', 'Coil width', _Number(5, 300, 1, curve=1.6, limit=5000))
        self._add(form, 'holeDiameter', 'Hole width', _Number(0, 200, 1, curve=1.6, limit=5000,
                                                              tip='0 winds right into the middle'))
        self._add(form, 'hangDrop', 'Hang length', _Number(10, 300, 1, curve=1.6, limit=5000, tip=(
            'Roughly how far the loops hang. Adjusted a little so they come out whole')))
        self._add(form, 'hookDiameter', 'Hook thickness', _Number(0.5, 30, 1, curve=1.6, limit=500))
        self._add(form, 'hookWidth', 'Hook width', _Number(2, 60, 1, curve=1.6, limit=500,
                                                           tip='Room for loops side by side before they stack up'))
        self._add(form, 'looseEnd', 'Loose end', _Number(0, 200, 1, curve=1.6, limit=5000))
        self._add(form, 'buildHook', '', _Check('Build the hook too'))

        # knots and joiners
        form = self._section(layout, 'Knots and joiners')
        self._add(form, 'fitKind', 'Add', _Choice([('none', 'None')]))
        self._add(form, 'fitCount', 'How many', _Whole(1, core.MAX_FITTINGS))
        self._add(form, 'fitStart', 'From', _Number(0, 100, 1, suffix=' %', tip='How far along the first one goes'))
        self._add(form, 'fitEnd', 'To', _Number(0, 100, 1, suffix=' %', tip='How far along the last one goes'))
        self._add(form, 'fitSize', 'Size', _Number(1, 3, 2, suffix=' x', tip=(
            'Joiners get bigger. Knots get looser, as they are tied in the same rope')))
        self._add(form, 'fitEven', '', _Check('Evenly spaced', 'Turn off to choose and place each one yourself'))
        self._add(form, 'fitList', '', _FittingList())

        # what comes out
        form = self._section(layout, 'Model')
        self._add(form, 'detail', 'Detail', _Choice([(0, 'Low'), (1, 'Medium'), (2, 'High')]))
        self._add(form, 'uvMode', 'UVs', _Choice(list(core.UV_MODES.items()), tip=(
            'Tiling: strands share UV space, for repeating textures.\n'
            'Unique: everything has its own space, for painting and baking.')))
        self._add(form, 'separateLinks', '', _Check('Each link a separate object',
                                                    'For rigging or simulation. Slower to update'))
        self._add(form, 'keepCurve', '', _Check('Add a centreline curve', 'For rigging, or to drive something else'))

        layout.addStretch(1)

        row = QtWidgets.QHBoxLayout()
        self.create_button = QtWidgets.QPushButton('Create')
        self.create_button.setMinimumHeight(30)
        self.create_button.clicked.connect(self._create)
        self.edit_button = QtWidgets.QPushButton('Edit selected')
        self.edit_button.setMinimumHeight(30)
        self.edit_button.setToolTip('Pick up the settings of one made earlier')
        self.edit_button.clicked.connect(self._edit_selected)
        row.addWidget(self.create_button, 2)
        row.addWidget(self.edit_button, 1)
        outer.addLayout(row)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(34)
        self.status.setAlignment(QtCore.Qt.AlignTop)
        outer.addWidget(self.status)

        self._load(core.DEFAULTS)
        self._list_targets()
        self._watch()
        self._say('Create one, then move any slider to change it.')
        screen = self.screen().availableGeometry().height()
        self.resize(460, min(self.settings.sizeHint().height() + 330, screen - 80))

    # building the form

    def _section(self, layout, title):
        box = QtWidgets.QGroupBox(title)
        form = QtWidgets.QFormLayout(box)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.ExpandingFieldsGrow)
        layout.addWidget(box)
        return form

    def _add(self, form, key, label, widget):
        form.addRow(label, widget)
        widget.changed.connect(self._changed)
        self.w[key] = widget
        self.rows[key] = (form, widget)

    def _sync(self):
        """Show only the settings that matter for this type and pattern."""
        kind, pattern = self.w['type'].value(), self.w['pattern'].value()
        twisted = kind in ('rope_twisted', 'rope_cablelaid')
        chain = kind.startswith('chain')
        on_ground = pattern in ('coil', 'eight')
        visible = dict(
            strands=twisted, weave=kind == 'rope_braided', carriers=kind == 'rope_braided',
            twist=kind.startswith('rope'),
            leftHanded=twisted or kind in ('cable_twisted', 'cable_steel'),
            curve=pattern == 'curve', coilDiameter=on_ground, holeDiameter=pattern == 'coil',
            hangDrop=pattern == 'hook', hookDiameter=pattern == 'hook', hookWidth=pattern == 'hook',
            buildHook=pattern == 'hook', looseEnd=on_ground or pattern == 'hook', separateLinks=chain)
        for key, on in visible.items():
            form, widget = self.rows[key]
            form.setRowVisible(widget, bool(on))
        self._sync_fittings(kind)
        label = 'Ball size' if kind == 'chain_ball' else 'Link wire' if chain else 'Thickness'
        form, widget = self.rows['thickness']
        form.labelForField(widget).setText(label)
        name = self._curve.rpartition('|')[2]
        self.curve_button.setText('Using %s (click to change)' % name if name else 'Use selected curve')

    def _sync_fittings(self, kind):
        allowed = [(k, core.FITTINGS[k]['label']) for k in core.fittings_for(kind)]
        self.w['fitKind'].setItems([('none', 'None')] + allowed)
        self.w['fitList'].setItems([(k, label.split(' - ')[-1].capitalize()) for k, label in allowed])
        pick, count, even = (self.w[k].value() for k in ('fitKind', 'fitCount', 'fitEven'))
        on = pick != 'none'
        if on and not even:
            # follow the number: new ones start out as the picked kind, at the end
            rows = self.w['fitList'].value()
            if not rows:
                a, b = self.w['fitStart'].value(), self.w['fitEnd'].value()
                rows = [[pick, a + (b - a) * k / max(count - 1, 1)] for k in range(count)]
            while len(rows) < count:
                rows.append([pick, min(rows[-1][1] + 5.0, 100.0)])
            if rows[:count] != self.w['fitList'].value():
                self.w['fitList'].setValue(rows[:count])
        elif even and not self._loading:
            self.w['fitList'].setValue([])      # start again from the even spacing
        for key, show in dict(fitCount=on, fitSize=on and not kind.startswith('chain_') or on and kind == 'chain_ball',
                              fitEven=on, fitStart=on and even, fitEnd=on and even and count > 1,
                              fitList=on and not even).items():
            form, widget = self.rows[key]
            form.setRowVisible(widget, bool(show))
        form, widget = self.rows['fitStart']
        form.labelForField(widget).setText('From' if count > 1 else 'Position')

    # settings in and out

    def _params(self):
        out = {k: w.value() for k, w in self.w.items()}
        out['messy'] = self.w['messy'].value() / 100.0
        out['curve'] = self._curve
        if out['fitKind'] == 'none':
            out['fitEven'] = True               # 'None' turns them all off
        return out

    def _load(self, params):
        self._loading = True
        try:
            # what can be fitted depends on the type, so the lists come first
            allowed = [(k, core.FITTINGS[k]['label']) for k in core.fittings_for(params['type'])]
            self.w['fitKind'].setItems([('none', 'None')] + allowed)
            self.w['fitList'].setItems([(k, label.split(' - ')[-1].capitalize()) for k, label in allowed])
            for key, widget in self.w.items():
                widget.setValue(int(round(params[key] * 100)) if key == 'messy' else params[key])
            self._curve = params['curve']
        finally:
            self._loading = False
        self._sync()

    def _say(self, text, problem=False):
        self.status.setText(text)
        self.status.setStyleSheet('color:#e8a05c;' if problem else '')

    def _target_group(self):
        found = cmds.ls(self._target, long=True) if self._target else []
        return found[0] if found else None

    # switching between the ones in the scene

    def _watch(self):
        """Follow the scene: what's selected, undo and redo, and new scenes."""
        self._jobs = []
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
        """Fill the Editing list, and show which one the sliders belong to."""
        box = self.target_box
        box.blockSignals(True)
        box.clear()
        box.addItem(NEW_LABEL, None)
        for grp in api.all_groups():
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
        """After undo, or in another scene, show what's really there."""
        self._timer.stop()
        grp = self._target_group()
        if grp:
            self._show_settings(grp)
        else:
            self._target = None
        self._list_targets()

    def _show_settings(self, grp):
        self._load(api.settings(grp))

    def _edit(self, grp):
        """Point the window at one that's already in the scene."""
        self._flush()
        self._target = cmds.ls(grp, uuid=True)[0]
        self._show_settings(grp)
        self._list_targets()
        self._say('Editing %s. Move any slider to change it.' % grp.rpartition('|')[2])

    def _release(self, text):
        self._flush()
        self._target = None
        self._list_targets()
        self._say(text)

    def _selection_changed(self):
        groups = api.selected_groups()
        # the last one clicked, unless it's the one already being edited
        if groups and self._target_group() not in groups:
            self._edit(groups[-1])

    # actions

    def _changed(self, *_):
        if self._loading:
            return
        self._sync()
        if self._target_group():
            # wait for the slider to pause; longer for models that take longer
            self._timer.start(int(min(60 + self._cost * 400, 700)))

    def _run(self, job):
        start = time.time()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            grp, info = job()
        except api.RopeGenError as err:
            self._say(str(err), problem=True)
            return
        except Exception as err:
            self._say('Something went wrong: %s' % err, problem=True)
            raise
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._cost = time.time() - start
        self._target = cmds.ls(grp, uuid=True)[0]
        self._list_targets()
        self._say('%s:  %s' % (grp.rpartition('|')[2], api.describe(api.settings(grp), info)))

    def _create(self):
        self._flush()
        self._run(lambda: api.create(**self._params()))

    def _update_target(self):
        grp = self._target_group()
        if grp:
            self._run(lambda: api.rebuild(grp, **self._params()))

    def _edit_selected(self):
        groups = api.selected_groups()
        if not groups:
            self._say('Select a rope, cable or chain made by this tool first.', problem=True)
            return
        self._edit(groups[-1])

    def _pick_curve(self):
        curve = api.selected_curve()
        if not curve:
            self._say('Select a NURBS curve first.', problem=True)
            return
        self._curve = curve
        self._changed()
        self._say('Following %s.' % curve.rpartition('|')[2])
