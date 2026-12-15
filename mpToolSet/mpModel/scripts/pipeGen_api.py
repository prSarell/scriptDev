"""pipeGen_api -- runs pipes and air conditioning ducts over surfaces in the Maya scene.

    import pipeGen_api as api
    grp, info = api.create(['factory', 'bigDoor'], style='industrial')
    api.create(['roomShape.f[3]'], style='duct')         # a ceiling
    api.create(['factory', 'curve1'], style='iron')      # follow a drawn curve
    api.rebuild(grp, seed=4)

Doors and windows selected with the surface are gone round. Settings and source
stay on the group, so it can be changed at any time.
"""
import numpy as np
import maya.api.OpenMaya as om2
import maya.cmds as cmds

import frameGen_api as frames
import panelGen_api as panels
import pipeGen_core as core
from modelKit_scene import SceneTool
from panelGen_surface import PanelGenError
from pipeGen_core import PipeGenError

MATERIALS = {            # colour, metal, roughness
    'industrial': ((0.50, 0.52, 0.54), 0.9, 0.35), 'iron': ((0.09, 0.085, 0.08), 0.6, 0.50),
    'plumbing': ((0.72, 0.33, 0.17), 1.0, 0.25), 'conduit': ((0.50, 0.52, 0.53), 0.9, 0.40),
    'air': ((0.62, 0.65, 0.67), 1.0, 0.35), 'scifi': ((0.30, 0.33, 0.37), 0.5, 0.35),
    'steelwork': ((0.30, 0.31, 0.32), 0.8, 0.45), 'ironwork': ((0.05, 0.05, 0.05), 0.5, 0.60),
    'fixings': ((0.20, 0.20, 0.20), 0.9, 0.40), 'brass': ((0.70, 0.50, 0.20), 1.0, 0.30), 'bronze': ((0.16, 0.11, 0.06), 0.7, 0.45),
    'blue': ((0.04, 0.16, 0.38), 0.0, 0.40), 'orange': ((0.80, 0.33, 0.03), 0.0, 0.40), 'red': ((0.55, 0.03, 0.02), 0.0, 0.40),
    'white': ((0.85, 0.85, 0.82), 0.0, 0.35), 'dark': ((0.02, 0.02, 0.025), 0.0, 0.60), 'lights': ((0.10, 0.75, 1.0), 0.0, 0.30),
}
VALVES = {'industrial': 'blue', 'iron': 'bronze', 'plumbing': 'brass', 'conduit': 'conduit', 'scifi': 'orange'}


def _look(part, params):
    style = params['style']
    if part in ('lights', 'fixings', 'dark'):
        return part
    if part in ('supports', 'clamps'):
        return 'ironwork' if style == 'iron' else 'steelwork'
    if part == 'wheels':
        return 'red'
    if part in ('dials', 'units'):
        return 'white'
    if part == 'valves':
        return VALVES.get(style, 'steelwork')
    return 'air' if style in core.AIR else style


def clean(params):
    """Defaults filled in, unknown keys dropped, values made safe."""
    p = dict(core.DEFAULTS)
    if params.get('style') in core.STYLES:
        p.update(core.style_settings(params['style']))
    p.update({k: v for k, v in params.items() if k in core.DEFAULTS})
    for key, allowed in (('style', core.STYLES), ('where', core.WHERE), ('layout', core.LAYOUTS), ('ends', core.ENDS), ('uvMode', core.UV_MODES)):
        if p[key] not in allowed:
            raise PipeGenError('Unknown %s: %s' % (key, p[key]))
    for key in ('size', 'scale', 'joint', 'support'):
        if not p[key] > 0:
            raise PipeGenError('%s has to be more than zero.' % key)
    p['size'] = max(float(p['size']), 0.2)
    for key in ('joint', 'support'):
        p[key] = max(float(p[key]), 10.0)
    for key, lo, hi in (('gap', 0.05, 20), ('standoff', 0.2, 1000), ('bend', 0.6, 20), ('edge', 0, 10000), ('vary', 0, 1), ('wander', 0, 1), ('wear', 0, 1),
                        ('flat', 0.15, 1.5), ('reach', 5, 100), ('valves', 0, 100), ('vents', 0, 100), ('branches', 0, 100), ('missing', 0, 100)):
        p[key] = min(max(float(p[key]), lo), hi)
    for key, lo, hi in (('runs', 1, 60), ('lanes', 1, 12), ('layers', 1, 4), ('detail', 0, 2), ('seed', 0, 10 ** 6)):
        p[key] = min(max(int(p[key]), lo), hi)
    return p


tool = SceneTool('pipeGen', clean, MATERIALS, _look, lambda p: p['style'] + ('Ducts' if p['style'] in core.AIR else 'Pipes') + '_GRP')
find_group, selected_groups, all_groups = tool.find_group, tool.selected_groups, tool.all_groups
settings, source, children = tool.settings, tool.source, tool.children


# ── what they go on ──────────────────────────────────────────────────────────

def _curves(node):
    if cmds.nodeType(node) == 'nurbsCurve':
        return cmds.listRelatives(node, parent=True, fullPath=True)
    return [cmds.listRelatives(s, parent=True, fullPath=True)[0] for s in
            cmds.listRelatives(node, allDescendents=True, fullPath=True, noIntermediate=True, type='nurbsCurve') or []]


def _entry(node):
    return [cmds.ls(node, uuid=True)[0], node.rpartition('|')[2]]


def pick(items=None):
    """Turn a selection into a source: surfaces or faces, things to go round, curves to follow."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    curves, rest = [], []
    for item in items or []:
        node = item.partition('.')[0]
        if find_group(node):
            raise PipeGenError('That is already pipework. Select the surface it should go on.')
        if '.' not in item and not panels._shapes(node) and _curves(node):
            curves += [_entry(c) for c in _curves(node) if _entry(c) not in curves]
        else:
            rest.append(item)
    openings = []
    if rest and not any('.' in i for i in rest):
        got = frames.pick(rest)                            # tells the building from its doors and windows
        if got:
            return dict(_sort(got['shell'] + got['openings']), curves=curves)
    return dict(items=panels.pick(rest) if rest else [], openings=openings, curves=curves)


def _sort(entries):
    """Surfaces, and things on them to go round. A bare wall has no thickness, so this goes by area."""
    nodes = {e[0]: cmds.ls(e[0], long=True)[0] for e in entries}
    clouds = {}
    for uid, node in nodes.items():
        box = cmds.exactWorldBoundingBox(node)
        clouds[uid] = np.concatenate(frames._points(node) or [panels._from_scene(np.array([box[:3], box[3:]]))])
    size = {uid: frames._extent(c) for uid, c in clouds.items()}
    most = max(size, key=lambda uid: size[uid][0] * size[uid][1])
    total = np.sort(np.ptp(np.concatenate(list(clouds.values())), axis=0))[::-1]
    items, openings = [], []
    for entry in entries:
        e = size[entry[0]]
        small = e[0] < 0.6 * total[0] and e[0] * e[1] < 0.3 * total[0] * total[1]
        if entry[0] != most and (frames.OPENING.search(entry[1]) or small and e[2] < 0.35 * e[1]):
            openings.append(entry)
        else:
            items.append(list(entry) + [[]])
    return dict(items=items, openings=openings)


def with_more(src, items=None):
    """The same source with the selected curves to follow, or objects to go round."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    out = dict(src, openings=list(src['openings']), curves=list(src['curves']))
    have = {e[0] for k in ('items', 'openings', 'curves') for e in src[k]}
    for item in items or []:
        node = item.partition('.')[0]
        if find_group(node):
            continue
        lines = [] if panels._shapes(node) else _curves(node)
        for n in lines or [cmds.listRelatives(s, parent=True, fullPath=True)[0] for s in panels._shapes(node)]:
            entry = _entry(n)
            if entry[0] not in have:
                have.add(entry[0])
                out['curves' if lines else 'openings'].append(entry)
    if len(have) == sum(len(src[k]) for k in ('items', 'openings', 'curves')):
        raise PipeGenError('Select a curve for pipes to follow, or objects for them to go round, then click this.')
    return out


def describe_source(src):
    if not src:
        return ''
    line = panels.describe_source(src['items']) or 'no surface yet'
    for key, word in (('openings', 'going round %d object%s'), ('curves', 'following %d curve%s')):
        n = len(src[key])
        if n:
            line += ',  ' + word % (n, '' if n == 1 else 's')
    return line


def _line(node):
    """Points along a curve, close together."""
    shape = cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True, type='nurbsCurve')[0]
    fn = om2.MFnNurbsCurve(om2.MSelectionList().add(shape).getDagPath(0))
    lo, hi = fn.knotDomain
    if fn.degree == 1:
        n = max(int(round(hi - lo)), 1)
        at = np.unique(np.concatenate([np.linspace(lo + i, min(lo + i + 1, hi), 25) for i in range(min(n, 400))]))
    else:
        at = np.linspace(lo, hi, min(max(60, 16 * fn.numSpans), 1200))
    pts = [fn.getPointAtParam(float(t), om2.MSpace.kWorld) for t in at]
    return panels._from_scene(np.array([[p.x, p.y, p.z] for p in pts]))


def read(src):
    """(surface, clouds to go round, curves)."""
    if not src or not src['items']:
        raise PipeGenError('Select an object, or some of its faces. Add a curve if you want pipes to follow one.')
    for uid, name, _ in src['items']:
        if not cmds.ls(uid):
            raise PipeGenError('%s has been deleted, so there is nothing to put pipes on.' % name)
    surface = panels.read(src['items'])
    size = float(np.ptp(surface.verts, axis=0).max())
    holes = []
    for uid, _ in src['openings']:                         # deleted ones simply stop counting
        for node in cmds.ls(uid, long=True):
            holes += frames._clumps(frames._points(node), 0.002 * size)
    curves = [_line(node) for uid, _ in src['curves'] for node in cmds.ls(uid, long=True)]
    if src['curves'] and not curves:
        raise PipeGenError('The curve these follow has been deleted.')
    return surface, holes, curves


def suggest_scale(src):
    return core.suggested_scale(read(src)[0])


def faces_where(src):
    """Faces picked by hand are wanted whichever way they face."""
    return 'all' if any(e[2] for e in src['items']) else None


# ── building ─────────────────────────────────────────────────────────────────

WHOLE = ('fixings', 'clamps', 'joints', 'dark', 'dials', 'wheels', 'lights')


def _params(params, src):
    return dict(params, where=faces_where(src) or params['where'])


def create(items=None, **kwargs):
    """Put pipes on a surface (the selection if none is given). Returns (group, info)."""
    params = clean(kwargs)
    src = items if isinstance(items, dict) else pick(items)
    parts, info = core.build(_params(params, src), *read(src))     # fails before touching the scene
    return tool.create(params, src, parts, (), WHOLE), info


def rebuild(grp, src=None, **kwargs):
    """Change settings (or the source) of an existing one, in place. Returns (group, info)."""
    found = find_group(grp)
    if not found:
        raise PipeGenError('%s was not made by this tool.' % grp)
    was = settings(found)
    start = dict(was)
    if kwargs.get('style', was['style']) != was['style']:
        start.update(core.style_settings(kwargs['style']))
    start.update(kwargs)
    params = clean(start)
    src = src or source(found)
    parts, info = core.build(_params(params, src), *read(src))
    return tool.rebuild(found, params, src, parts, (), WHOLE), info


def describe(params, info):
    """One plain line about what was built."""
    air = params['style'] in core.AIR
    bits = []
    for key, name in (('pipes', 'duct' if air else 'pipe'), ('valves', 'box' if params['style'] in ('conduit', 'scifi') else 'valve'), ('vents', 'vent')):
        if info[key]:
            bits.append('{:,} {}{}'.format(info[key], name, '' if info[key] == 1 else 'es' if name == 'box' else 's'))
    bits.append('%.0f m' % max(info['length'] / 100, 1))
    bits.append('{:,} faces'.format(info['faces']))
    line = ',  '.join(bits)
    if info['lost'] and not params['missing']:
        line += '.  %d run%s had no room' % (info['lost'], '' if info['lost'] == 1 else 's')
    return line
