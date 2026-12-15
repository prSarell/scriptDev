"""accessGen_api -- builds ladders, stairs and scaffolding in the Maya scene.

    import accessGen_api as api
    grp, info = api.create(['tank'], kind='ladder', style='refinery')
    api.create(['shed.f[2]'], kind='scaffold', style='iron')
    api.create(['loc1', 'loc2'], kind='stairs')          # from one point to another
    api.create([], kind='stairs', stairs='spiral', height=500)
    api.rebuild(grp, position=20)

Settings and source stay on the group, so it can be changed at any time.
"""
import numpy as np
import maya.cmds as cmds

import accessGen_core as core
import panelGen_api as panels
from accessGen_core import AccessGenError
from modelKit_scene import SceneTool
from panelGen_surface import PanelGenError

MATERIALS = {            # colour, metal, roughness
    'building': ((0.55, 0.57, 0.58), 0.9, 0.35), 'refinery': ((0.42, 0.45, 0.47), 0.8, 0.45),
    'iron': ((0.07, 0.075, 0.08), 0.6, 0.50), 'timber': ((0.36, 0.22, 0.11), 0.0, 0.70),
    'scifi': ((0.42, 0.45, 0.48), 0.5, 0.35), 'yellow': ((0.80, 0.45, 0.02), 0.0, 0.40),
    'boards': ((0.50, 0.34, 0.18), 0.0, 0.75), 'poles': ((0.30, 0.18, 0.09), 0.0, 0.80),
    'rope': ((0.50, 0.38, 0.20), 0.0, 0.90), 'clamps': ((0.28, 0.27, 0.26), 0.9, 0.45),
    'dark': ((0.08, 0.09, 0.105), 0.4, 0.45), 'netting': ((0.05, 0.22, 0.11), 0.0, 0.80),
    'lights': ((0.10, 0.75, 1.0), 0.0, 0.30),
    'primer': ((0.24, 0.085, 0.05), 0.2, 0.65), 'lagging': ((0.58, 0.60, 0.61), 1.0, 0.32),
    'pipeRust': ((0.27, 0.13, 0.07), 0.3, 0.70), 'pipeGreen': ((0.07, 0.22, 0.16), 0.1, 0.45),
    'valve': ((0.04, 0.16, 0.38), 0.0, 0.40), 'wheel': ((0.55, 0.03, 0.02), 0.0, 0.40), 'lamp': ((0.90, 0.88, 0.78), 0.0, 0.30),
}
NAMES = {'ladder': 'Ladder', 'stairs': 'Stairs', 'scaffold': 'Scaffold'}
TIMBERED = ('standards', 'ledgers', 'transoms', 'braces', 'ties', 'guards')


GROWN = {'additions': 'primer', 'pipes': 'lagging', 'pipesB': 'pipeRust', 'pipesC': 'pipeGreen', 'vessels': 'lagging', 'valves': 'valve',
         'wheels': 'wheel', 'lamps': 'lamp', 'flanges': 'clamps', 'hoist': 'yellow'}


def _look(part, params):
    style, deck = params['style'], params['deck']
    if part in ('lights', 'netting'):
        return part
    if part == 'lashings':
        return 'rope'
    if part in GROWN:                                      # what was added on over the years
        return 'timber' if part == 'additions' and style == 'timber' else 'scifi' if part == 'additions' and style == 'scifi' else GROWN[part]
    if part in ('grips', 'panels'):
        return 'dark'
    if part in ('couplers', 'fixings'):
        return style if style == 'scifi' else 'clamps'
    if part in ('decks', 'treads', 'risers'):
        return {'planks': 'boards', 'panel': 'dark'}.get(deck, style)
    if part == 'toeboards':
        return {'refinery': 'yellow', 'scifi': 'scifi'}.get(style, 'boards')
    if style == 'refinery' and part in ('handrails', 'cage', 'guards', 'rails'):
        return 'yellow'
    if style == 'iron' and params['kind'] == 'scaffold' and part in TIMBERED:
        return 'poles'
    return style


POSITIVE = ('scale', 'heft', 'height', 'ladderWidth', 'rungGap', 'cageFrom', 'pitch', 'stairWidth', 'riser', 'going', 'deckWidth', 'bay', 'lift')
LEAST = dict(ladderWidth=15, rungGap=10, stairWidth=30, riser=8, going=8, deckWidth=40, bay=80, lift=110, height=20)


def clean(params):
    """Defaults filled in, unknown keys dropped, values made safe."""
    p = dict(core.DEFAULTS)
    if params.get('style') in core.STYLES:
        p.update(core.style_settings(params['style']))
    p.update({k: v for k, v in params.items() if k in core.DEFAULTS})
    for key, allowed in (('kind', core.KINDS), ('style', core.STYLES), ('ladder', core.LADDERS), ('stairs', core.STAIRS), ('cage', core.CAGES),
                         ('rails', core.RAILS), ('deck', core.DECKS), ('brace', core.BRACES), ('access', core.ACCESS),
                         ('decked', core.DECKED), ('uvMode', core.UV_MODES)):
        if p[key] not in allowed:
            raise AccessGenError('Unknown %s: %s' % (key, p[key]))
    for key in POSITIVE:
        if not p[key] > 0:
            raise AccessGenError('%s has to be more than zero.' % key)
        p[key] = max(float(p[key]), LEAST.get(key, 0))
    for key in ('ladderGap', 'stairGap', 'topDeck', 'wallGap'):
        p[key] = max(float(p[key]), 0.0)
    for key in ('wear', 'messy', 'grown'):
        p[key] = min(max(float(p[key]), 0.0), 1.0)
    for key in ('missing', 'position'):
        p[key] = min(max(float(p[key]), 0.0), 100.0)
    p['flight'] = min(max(int(p['flight']), 3), 60)
    p['levels'] = min(max(int(p['levels']), 0), 60)
    p['detail'] = min(max(int(p['detail']), 0), 2)
    p['seed'] = max(int(p['seed']), 0)
    return p


tool = SceneTool('accessGen', clean, MATERIALS, _look, lambda p: p['style'] + NAMES[p['kind']] + '_GRP')
find_group, selected_groups, all_groups = tool.find_group, tool.selected_groups, tool.all_groups
settings, source, children = tool.settings, tool.source, tool.children


# ── what it goes on ──────────────────────────────────────────────────────────

def pick(items=None):
    """Turn a selection into a source: objects, faces, two points, or nothing."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    if not items:
        return dict(items=[], points=[])
    flat, points, rest = cmds.ls(items, flatten=True, long=True), [], []
    for item in flat:
        node, _, part = item.partition('.')
        bare = not part and not panels._shapes(node) and not cmds.listRelatives(node, children=True, type='transform')
        if part.startswith('vtx[') or part.startswith('cv['):
            if cmds.nodeType(node) != 'transform':
                node = cmds.listRelatives(node, parent=True, fullPath=True)[0]
            points.append([cmds.ls(node, uuid=True)[0], node.rpartition('|')[2], part])
        elif bare and cmds.objectType(node, isAType='transform'):
            points.append([cmds.ls(node, uuid=True)[0], node.rpartition('|')[2], ''])
        else:
            rest.append(item)
    if points and not rest:
        if len(points) != 2:
            raise AccessGenError('Select two points: the bottom and the top. You have %d.' % len(points))
        return dict(items=[], points=points)
    out = []
    for item in rest:
        node = item.partition('.')[0]
        if find_group(node):
            raise AccessGenError('That is already made by this tool. Select the object it should stand against.')
        made = panels.find_group(node)
        if made:                                           # panelling: use what's under it
            found = [panels._node(e) for e in panels.source(made)]
            rest_ = [n for n in found if n]
        elif _framed(node):
            rest_ = _framed(node)
        else:
            rest_ = [item]
        out += [n for n in rest_ if n not in out]
    return dict(items=panels.pick(out), points=[])


def _framed(node):
    """The building under a frame made by the Frame tool."""
    try:
        import frameGen_api
    except ImportError:
        return None
    grp = frameGen_api.find_group(node)
    return [n for e in frameGen_api.source(grp)['shell'] for n in cmds.ls(e[0], long=True)] if grp else None


def describe_source(src):
    if not src:
        return ''
    if src['points']:
        return 'from %s to %s' % tuple((p[1] + ('.' + p[2] if p[2] else '')) for p in src['points'])
    return panels.describe_source(src['items']) or 'nothing: stands on its own'


def read(src):
    """(surface, the picked part of it, points)."""
    if src['points']:
        at = []
        for uid, name, part in src['points']:
            node = (cmds.ls(uid, long=True) or [None])[0]
            if not node:
                raise AccessGenError('%s has been deleted.' % name)
            if part:
                if not cmds.objExists(node + '.' + part):
                    raise AccessGenError('%s.%s is not there any more.' % (name, part))
                at.append(cmds.pointPosition(node + '.' + part, world=True))
            else:
                at.append(cmds.xform(node, query=True, worldSpace=True, rotatePivot=True))
        return None, None, panels._from_scene(np.array(at, float))
    if not src['items']:
        return None, None, None
    for uid, name, _ in src['items']:
        if not cmds.ls(uid):
            raise AccessGenError('%s has been deleted, so there is nothing to stand against.' % name)
    whole = panels.read([[uid, name, []] for uid, name, _ in src['items']])
    return whole, panels.read(src['items']) if any(e[2] for e in src['items']) else None, None


def suggest_scale(src):
    surface, _, points = read(src)
    if points is not None:
        tall = abs(points[0][1] - points[1][1])
        return 1.0 if tall >= 60 else 0.01
    return 1.0 if surface is None else core.suggested_scale(surface)


# ── building ─────────────────────────────────────────────────────────────────

def _whole(parts):
    return ('fixings', 'couplers', 'lashings')


def create(items=None, **kwargs):
    """Make one against the selection (or items). Returns (group, info)."""
    params = clean(kwargs)
    src = items if isinstance(items, dict) else pick(items)
    parts, info = core.build(params, *read(src))           # fails before touching the scene
    return tool.create(params, src, parts, (), _whole(parts)), info


def rebuild(grp, src=None, **kwargs):
    """Change settings (or the source) of an existing one, in place. Returns (group, info)."""
    found = find_group(grp)
    if not found:
        raise AccessGenError('%s was not made by this tool.' % grp)
    was = settings(found)
    start = dict(was)
    if kwargs.get('style', was['style']) != was['style']:
        start.update(core.style_settings(kwargs['style']))
    start.update(kwargs)
    params = clean(start)
    src = src or source(found)
    parts, info = core.build(params, *read(src))
    return tool.rebuild(found, params, src, parts, (), _whole(parts)), info


def describe(params, info):
    """One plain line about what was built."""
    bits = []
    for key, name in (('bays', 'bay'), ('levels', 'level'), ('steps', 'step'), ('rungs', 'rung')):
        if info[key] and not (info['kind'] == 'scaffold' and key in ('steps', 'rungs')):
            bits.append('{:,} {}{}'.format(info[key], name, '' if info[key] == 1 else 's'))
    bits.append('%.1f m high' % (info['height'] / 100))
    bits.append('{:,} faces'.format(info['faces']))
    return ',  '.join(bits)
