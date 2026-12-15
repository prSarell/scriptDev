"""pipeGen_ui -- window for the pipe and duct tool.

    import pipeGen_ui; pipeGen_ui.show()
"""
from PySide6 import QtWidgets
import maya.cmds as cmds

import modelKit_ui as kit
import pipeGen_api as api
import pipeGen_core as core
from modelKit_ui import Check, Choice, Number, Percent

_win = None


def show():
    global _win
    _win = kit.show(PipeGenUI)
    return _win


class PipeGenUI(kit.KitWindow):
    TITLE = 'Pipes and Ducts'
    WINDOW_NAME = 'pipeGenWindow'
    NEW_LABEL = 'New pipes'
    SOURCE_WORD = 'On'
    HELLO = ('Select an object or some of its faces, then click Create. '
             'Select doors and windows with it to go round them, or a curve to follow it.')
    LISTS = (('style', core.style_settings),)
    api, defaults = api, core.DEFAULTS

    def build_form(self):
        line = QtWidgets.QHBoxLayout()
        self.more_button = QtWidgets.QPushButton('Add selected curve, or objects to go round')
        self.more_button.clicked.connect(self._add_more)
        line.addWidget(self.more_button)
        self.drop_button = QtWidgets.QPushButton('Clear those')
        self.drop_button.clicked.connect(self._drop)
        line.addWidget(self.drop_button)
        self.top.addLayout(line)

        form = self.tab('Layout')
        self.add(form, 'style', 'Style', Choice([(k, core.STYLES[k]['label']) for k in core.STYLE_ORDER]))
        self.add(form, 'where', 'Where', Choice(list(core.WHERE.items()), tip='For whole objects. Faces you pick by hand are always used'))
        self.add(form, 'layout', 'Direction', Choice(list(core.LAYOUTS.items())))
        self.add(form, 'runs', 'Runs', Number(1, 16, 0, suffix='', limit=60, tip='On the biggest piece of surface. Smaller ones get fewer'))
        self.add(form, 'lanes', 'Side by side', Number(1, 6, 0, suffix='', limit=12, tip='Pipes in each run. Uses fewer where they won\'t fit'))
        self.add(form, 'layers', 'Layers', Number(1, 3, 0, suffix='', limit=4, tip='Higher layers cross over the ones below'))
        self.add(form, 'reach', 'Length', Number(10, 100, 0, suffix=' %', limit=100))
        self.add(form, 'wander', 'Turns', Percent('Straight', 'Lots'))
        self.add(form, 'edge', 'Keep from edges', Number(0, 100, 0, curve=1.5, limit=10000))
        self.add(form, 'ends', 'Ends', Choice(list(core.ENDS.items())))
        self.add(form, 'unit', '', Check('Start at an air con unit', 'Where there\'s room for one'))
        self.add_seed(form)

        form = self.tab('Size')
        self.add(form, 'scale', 'Scale', Number(0.005, 3, 3, suffix=' x', curve=2.0, limit=100, tip=(
            '1 is real size where 1 unit is 1 cm. Worked out from the size of the object')))
        self.add(form, 'size', 'Size', Number(1, 120, 1, curve=2.2, limit=1000, tip='How wide the pipes are'))
        self.add(form, 'vary', 'Different sizes', Percent('All the same', 'Very mixed'))
        self.add(form, 'flat', 'Duct depth', Number(0.25, 1, 2, suffix=' x width', limit=1.5))
        self.add(form, 'gap', 'Space between', Number(0.2, 3, 2, suffix=' x size', curve=1.5, limit=20))
        self.add(form, 'standoff', 'Distance from surface', Number(0.5, 60, 1, curve=1.8, limit=1000))
        self.add(form, 'bend', 'Bend size', Number(0.6, 6, 2, suffix=' x size', curve=1.7, limit=20))

        form = self.tab('Parts')
        self.add(form, 'joints', '', Check('Joints and flanges'))
        self.add(form, 'joint', 'Spacing', Number(40, 600, 0, limit=5000))
        self.add(form, 'supports', '', Check('Clamps and supports'))
        self.add(form, 'support', 'Spacing', Number(40, 600, 0, limit=5000))
        self.add(form, 'valves', 'Valves and boxes', Number(0, 100, 0, suffix=' %', limit=100))
        self.add(form, 'gauges', '', Check('Pressure gauges'))
        self.add(form, 'vents', 'Vents', Number(0, 100, 0, suffix=' %', limit=100))
        self.add(form, 'branches', 'Branches', Number(0, 100, 0, suffix=' %', limit=100, tip='Smaller pipes off to the side'))
        self.add(form, 'fixings', '', Check('Bolts'))
        self.add(form, 'lights', '', Check('Light strips'))

        form = self.tab('Finish')
        self.add(form, 'wear', 'Wear and tear', Percent('New', 'Worn', tip='Knocks pipes out of line and loses clamps'))
        self.add(form, 'missing', 'Missing supports', Number(0, 60, 0, suffix=' %', limit=100))
        self.add(form, 'detail', 'Detail', Choice([(0, 'Low'), (1, 'Medium'), (2, 'High')]))
        self.add(form, 'uvMode', 'UVs', Choice(list(core.UV_MODES.items())))
        self.add(form, 'separate', '', Check('Each pipe a separate object', 'For breaking things apart. Slower to update'))

    def visible_rows(self, v):
        air, drawn = v['style'] in core.AIR, bool(self._source and self._source['curves'])
        picked = bool(self._source and any(e[2] for e in self._source['items']))
        free = not drawn
        self.drop_button.setEnabled(bool(self._source and (self._source['curves'] or self._source['openings'])))
        return dict(where=free and not picked, layout=free, runs=free, layers=free, reach=free, wander=free, edge=free, unit=free and air,
                    flat=v['style'] == 'duct', joint=v['joints'], support=v['supports'], valves=not air,
                    gauges=v['style'] in ('industrial', 'iron') and v['valves'] > 0, vents=air, fixings=v['style'] not in ('spiral',),
                    lights=v['style'] == 'scifi', missing=v['supports'])

    def _selection_changed(self):
        groups = api.selected_groups()
        if groups:
            if self._target_group() not in groups:
                self._edit(groups[-1])
            return
        picked = cmds.ls(selection=True, long=True) or []
        if not picked:
            return
        try:
            src = api.pick()
        except core.PanelGenError:
            return
        if self._source and self._source['items']:
            if not src['items']:
                return                                     # a curve, for the button above
            known = {e[0] for k in ('items', 'openings') for e in self._source[k]}
            if all(e[0] in known and not e[2] for e in src['items']) and not any(e[2] for e in self._source['items']):
                return
            if self._target_group() and not src['openings'] and not src['curves'] and not any(e[2] for e in src['items']) and \
                    self._bulk(src) < 0.1 * self._bulk(self._source):
                return                                     # something small: perhaps to go round
        if self._target:
            self._release('')
        self._source = src
        self._sync()
        self._say('Ready: %s. Click Create.' % api.describe_source(src))

    @staticmethod
    def _bulk(src):
        nodes = [n for e in src['items'] for n in cmds.ls(e[0], long=True)]
        if not nodes:
            return 0.0
        b = cmds.exactWorldBoundingBox(nodes)
        size = sorted(b[k + 3] - b[k] for k in range(3))
        return size[1] * size[2] + 1e-9

    def _create(self):
        self._flush()

        def job():
            src = self._source
            if not api.selected_groups():
                now = api.pick()
                if now['items'] and not (src and [e[0] for e in now['items']] == [e[0] for e in src['items']] and now['items'] == src['items']
                                         and not now['openings'] and not now['curves']):
                    src = now
            if not src or not src['items']:
                raise core.PipeGenError(self.HELLO)
            if not self._scaled or src != self._source:
                self._loading = True
                self.w['scale'].setValue(api.suggest_scale(src))
                self._loading = False
            return api.create(src, **self._params())
        self._run(job)

    def _change(self, how):
        self._flush()
        grp = self._target_group()
        if not self._source or not self._source['items']:
            self._say('Select the surface first.', problem=True)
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

    def _add_more(self):
        self._change(api.with_more)

    def _drop(self):
        self._change(lambda src: dict(src, openings=[], curves=[]))
