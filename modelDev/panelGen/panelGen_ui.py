"""panelGen_ui -- window for the panelling tool.

    import panelGen_ui; panelGen_ui.show()
"""
import time

from PySide6 import QtCore, QtWidgets
from shiboken6 import isValid, wrapInstance
from maya import OpenMayaUI as omui
import maya.cmds as cmds

import panelGen_core as core
import panelGen_api as api

TITLE = 'Panels & Windows'
WINDOW_NAME = 'panelGenWindow'
NEW_LABEL = 'New panels'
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
    _win = PanelGenUI(parent)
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


class _Percent(QtWidgets.QWidget):
    """0 to 100% slider with words at each end. Its value is 0 to 1."""
    changed = QtCore.Signal()

    def __init__(self, low, high, tip=''):
        super().__init__()
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.setRange(0, 100)
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QtWidgets.QLabel(low))
        row.addWidget(self.slider, 1)
        row.addWidget(QtWidgets.QLabel(high))
        self.setToolTip(tip)
        self.slider.valueChanged.connect(lambda *_: self.changed.emit())

    def value(self):
        return self.slider.value() / 100.0

    def setValue(self, value):
        self.slider.setValue(int(round(value * 100)))


class _TargetList(QtWidgets.QComboBox):
    """Everything this tool has made, for switching between them."""
    opening = QtCore.Signal()

    def showPopup(self):
        self.opening.emit()                  # up to date each time it's opened
        super().showPopup()


# ── window ───────────────────────────────────────────────────────────────────

class PanelGenUI(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setObjectName(WINDOW_NAME)
        self.setMinimumWidth(480)
        self._target = None          # the one being edited, as a UUID
        self._last = None            # the one before, which Move to selection can still move
        self._source = []            # the surface it's on, or the one picked for the next
        self._loading = False
        self._scaled = False         # has anyone chosen a scale?
        self._cost = 0.2             # how long the last rebuild took
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._update_target)
        self.w, self.rows = {}, {}

        outer = QtWidgets.QVBoxLayout(self)
        line = QtWidgets.QHBoxLayout()
        self.target_box = _TargetList()
        self.target_box.setToolTip('Which one the sliders change. Selecting one in the scene switches to it too')
        self.target_box.opening.connect(self._list_targets)
        self.target_box.activated.connect(self._target_chosen)
        line.addWidget(QtWidgets.QLabel('Editing'))
        line.addWidget(self.target_box, 1)
        outer.addLayout(line)
        pick = QtWidgets.QHBoxLayout()
        self.source_label = QtWidgets.QLabel()
        self.source_button = QtWidgets.QPushButton('Move to selection')
        self.source_button.setToolTip('Takes the panels you were just editing off their surface and puts them on the selected one.\nTo panel something else as well, select it and click Create')
        self.source_button.clicked.connect(self._pick)
        pick.addWidget(QtWidgets.QLabel('Surface'))
        pick.addWidget(self.source_label, 1)
        pick.addWidget(self.source_button)
        outer.addLayout(pick)
        self.tabs = QtWidgets.QTabWidget()
        outer.addWidget(self.tabs, 1)

        form = self._tab('Panels')
        self._add(form, 'style', 'Style', _Choice([(k, core.STYLES[k]['label']) for k in core.STYLE_ORDER]))
        self._add(form, 'scale', 'Scale', _Number(0.05, 3, 2, suffix=' x', curve=2.0, limit=100, tip=(
            'Sizes everything together. 1 is real life: lower it for small props and miniatures')))
        self._add(form, 'width', 'Panel width', _Number(5, 600, 1, curve=2.0, limit=20000, tip=(
            'Adjusted a little so a whole number fits')))
        self._add(form, 'height', 'Panel height', _Number(5, 600, 1, curve=2.0, limit=20000))
        self._add(form, 'thickness', 'Thickness', _Number(0.05, 20, 2, curve=2.0, limit=500))
        self._add(form, 'gap', 'Gap', _Number(0, 10, 2, curve=1.6, limit=200))
        self._add(form, 'bevel', 'Bevel', _Number(0, 5, 2, curve=1.6, limit=100))
        self._add(form, 'bevelSteps', 'Bevel roundness', _Number(1, 8, 0, suffix='', limit=12, tip=(
            'How many faces go round each bevelled edge. 1 is a plain chamfer, 3 or more looks smooth')))
        self._add(form, 'overlap', 'Side overlap', _Number(0, 60, 1, curve=1.6, limit=1000))
        self._add(form, 'endLap', 'End overlap', _Number(0, 100, 1, curve=1.6, limit=1000, tip=(
            'How far each row of sheets comes down over the one below')))
        self._add(form, 'waveWidth', 'Wave width', _Number(2, 60, 1, curve=1.6, limit=1000))
        self._add(form, 'waveDepth', 'Wave depth', _Number(0, 15, 1, curve=1.6, limit=500))
        self._add(form, 'stagger', 'Stagger', _Percent('In line', 'Like bricks'))
        self._add(form, 'vary', 'Randomness', _Percent('Regular', 'Random', tip='How much the panel sizes and depths vary'))
        self._add(form, 'extras', 'Extra detail', _Percent('Plain', 'Busy', tip='Hatches, pipes, equipment and raised plates'))
        self._add(form, 'vents', 'Vents', _Number(0, 60, 0, suffix='', curve=1.6, limit=999, tip=(
            'How many, over the whole object. 0 for none')))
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
        self._add(form, 'turn', '', _Check('Run the other way', 'Turns the rows, sheets and waves round by 90 degrees'))
        self._add(form, 'flip', '', _Check('Other side of the surface', 'For the inside of a room or a tank'))
        self._add(form, 'doors', '', _Check('Doors on one end', 'Goes on the smallest upright side'))

        form = self._tab('Bolts && trims')
        self._add(form, 'fixing', 'Bolts', _Choice(list(core.FIXINGS.items())))
        self._add(form, 'fixSize', 'Bolt size', _Number(0.2, 15, 2, curve=1.6, limit=200))
        self._add(form, 'fixSpacing', 'Bolt spacing', _Number(2, 150, 1, curve=1.6, limit=2000))
        self._add(form, 'trim', '', _Check('Trim the corners and edges', 'Angle iron, flashing or a box frame, to suit the style'))
        self._add(form, 'trimWidth', 'Trim width', _Number(1, 60, 1, curve=1.6, limit=1000))
        self._add(form, 'ribs', '', _Check('Steel beams', 'I-beams standing off the surface'))
        self._add(form, 'ribSpacing', 'Beam spacing', _Number(20, 1000, 1, curve=1.6, limit=20000))
        self._add(form, 'ribSize', 'Beam size', _Number(2, 80, 1, curve=1.6, limit=1000))

        form = self._tab('Wear')
        self._add(form, 'wear', 'Wear and tear', _Percent('New', 'Wrecked'))
        self._add(form, 'dents', 'Dents', _Percent('None', 'Lots'))
        self._add(form, 'bends', 'Bends', _Percent('None', 'Lots'))
        self._add(form, 'lifted', 'Lifted corners', _Percent('None', 'Lots'))
        self._add(form, 'messy', 'Tidiness', _Percent('Neat', 'Messy', tip='Panels slip, twist and sit unevenly'))
        self._add(form, 'missing', 'Missing panels', _Number(0, 60, 0, suffix=' %', limit=100))

        form = self._tab('Windows')
        self._add(form, 'window', 'Windows', _Choice([(k, core.WINDOWS[k]['label']) for k in core.WINDOW_ORDER]))
        self._add(form, 'winWidth', 'Width', _Number(5, 600, 1, curve=1.6, limit=10000))
        self._add(form, 'winHeight', 'Height', _Number(5, 600, 1, curve=1.6, limit=10000))
        self._add(form, 'winFill', '', _Check('As many as fit'))
        self._add(form, 'winCount', 'How many', _Whole(1, 200))
        self._add(form, 'winGap', 'Space between', _Number(0, 300, 1, curve=1.6, limit=5000))
        self._add(form, 'winRows', 'Rows', _Whole(1, 50))
        self._add(form, 'winLevel', 'Up the wall', _Number(0, 100, 0, suffix=' %'))
        self._add(form, 'panesX', 'Panes across', _Whole(1, 30))
        self._add(form, 'panesY', 'Panes up', _Whole(1, 30))
        self._add(form, 'winFrame', 'Frame', _Number(0.5, 30, 1, curve=1.6, limit=500))
        self._add(form, 'winBar', 'Glazing bars', _Number(0.2, 15, 1, curve=1.6, limit=200))
        self._add(form, 'winGlass', '', _Check('Glass'))
        self._add(form, 'winOpen', 'Opened', _Percent('Shut', 'Open', tip='How many have a section swung open'))
        self._add(form, 'winBroken', 'Broken panes', _Percent('None', 'Most'))

        form = self._tab('Model')
        self._add(form, 'detail', 'Detail', _Choice([(0, 'Low'), (1, 'Medium'), (2, 'High')]))
        self._add(form, 'uvMode', 'UVs', _Choice(list(core.UV_MODES.items())))
        self._add(form, 'original', 'Original surface', _Choice([
            ('auto', 'Hide it: panels take its place'), ('keep', 'Keep it: panels sit on top')], tip=(
                'It is never changed or deleted. Hidden, the panels stay inside its size, however thick\n'
                'they are. Kept, they are built outwards from it')))
        self._add(form, 'cornerAngle', 'Corner angle', _Number(5, 90, 0, suffix=' deg', tip=(
            'Edges sharper than this count as corners, where panels stop and trims go')))
        self._add(form, 'separate', '', _Check('Each panel a separate object', 'For breaking things apart. Slower to update'))

        row = QtWidgets.QHBoxLayout()
        self.create_button = QtWidgets.QPushButton('Create')
        self.create_button.setMinimumHeight(30)
        self.create_button.clicked.connect(self._create)
        self.edit_button = QtWidgets.QPushButton('Edit selected')
        self.edit_button.setMinimumHeight(30)
        self.edit_button.setToolTip('Pick up the settings of panels made earlier')
        self.edit_button.clicked.connect(self._edit_selected)
        row.addWidget(self.create_button, 2)
        row.addWidget(self.edit_button, 1)
        outer.addLayout(row)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(34)
        self.status.setAlignment(QtCore.Qt.AlignTop)
        outer.addWidget(self.status)

        self.w['style'].changed.connect(self._style_picked)
        self.w['window'].changed.connect(self._window_picked)
        self.w['scale'].changed.connect(self._scale_picked)
        self._load(core.DEFAULTS)
        self._list_targets()
        self._watch()
        self._say('Select an object or some faces, then click Create.')
        self.resize(480, min(690, self.screen().availableGeometry().height() - 80))

    # building the form

    def _tab(self, title):
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        page = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(page)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.ExpandingFieldsGrow)
        area.setWidget(page)
        self.tabs.addTab(area, title)
        return form

    def _add(self, form, key, label, widget):
        form.addRow(label, widget)
        # the style and window lists set other sliders first, see _style_picked
        if key not in ('style', 'window'):
            widget.changed.connect(self._changed)
        self.w[key] = widget
        self.rows[key] = (form, widget)

    def _sync(self):
        """Show only the settings that matter for this style."""
        v = {k: w.value() for k, w in self.w.items()}
        style, window = v['style'], v['window']
        panels, waves = style != 'none', style in ('iron', 'container')
        glazed, tooth = window != 'none', window == 'sawtooth'
        paned = glazed
        show = dict(
            width=panels, height=panels, thickness=panels, gap=style in ('scifi', 'plates', 'flat'),
            bevel=style in ('scifi', 'plates', 'flat'), bevelSteps=style in ('scifi', 'plates', 'flat') and v['bevel'] > 0, overlap=style in ('iron', 'plates'), endLap=style == 'iron',
            waveWidth=waves, waveDepth=waves, stagger=panels and style != 'container', vary=panels and style != 'container',
            extras=style == 'scifi', vents=style == 'scifi', doors=style == 'container',
            fixing=panels, fixSize=panels and v['fixing'] != 'none', fixSpacing=panels and v['fixing'] != 'none',
            trim=panels, trimWidth=panels and (v['trim'] or v['doors']), ribs=panels, ribSpacing=panels and v['ribs'],
            ribSize=panels and v['ribs'], dents=v['wear'] > 0, bends=v['wear'] > 0, lifted=v['wear'] > 0 and style != 'container',
            winWidth=glazed, winHeight=glazed and window != 'porthole', winFill=glazed and not tooth,
            winCount=glazed and not tooth and not v['winFill'], winGap=glazed and not tooth and v['winFill'],
            winRows=glazed and not tooth, winLevel=glazed and not tooth, panesX=paned, panesY=paned, winFrame=glazed,
            winBar=glazed and v['panesX'] * v['panesY'] > 1, winGlass=glazed,
            winOpen=window in ('factory', 'arched', 'sawtooth'), winBroken=glazed and v['winGlass'])
        for key, on in show.items():
            form, widget = self.rows[key]
            form.setRowVisible(widget, bool(on))
        for key, text in (('winWidth', 'Tooth depth' if tooth else 'Width'), ('winHeight', 'Tooth height' if tooth else 'Height'),
                          ('overlap', 'Seam overlap' if style == 'plates' else 'Side overlap')):
            form, widget = self.rows[key]
            form.labelForField(widget).setText(text)
        self.source_label.setText(api.describe_source(self._source) or 'whatever is selected')
        self.source_button.setEnabled(bool(self._movable()))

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

    def _style_picked(self):
        if not self._loading:
            self._load(core.style_settings(self.w['style'].value()))
            self._changed()

    def _window_picked(self):
        if not self._loading:
            self._load(core.window_settings(self.w['window'].value()))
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
        self._source = api.source(grp)
        p = api.settings(grp)
        self._load(p)
        try:                                 # was this scale chosen, or worked out?
            self._scaled = abs(api.suggest_scale(self._source, **dict(p, scale=1.0)) - p['scale']) > 0.001
        except api.PanelGenError:
            self._scaled = True

    def _edit(self, grp):
        """Point the window at some that are already in the scene."""
        self._flush()
        self._target = cmds.ls(grp, uuid=True)[0]
        self._show_settings(grp)
        self._list_targets()
        self._say('Editing %s. Move any slider to change it.' % grp.rpartition('|')[2])

    def _release(self, text):
        self._flush()
        self._last = self._target or self._last
        self._target, self._source = None, []
        self._list_targets()
        self._sync()
        self._say(text)

    def _selection_changed(self):
        groups = api.selected_groups()
        if groups:
            if self._target_group() not in groups:
                self._edit(groups[-1])
            return
        try:
            src = api.pick()
        except api.PanelGenError:
            return
        if not src:
            return                           # nothing selected: carry on with this one
        mine = {e[0] for e in self._source} if self._target_group() else set()
        if all(e[0] in mine and not e[2] for e in src):
            return                           # its own original, probably to edit it
        built = api.panelled(src)
        if built:
            self._edit(built)
            return
        # something new: let go of the last one, so the sliders can't change it
        if self._target:
            self._release('')
        self._source = src
        self._sync()
        self._say('New panels on %s. Set them up, then click Create.' % api.describe_source(src))

    def _movable(self):
        for uid in (self._target, self._last):
            found = cmds.ls(uid, long=True) if uid else []
            if found:
                return found[0]
        return None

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
        except api.PanelGenError as err:
            self._say(str(err), problem=True)
            return False
        except Exception as err:
            self._say('Something went wrong: %s' % err, problem=True)
            raise
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._cost = time.time() - start
        self._target = cmds.ls(grp, uuid=True)[0]
        self._source = api.source(grp)
        self._sync()
        self._list_targets()
        self._say('%s:  %s' % (grp.rpartition('|')[2], api.describe(api.settings(grp), info)))
        return True

    def _fit_scale(self, src):
        """Small props get small panels, unless a scale has been chosen."""
        if self._scaled:
            return
        size = api.suggest_scale(src, **dict(self._params(), scale=1.0))
        self._loading = True
        self.w['scale'].setValue(size)
        self._loading = False

    def _create(self):
        self._flush()

        def job():
            src = api.pick()
            if not src:
                raise api.PanelGenError('Select an object, a NURBS surface or some faces first.')
            self._fit_scale(src)
            return api.create(src, **self._params())
        self._run(job)

    def _update_target(self):
        grp = self._target_group()
        if grp:
            self._run(lambda: api.rebuild(grp, **self._params()))

    def _pick(self):
        """Move what's being edited on to another surface."""
        grp = self._movable()
        if not grp:
            return
        self._flush()

        def job():
            src = api.pick()
            if not src:
                raise api.PanelGenError('Select an object, a NURBS surface or some faces first.')
            return api.rebuild(grp, src)
        if self._run(job):
            self._show_settings(self._target_group())

    def _edit_selected(self):
        groups = api.selected_groups()
        if not groups:
            self._say('Select panels made by this tool first.', problem=True)
            return
        self._edit(groups[-1])
