"""accessGen_ui -- window for the ladder, stair and scaffolding tool.

    import accessGen_ui; accessGen_ui.show()
"""
import maya.cmds as cmds

import accessGen_api as api
import accessGen_core as core
import modelKit_ui as kit
from modelKit_ui import Check, Choice, Number, Percent

_win = None


def show():
    global _win
    _win = kit.show(AccessGenUI)
    return _win


class AccessGenUI(kit.KitWindow):
    TITLE = 'Ladders, Stairs and Scaffolding'
    WINDOW_NAME = 'accessGenWindow'
    NEW_LABEL = 'New'
    SOURCE_WORD = 'Against'
    HELLO = ('Select an object, some of its walls, or a bottom and a top point, then click Create. '
             'With nothing selected, ladders and stairs stand on their own.')
    LISTS = (('style', core.style_settings),)
    api, defaults = api, core.DEFAULTS

    def build_form(self):
        form = self.tab('Main')
        self.add(form, 'kind', 'Make', Choice(list(core.KINDS.items())))
        self.add(form, 'style', 'Style', Choice([(k, core.STYLES[k]['label']) for k in core.STYLE_ORDER]))
        self.add(form, 'scale', 'Scale', Number(0.005, 3, 3, suffix=' x', curve=2.0, limit=100, tip=(
            '1 is real size where 1 unit is 1 cm. Worked out from the size of the object')))
        self.add(form, 'position', 'Position', Number(0, 100, 1, suffix=' %', limit=100, tip=(
            'Slides it round the object. 50 is the middle of the longest side. For scaffolding, it moves the ladders or stairs')))
        self.add(form, 'fit', '', Check('Reach the top of the object'))
        self.add(form, 'height', 'Height', Number(50, 2000, 0, curve=1.5, limit=20000))
        self.add(form, 'bottom', 'Start above ground', Number(0, 500, 0, curve=1.4, limit=10000, tip='Measured from the lowest point of the object'))
        self.add(form, 'flip', '', Check('Flip', 'Climb the other way'))
        self.add(form, 'heft', 'Thickness', Number(0.4, 3, 2, suffix=' x', curve=1.4, limit=8, tip='How chunky all the parts are'))

        self.add(form, 'wear', 'Wear and tear', Percent('New', 'Battered', tip=(
            'Leans, settles, sags and bends it. Change Seed on the Finish tab for different damage')))

        form = self.tab('Ladder')
        self.ladder_tab = self.tabs.count() - 1
        self.add(form, 'ladder', 'Type', Choice(list(core.LADDERS.items())))
        self.add(form, 'ladderWidth', 'Width', Number(25, 120, 0, limit=400))
        self.add(form, 'rungGap', 'Rung spacing', Number(18, 50, 1, limit=200))
        self.add(form, 'ladderGap', 'Distance from wall', Number(5, 60, 1, limit=300))
        self.add(form, 'pitch', 'Steepness', Number(50, 82, 1, suffix=' deg', limit=82))
        self.add(form, 'over', '', Check('Rails carry on over the top'))
        self.add(form, 'cage', 'Safety cage', Choice(list(core.CAGES.items())))
        self.add(form, 'cageFrom', 'Cage starts at', Number(100, 400, 0, limit=5000))

        form = self.tab('Stairs')
        self.stairs_tab = self.tabs.count() - 1
        self.add(form, 'stairs', 'Shape', Choice(list(core.STAIRS.items())))
        self.add(form, 'stairWidth', 'Width', Number(50, 300, 0, limit=1500))
        self.add(form, 'riser', 'Step height', Number(12, 26, 1, limit=60, tip='Adjusted so a whole number of steps fits'))
        self.add(form, 'going', 'Step depth', Number(16, 45, 1, limit=150))
        self.add(form, 'flight', 'Most steps in a flight', Number(4, 30, 0, suffix='', limit=60, tip='Longer climbs get a landing'))
        self.add(form, 'topDeck', 'Top landing', Number(0, 400, 0, limit=3000))
        self.add(form, 'stairGap', 'Distance from wall', Number(0, 60, 1, limit=500))
        self.add(form, 'rails', 'Handrails', Choice(list(core.RAILS.items())))
        self.add(form, 'closed', '', Check('Closed at the back of each step'))

        form = self.tab('Scaffolding')
        self.scaffold_tab = self.tabs.count() - 1
        self.add(form, 'grown', 'Grown over time', Percent('As built', 'Chaos', tip=(
            'Platforms, ladders, pipes and braces added on over the years. Change Seed for another history')))
        self.add(form, 'piped', '', Check('Pipes running through it'))
        self.add(form, 'deckWidth', 'Width', Number(60, 250, 0, limit=800))
        self.add(form, 'wallGap', 'Distance from wall', Number(5, 100, 0, limit=1000))
        self.add(form, 'bay', 'Distance between posts', Number(120, 400, 0, limit=1500))
        self.add(form, 'lift', 'Height of each level', Number(140, 350, 0, limit=1000))
        self.add(form, 'levels', 'Levels', Number(0, 12, 0, suffix='', limit=60, tip='0 goes as high as the object needs'))
        self.add(form, 'follow', '', Check('Step with the height of the object', 'Off makes it the same height all round'))
        self.add(form, 'access', 'Way up', Choice(list(core.ACCESS.items())))
        self.add(form, 'brace', 'Cross bracing', Choice(list(core.BRACES.items())))
        self.add(form, 'decked', 'Boards', Choice(list(core.DECKED.items())))
        self.add(form, 'guards', '', Check('Guard rails'))
        self.add(form, 'ties', '', Check('Tied to the wall'))
        self.add(form, 'netting', '', Check('Netting round the outside'))

        form = self.tab('Finish')
        self.add(form, 'deck', 'Floors and steps', Choice(list(core.DECKS.items())))
        self.add(form, 'couplers', '', Check('Bolts, clamps and ropes'))
        self.add(form, 'lights', '', Check('Light strips'))
        self.add(form, 'messy', 'Tidiness', Percent('Neat', 'Messy', tip='Boards and posts sit a little out of line'))
        self.add(form, 'missing', 'Missing boards', Number(0, 60, 0, suffix=' %', limit=100))
        self.add_seed(form)
        self.add(form, 'detail', 'Detail', Choice([(0, 'Low'), (1, 'Medium'), (2, 'High')]))
        self.add(form, 'uvMode', 'UVs', Choice(list(core.UV_MODES.items())))
        self.add(form, 'separate', '', Check('Each piece a separate object', 'For breaking things apart. Slower to update'))

    def visible_rows(self, v):
        kind, boards = v['kind'], v['deck'] == 'planks'
        for tab, name in ((self.ladder_tab, 'ladder'), (self.stairs_tab, 'stairs'), (self.scaffold_tab, 'scaffold')):
            self.tabs.setTabVisible(tab, kind == name)
        points = bool(self._source and self._source['points'])
        against = bool(self._source and self._source['items']) or not self._source
        fixed, spiral = v['ladder'] == 'fixed', v['stairs'] == 'spiral'
        return dict(position=against and not points, fit=against and not points, height=not points and not (v['fit'] and against), bottom=against and not points,
                    flip=kind == 'stairs' and not points,
                    pitch=not fixed and not points, ladderGap=fixed, cage=fixed, cageFrom=fixed and v['cage'] != 'never',
                    stairs=not points, flight=not spiral, topDeck=not spiral, closed=not spiral, stairGap=against and not points,
                    piped=v['grown'] > 0,
                    follow=v['fit'] and not v['levels'],
                    lights=v['style'] == 'scifi', messy=boards or kind == 'scaffold', missing=kind == 'scaffold')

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
            return                                         # part way through picking points, perhaps
        if self._source and src == self._source:
            return
        if self._target:
            self._release('')
        self._source = src
        self._sync()
        self._say('Ready: %s. Click Create.' % api.describe_source(src))

    def _create(self):
        self._flush()

        def job():
            if api.selected_groups() and self._source:
                src = self._source                         # another one in the same place, to slide along
            else:
                src = api.pick()
            if not self._scaled or src != self._source:
                self._loading = True
                self.w['scale'].setValue(api.suggest_scale(src) if src['items'] or src['points'] else self.w['scale'].value())
                self._loading = False
            return api.create(src, **self._params())
        self._run(job)
