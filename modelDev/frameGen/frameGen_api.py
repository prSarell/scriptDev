"""frameGen_api -- builds structural frames for buildings in the Maya scene.

    import frameGen_api as api
    grp, info = api.create(['shed', 'bigDoor'], style='timber')
    api.rebuild(grp, bay=450, window='sides')

Select the building together with any doors and windows: which is which is
worked out from their size and shape. Settings and source stay on the group.
"""
import re

import numpy as np
import maya.api.OpenMaya as om2
import maya.cmds as cmds

import frameGen_core as core
import panelGen_api as panels
from frameGen_core import FrameGenError
from modelKit_scene import SceneTool
from panelGen_surface import PanelGenError, components

MATERIALS = {            # colour, metal, roughness
    'steel': ((0.26, 0.06, 0.035), 0.2, 0.50), 'steelSmall': ((0.50, 0.52, 0.54), 0.9, 0.40),
    'iron': ((0.07, 0.075, 0.08), 0.6, 0.50), 'ironSmall': ((0.11, 0.11, 0.105), 0.6, 0.50),
    'timber': ((0.30, 0.17, 0.08), 0.0, 0.70), 'timberSmall': ((0.38, 0.24, 0.12), 0.0, 0.70),
    'box': ((0.40, 0.42, 0.45), 0.3, 0.40), 'boxSmall': ((0.09, 0.10, 0.115), 0.5, 0.40),
    'plates': ((0.08, 0.08, 0.085), 0.7, 0.45), 'fixings': ((0.28, 0.27, 0.26), 0.9, 0.40),
    'concrete': ((0.36, 0.35, 0.33), 0.0, 0.90), 'windowFrames': ((0.07, 0.08, 0.08), 0.3, 0.50),
    'glass': ((0.75, 0.88, 0.90), 0.0, 0.03),
}
MAIN = ('posts', 'rafters', 'webs', 'doorFrames')
OPENING = re.compile(r'door|window|gate|hatch|shutter|skylight', re.I)


def _look(part, params):
    style = params['style']
    if part == 'footings':
        return 'concrete'
    if part == 'plates':
        return 'plates' if style in ('timber', 'iron') else style
    if part in ('fixings', 'glass'):
        return part
    if part == 'windowFrames':
        return 'timber' if style == 'timber' else part
    return style if part in MAIN else style + 'Small'


def clean(params):
    """Defaults filled in, unknown keys dropped, values made safe."""
    p = dict(core.DEFAULTS)
    if params.get('style') in core.STYLES:
        p.update(core.style_settings(params['style']))
    p.update({k: v for k, v in params.items() if k in core.DEFAULTS})
    for key, allowed in (('style', core.STYLES), ('roofType', core.ROOFS), ('brace', core.BRACES), ('seen', core.SEEN),
                         ('fixing', core.FIXINGS), ('window', core.WINDOWS), ('uvMode', core.UV_MODES), ('shell', ('hide', 'show'))):
        if p[key] not in allowed:
            raise FrameGenError('Unknown %s: %s' % (key, p[key]))
    for key in ('scale', 'heft', 'bay', 'purlinGap', 'girtGap', 'postGap', 'winWidth', 'winHeight'):
        if not p[key] > 0:
            raise FrameGenError('%s has to be more than zero.' % key)
    p['bay'] = max(float(p['bay']), 50.0)
    for key in ('purlinGap', 'girtGap', 'postGap'):
        p[key] = max(float(p[key]), 15.0)
    for key in ('clear', 'winSill'):
        p[key] = max(float(p[key]), 0.0)
    for key in ('wear', 'messy'):
        p[key] = min(max(float(p[key]), 0.0), 1.0)
    p['missing'] = min(max(float(p['missing']), 0.0), 100.0)
    p['middle'] = min(max(int(p['middle']), 0), 20)
    p['winPer'] = min(max(int(p['winPer']), 1), 10)
    p['detail'] = min(max(int(p['detail']), 0), 2)
    p['seed'] = max(int(p['seed']), 0)
    return p


tool = SceneTool('frameGen', clean, MATERIALS, _look, lambda p: p['style'] + 'Frame_GRP')
find_group, selected_groups, all_groups = tool.find_group, tool.selected_groups, tool.all_groups
settings, source, children = tool.settings, tool.source, tool.children


# ── what's the building, and what's a door ───────────────────────────────────

def _points(node):
    """World-space points of everything under a transform, Y up, one array per loose piece."""
    out = []
    for shape in panels._shapes(node):
        if cmds.nodeType(shape) != 'mesh':
            continue
        fn = om2.MFnMesh(om2.MSelectionList().add(shape).getDagPath(0))
        pts = panels._from_scene(np.array(fn.getPoints(om2.MSpace.kWorld), float).reshape(-1, 4)[:, :3])
        counts, conn = (np.array(x) for x in fn.getVertices())
        first = np.repeat(conn[np.cumsum(counts) - counts], counts)
        lab = components(len(pts), conn, first)
        out += [pts[lab == k] for k in range(lab.max() + 1) if (lab == k).sum() > 2]
    return out


def _clumps(clouds, pad):
    """Join pieces that touch, so a door and its handle count as one."""
    boxes = [[c.min(0) - pad, c.max(0) + pad, [c]] for c in clouds]
    k = 0
    while k < len(boxes):
        for j in range(k + 1, len(boxes)):
            a, b = boxes[k], boxes[j]
            if (a[0] <= b[1]).all() and (b[0] <= a[1]).all():
                boxes[k] = [np.minimum(a[0], b[0]), np.maximum(a[1], b[1]), a[2] + b[2]]
                del boxes[j]
                k = -1
                break
        k += 1
    return [np.concatenate(b[2]) for b in boxes]


def _extent(cloud):
    """Sizes of a cloud along its own axes, biggest first."""
    c = cloud - cloud.mean(0)
    _, vec = np.linalg.eigh(c.T @ c)
    return np.sort(np.ptp(c @ vec, axis=0))[::-1]


def pick(items=None):
    """Turn a selection into a source: the building, its doors and windows, and what faces are."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    nodes = []
    for item in items or []:
        node = item.partition('.')[0]
        if find_group(node):
            raise FrameGenError('That is already a frame. Move a slider to change it, or select the building instead.')
        grp = panels.find_group(node)
        if grp:                                            # panelling: frame the building under it
            found = [panels._node(e) for e in panels.source(grp)]
        else:
            found = [cmds.listRelatives(s, parent=True, fullPath=True)[0] for s in panels._shapes(node)]
        nodes += [n for n in found if n and n not in nodes]
    if not nodes:
        return None
    clouds = {n: np.concatenate(_points(n) or [np.zeros((0, 3))]) for n in nodes}
    for n in nodes:                                        # NURBS count as building
        if not len(clouds[n]):
            box = cmds.exactWorldBoundingBox(n)
            clouds[n] = panels._from_scene(np.array([box[:3], box[3:]]))
    biggest = max(nodes, key=lambda n: np.prod(np.ptp(clouds[n], axis=0) + 1e-6))
    total = np.sort(np.ptp(np.concatenate(list(clouds.values())), axis=0))[::-1]
    shell, openings = [], []
    for n in nodes:
        e = _extent(clouds[n])
        small = e[0] < 0.6 * total[0] and e[0] * e[1] < 0.3 * total[0] * total[1]
        entry = [cmds.ls(n, uuid=True)[0], n.rpartition('|')[2]]
        if n != biggest and (OPENING.search(entry[1]) or small and e[2] < 0.35 * e[1]):
            openings.append(entry)
        elif n == biggest or not small:
            shell.append(entry)
    return dict(shell=shell, openings=openings, roles={})


def framed(src):
    """The frame already built on this building, or None."""
    ids = sorted(e[0] for e in src['shell'])
    for grp in all_groups():
        if sorted(e[0] for e in source(grp)['shell']) == ids:
            return grp
    return None


def belongs(src, nodes):
    """Are these nodes all part of a source?"""
    ids = {e[0] for e in src['shell'] + src['openings']}
    return all(cmds.ls(n.partition('.')[0], uuid=True)[0] in ids or
               any(cmds.ls(p, uuid=True)[0] in ids for p in cmds.listRelatives(n.partition('.')[0], parent=True, fullPath=True) or [])
               for n in nodes)


def describe_source(src):
    if not src or not src['shell']:
        return ''
    line = src['shell'][0][1] + (' and %d more' % (len(src['shell']) - 1) if len(src['shell']) > 1 else '')
    n = len(src['openings'])
    return line + (',  with %d door or window object%s' % (n, '' if n == 1 else 's') if n else '')


def with_openings(src, items=None):
    """The same source with these objects as doors and windows too."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    have = {e[0] for e in src['shell'] + src['openings']}
    new = []
    for item in items or []:
        for shape in panels._shapes(item.partition('.')[0]):
            node = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
            entry = [cmds.ls(node, uuid=True)[0], node.rpartition('|')[2]]
            if entry[0] not in have and not find_group(node):
                have.add(entry[0])
                new.append(entry)
    if not new:
        raise FrameGenError('Select the door or window objects first.')
    return dict(src, openings=src['openings'] + new)


def with_role(src, role, items=None):
    """The same source with the selected faces taken as roof, wall, floor, or left out."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    ids = {e[0] for e in src['shell']}
    roles = {k: dict(v) for k, v in src['roles'].items()}
    done = 0
    for item in cmds.ls(items or [], flatten=True, long=True):
        node, _, part = item.partition('.')
        m = re.match(r'f\[(\d+)\]$', part)
        if not m:
            continue
        if cmds.nodeType(node) == 'mesh':
            node = cmds.listRelatives(node, parent=True, fullPath=True)[0]
        uid = cmds.ls(node, uuid=True)[0]
        if uid in ids:
            roles.setdefault(uid, {})[m.group(1)] = role
            done += 1
    if not done:
        raise FrameGenError('Select some faces of the building first. If it\'s hidden, set The building to Show it.')
    return dict(src, roles=roles)


def read(src):
    """(surface, roles by face, door and window clouds)."""
    if not src or not src['shell']:
        raise FrameGenError('Select the building first, with any doors and windows.')
    for uid, name in src['shell']:
        if not cmds.ls(uid):
            raise FrameGenError('%s has been deleted, so the frame has nothing to follow.' % name)
    surface = panels.read([[uid, name, []] for uid, name in src['shell']])
    roles, at = {}, 0
    for uid, _ in src['shell']:
        node = cmds.ls(uid, long=True)[0]
        for f, role in src['roles'].get(uid, {}).items():
            roles[at + int(f)] = role
        for shape in cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True) or []:
            if cmds.nodeType(shape) == 'mesh':
                at += cmds.polyEvaluate(shape, face=True)
    size = float(np.ptp(surface.verts, axis=0).max())
    clouds = []
    for uid, _ in src['openings']:                         # deleted ones simply stop counting
        for node in cmds.ls(uid, long=True):
            clouds += _clumps(_points(node), 0.002 * size)
    return surface, roles, clouds


def suggest_scale(src):
    return core.suggested_scale(read(src)[0])


# ── building ─────────────────────────────────────────────────────────────────

def _hide(params, src):
    return [e[0] for e in src['shell']] if params['shell'] == 'hide' else []


def create(items=None, **kwargs):
    """Frame a building (the selection if none is given). Returns (group, info)."""
    params = clean(kwargs)
    src = items if isinstance(items, dict) else pick(items)
    parts, info = core.build(params, *read(src))           # fails before touching the scene
    return tool.create(params, src, parts, _hide(params, src)), info


def rebuild(grp, src=None, **kwargs):
    """Change settings (or the source) of an existing one, in place. Returns (group, info)."""
    found = find_group(grp)
    if not found:
        raise FrameGenError('%s was not made by this tool.' % grp)
    was = settings(found)
    start = dict(was)
    if kwargs.get('style', was['style']) != was['style']:
        start.update(core.style_settings(kwargs['style']))
    start.update(kwargs)
    params = clean(start)
    src = src or source(found)
    parts, info = core.build(params, *read(src))
    return tool.rebuild(found, params, src, parts, _hide(params, src)), info


def describe(params, info):
    """One plain line about what was built."""
    bits = []
    for key, name in (('frames', 'frame'), ('beams', 'beam'), ('fixings', 'rivet' if params['fixing'] == 'rivet' else 'bolt'),
                      ('doors', 'door'), ('windows', 'window')):
        if info[key]:
            bits.append('{:,} {}{}'.format(info[key], name, '' if info[key] == 1 else 's'))
    bits.append('{:,} faces'.format(info['faces']))
    line = ',  '.join(bits)
    if params['shell'] == 'hide':
        line += '.  Your building is hidden, not changed'
    if not info['roof']:
        line += '.  No roof found: select its faces and click Roof'
    return line
