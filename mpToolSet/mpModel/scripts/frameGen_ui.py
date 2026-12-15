"""frameGen_ui -- window for the building frame tool.

    import frameGen_ui; frameGen_ui.show()
"""
from PySide6 import QtWidgets
import maya.cmds as cmds

import frameGen_api as api
import frameGen_core as core
import modelKit_ui as kit
from modelKit_ui import Check, Choice, Number, Percent

_win = None


def show():
    global _win
    _win = kit.show(FrameGenUI)
    return _win


class FrameGenUI(kit.KitWindow):
    TITLE = 'Building Frame'
    WINDOW_NAME = 'frameGenWindow'
    NEW_LABEL = 'New frame'
    SOURCE_WORD = 'Building'
    HELLO = 'Select the building together with its doors and windows, then click Create.'
    LISTS = (('style', core.style_settings),)
    api, defaults = api, core.DEFAULTS

    def build_form(self):
        box = QtWidgets.QGroupBox('Selected')
        line = QtWidgets.QHBoxLayout(box)
        self.openings_button = QtWidgets.QPushButton('Add as doors or windows')
        self.openings_button.setToolTip('The frame leaves a trimmed opening round each one')
        self.openings_button.clicked.connect(lambda: self._change_source(api.with_openings))
        line.addWidget(self.openings_button)
        line.addSpacing(8)
        line.addWidget(QtWidgets.QLabel('Faces are'))
        self.role_buttons = {}
        for role, label, tip in (('roof', 'Roof', 'Gets rafters and purlins'), ('wall', 'Wall', 'Gets posts and side rails'),
                                 ('floor', 'Floor', 'Posts stand on it'), ('skip', 'Ignore', 'Gets nothing')):
            b = QtWidgets.QPushButton(label)
            b.setToolTip('Use this if the tool guessed wrong. ' + tip)
            b.clicked.connect(lambda *_, r=role: self._change_source(lambda s: api.with_role(s, r)))
            line.addWidget(b)
            self.role_buttons[role] = b
        self.top.addWidget(box)

        form = self.tab('Frame')
        self.add(form, 'style', 'Style', Choice([(k, core.STYLES[k]['label']) for k in core.STYLE_ORDER]))
        self.add(form, 'seen', 'Seen from', Choice(list(core.SEEN.items())))
        self.add(form, 'roofType', 'Roof', Choice(list(core.ROOFS.items())))
        self.add(form, 'scale', 'Scale', Number(0.005, 3, 3, suffix=' x', curve=2.0, limit=100, tip=(
            '1 is a real-size building where 1 unit is 1 cm. Worked out from the size of the building')))
        self.add(form, 'bay', 'Frame spacing', Number(150, 1200, 0, limit=5000, tip='Adjusted so a whole number fits, and to miss doorways'))
        self.add(form, 'heft', 'Beam size', Number(0.3, 3, 2, suffix=' x', curve=1.6, limit=8, tip='1 suits the width of the building'))
        self.add(form, 'middle', 'Middle posts', Number(0, 6, 0, suffix='', limit=20, tip='Rows of posts down the inside, for wide buildings'))
        self.add(form, 'brace', 'Cross bracing', Choice(list(core.BRACES.items())))
        self.add(form, 'clear', 'Room for cladding', Number(0, 30, 1, curve=1.6, limit=200, tip=(
            'Space between the walls and the frame, for panels made with the Panels tool')))
        self.add(form, 'turn', '', Check('Run the other way', 'Frames across the length instead of the width'))

        form = self.tab('Parts')
        self.add(form, 'frames', '', Check('Posts and rafters'))
        self.add(form, 'purlins', '', Check('Roof rails (purlins)'))
        self.add(form, 'purlinGap', 'Spacing', Number(40, 300, 0, limit=2000))
        self.add(form, 'girts', '', Check('Wall rails (girts)'))
        self.add(form, 'girtGap', 'Spacing', Number(40, 300, 0, limit=2000))
        self.add(form, 'posts', '', Check('Posts up the end walls'))
        self.add(form, 'postGap', 'Spacing', Number(100, 900, 0, limit=5000))
        self.add(form, 'doorFrames', '', Check('Frames round doors and windows'))
        self.add(form, 'footings', '', Check('Concrete footings'))
        self.add(form, 'plates', '', Check('Plates and brackets'))
        self.add(form, 'fixing', 'Bolts', Choice(list(core.FIXINGS.items())))

        form = self.tab('Windows')
        self.add(form, 'window', 'Add windows', Choice(list(core.WINDOWS.items()), tip=(
            'Windows you\'ve modelled are picked up when selected with the building. These are extra')))
        self.add(form, 'winPer', 'Between posts', Number(1, 6, 0, suffix='', limit=10))
        self.add(form, 'winWidth', 'Width', Number(30, 500, 0, limit=3000))
        self.add(form, 'winHeight', 'Height', Number(30, 400, 0, limit=3000))
        self.add(form, 'winSill', 'Height off floor', Number(0, 500, 0, limit=5000))
        self.add(form, 'winGlass', '', Check('Glass'))

        form = self.tab('Wear')
        self.add(form, 'wear', 'Wear and tear', Percent('New', 'Wrecked', tip='Bends the rails, more of them and further'))
        self.add(form, 'messy', 'Tidiness', Percent('Neat', 'Messy', tip='Rails sit a little out of line'))
        self.add(form, 'missing', 'Missing rails', Number(0, 60, 0, suffix=' %', limit=100))
        self.add_seed(form)

        form = self.tab('Model')
        self.add(form, 'detail', 'Detail', Choice([(0, 'Low'), (1, 'Medium'), (2, 'High')]))
        self.add(form, 'uvMode', 'UVs', Choice(list(core.UV_MODES.items())))
        self.add(form, 'shell', 'The building', Choice([('hide', 'Hide it'), ('show', 'Show it')], tip='It is never changed or deleted'))
        self.add(form, 'separate', '', Check('Each beam a separate object', 'For breaking things apart. Slower to update'))

    def visible_rows(self, v):
        glazed = v['window'] != 'none'
        return dict(brace=v['frames'], middle=v['frames'], purlinGap=v['purlins'], girtGap=v['girts'], postGap=v['posts'],
                    fixing=v['plates'], winPer=glazed, winWidth=glazed, winHeight=glazed, winSill=glazed, winGlass=glazed)

    def _selection_changed(self):
        groups = api.selected_groups()
        if groups:
            if self._target_group() not in groups:
                self._edit(groups[-1])
            return
        picked = cmds.ls(selection=True, long=True) or []
        if not picked:
            return
        if self._source and (any('.' in n for n in picked) or api.belongs(self._source, picked)):
            return                                         # faces or doors of this one, for the buttons above
        try:
            src = api.pick()
        except core.PanelGenError:
            return
        if not src or not src['shell']:
            return
        if self._target_group():
            built = api.framed(src)
            if built == self._target_group():
                return
            if not built and max(self._bulk(src), 1e-9) < 0.1 * self._bulk(self._source):
                return                                     # something small: probably a door to add
        built = api.framed(src)
        if built:
            self._edit(built)
            return
        if self._target:
            self._release('')
        self._source = src
        self._sync()
        self._say('New frame for %s. Set it up, then click Create.' % api.describe_source(src))

    @staticmethod
    def _bulk(src):
        nodes = [n for e in src['shell'] for n in cmds.ls(e[0], long=True)]
        if not nodes:
            return 0.0
        b = cmds.exactWorldBoundingBox(nodes)
        size = sorted(b[k + 3] - b[k] for k in range(3))
        return size[1] * size[2]

    def _create(self):
        self._flush()

        def job():
            src = api.pick() or None
            # keep faces and doors already pointed out for this building
            if self._source and not self._target_group() and (not src or api.belongs(self._source, cmds.ls(selection=True, long=True))):
                src = self._source
            if not src:
                raise core.FrameGenError(self.HELLO)
            if not self._scaled:
                self._loading = True
                self.w['scale'].setValue(api.suggest_scale(src))
                self._loading = False
            return api.create(src, **self._params())
        self._run(job)

    def _change_source(self, how):
        """The buttons that say what the selected things are."""
        self._flush()
        grp = self._target_group()
        if not self._source:
            self._say('Select the building first, then its faces or doors.', problem=True)
            return
        if grp:
            self._run(lambda: api.rebuild(grp, how(self._source)))
            return
        try:
            self._source = how(self._source)
        except core.PanelGenError as err:
            self._say(str(err), problem=True)
            return
        self._sync()
        self._say('Got it. Click Create when you\'re ready.')
