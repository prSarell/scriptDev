"""panelGen_api -- builds panelling and windows on surfaces in the Maya scene.

    import panelGen_api as api
    grp, info = api.create(['pCube1'], style='iron', wear=0.4)
    api.rebuild(grp, window='factory')

The settings and the surface it was built on are kept on the group, so it can
be changed later, and picks up any changes made to the surface since.
"""
import json
import re

import numpy as np
import maya.api.OpenMaya as om2
import maya.cmds as cmds

import panelGen_core as core
from panelGen_surface import PanelGenError, Surface

ATTR = 'panelGenSettings'
SOURCE = 'panelGenSource'
HIDDEN = 'panelGenHidden'
PART = 'panelGenPart'
MAX_SEPARATE = 1500

MATERIALS = {            # colour, metal, roughness
    'paint': ((0.45, 0.47, 0.50), 0.0, 0.45),
    'accent': ((0.60, 0.20, 0.03), 0.0, 0.45),
    'steel': ((0.16, 0.15, 0.145), 0.7, 0.50),
    'container': ((0.04, 0.12, 0.26), 0.0, 0.50),
    'iron': ((0.50, 0.51, 0.52), 0.9, 0.40),
    'dark': ((0.09, 0.095, 0.105), 0.6, 0.45),
    'trim': ((0.13, 0.13, 0.14), 0.6, 0.50),
    'fixings': ((0.28, 0.27, 0.26), 0.9, 0.40),
    'backing': ((0.035, 0.033, 0.03), 0.0, 0.90),
    'frame': ((0.07, 0.08, 0.08), 0.3, 0.50),
    'glass': ((0.75, 0.88, 0.90), 0.0, 0.03),
}
LOOKS = {'accents': 'accent', 'details': 'dark', 'fixings': 'fixings', 'backing': 'backing', 'frames': 'frame',
         'glass': 'glass'}


# ── settings ─────────────────────────────────────────────────────────────────

def clean(params):
    """Defaults filled in, unknown keys dropped, values made safe."""
    p = dict(core.DEFAULTS)
    if params.get('style') in core.STYLES:
        p.update(core.style_settings(params['style']))
    if params.get('window') in core.WINDOWS:
        p.update(core.window_settings(params['window']))
    p.update({k: v for k, v in params.items() if k in core.DEFAULTS})
    for key, allowed in (('style', core.STYLES), ('window', core.WINDOWS), ('fixing', core.FIXINGS),
                         ('uvMode', core.UV_MODES), ('original', ('auto', 'keep', 'hide'))):
        if p[key] not in allowed:
            raise PanelGenError('Unknown %s: %s' % (key, p[key]))
    for key in ('width', 'height', 'thickness', 'scale', 'fixSize', 'fixSpacing', 'trimWidth', 'waveWidth',
                'ribSpacing', 'ribSize', 'winWidth', 'winHeight', 'winFrame', 'winBar'):
        if not p[key] > 0:
            raise PanelGenError('%s has to be more than zero.' % key)
    for key in ('stagger', 'vary', 'extras', 'messy', 'wear', 'dents', 'bends', 'lifted', 'winOpen', 'winBroken'):
        p[key] = min(max(float(p[key]), 0.0), 1.0)
    for key in ('gap', 'bevel', 'overlap', 'endLap', 'waveDepth', 'winGap'):
        p[key] = max(float(p[key]), 0.0)
    p['original'] = 'auto' if p['original'] == 'hide' else p['original']
    p['missing'] = min(max(float(p['missing']), 0.0), 100.0)
    p['winLevel'] = min(max(float(p['winLevel']), 0.0), 100.0)
    p['cornerAngle'] = min(max(float(p['cornerAngle']), 5.0), 90.0)
    p['gap'] = min(p['gap'], 0.4 * min(p['width'], p['height']))
    p['overlap'] = min(p['overlap'], 0.5 * min(p['width'], p['height']))
    p['endLap'] = min(p['endLap'], 0.5 * p['height'])
    p['detail'] = min(max(int(p['detail']), 0), 2)
    for key, top in (('winCount', 200), ('winRows', 50), ('panesX', 30), ('panesY', 30)):
        p[key] = min(max(int(p[key]), 1), top)
    p['bevelSteps'] = min(max(int(p['bevelSteps']), 1), 12)
    p['vents'] = min(max(int(p['vents']), 0), core.MAX_PANELS)
    p['seed'] = max(int(p['seed']), 0)
    return p


def find_group(node):
    """The panelGen group that this node is, or sits inside. None if neither."""
    path = (cmds.ls(node, long=True) or [None])[0]
    while path:
        if cmds.objExists('%s.%s' % (path, ATTR)):
            return path
        path = path.rpartition('|')[0]
    return None


def selected_groups():
    out = []
    for node in cmds.ls(selection=True, long=True, objectsOnly=True) or []:
        grp = find_group(node)
        if grp and grp not in out:
            out.append(grp)
    return out


def all_groups():
    """Everything in the scene made by this tool, by name."""
    return sorted(cmds.ls('*.' + ATTR, recursive=True, objectsOnly=True, long=True) or [],
                  key=lambda g: g.rpartition('|')[2].lower())


def _reselect(picked, was, now):
    """Put the selection back after a rebuild. Parts of the old one become the new one."""
    inside = any((n.partition('.')[0] + '|').startswith(was + '|') for n in picked)
    keep = [now] if inside else [n for n in picked if cmds.objExists(n)]
    cmds.select(keep) if keep else cmds.select(clear=True)


def settings(grp):
    return clean(json.loads(cmds.getAttr('%s.%s' % (grp, ATTR))))


def source(grp):
    """The surfaces a group was built on: [object UUID, object name, [faces]]."""
    return json.loads(cmds.getAttr('%s.%s' % (grp, SOURCE)))


# ── reading the surface ──────────────────────────────────────────────────────

def _shapes(node):
    if cmds.nodeType(node) in ('mesh', 'nurbsSurface'):
        return [node]
    return cmds.listRelatives(node, allDescendents=True, fullPath=True, noIntermediate=True,
                              type=('mesh', 'nurbsSurface')) or []


def pick(items=None):
    """Turn a selection (objects, groups, faces, NURBS) into a list of surfaces."""
    items = cmds.ls(selection=True, long=True) if items is None else cmds.ls(items, long=True)
    whole, some = [], {}
    for item in items or []:
        node, dot, part = item.partition('.')
        if dot and part.startswith('f['):
            for shape in _shapes(node)[:1]:
                some.setdefault(cmds.listRelatives(shape, parent=True, fullPath=True)[0], []).append(part)
        elif dot and re.match(r'(e|vtx|map|vtxFace)\[', part):
            raise PanelGenError('Select faces or whole objects, not edges or points.')
        else:
            for shape in _shapes(node):
                top = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
                if top not in whole:
                    whole.append(top)
    out = []
    for node in whole + [n for n in some if n not in whole]:
        if find_group(node):
            raise PanelGenError('That is already panelling. Click Edit selected to change it, '
                                'or select the surface you want to panel.')
        out.append([cmds.ls(node, uuid=True)[0], node.rpartition('|')[2], some.get(node, []) if node not in whole else []])
    return out


def panelled(src):
    """The group already built on exactly these whole objects, or None."""
    if not src or any(e[2] for e in src):
        return None
    for grp in all_groups():
        if sorted(e[0] for e in source(grp) if not e[2]) == sorted(e[0] for e in src):
            return grp
    return None


def describe_source(src):
    if not src:
        return ''
    name = src[0][1] + ('  (selected faces)' if src[0][2] else '')
    return name if len(src) == 1 else '%s and %d more' % (name, len(src) - 1)


def _node(entry):
    found = cmds.ls(entry[0], long=True) or []
    return found[0] if found else None


def _z_up():
    return cmds.upAxis(query=True, axis=True) == 'z'


def _to_scene(pts):
    """Core works Y-up; rotate for a Z-up scene."""
    return np.stack([pts[:, 0], -pts[:, 2], pts[:, 1]], -1) if _z_up() else pts


def _from_scene(pts):
    return np.stack([pts[:, 0], pts[:, 2], -pts[:, 1]], -1) if _z_up() else pts


class _quiet(object):
    """Work that undo should know nothing about."""

    def __enter__(self):
        self.was = cmds.undoInfo(query=True, stateWithoutFlush=True)
        self.sel = cmds.ls(selection=True, long=True)
        cmds.undoInfo(stateWithoutFlush=False)

    def __exit__(self, *_):
        cmds.select(self.sel) if self.sel else cmds.select(clear=True)
        cmds.undoInfo(stateWithoutFlush=self.was)


def _read_mesh(shape, parts):
    """World-space points and faces of a mesh, or of some of its faces."""
    path = om2.MSelectionList().add(shape).getDagPath(0)
    fn = om2.MFnMesh(path)
    pts = np.array(fn.getPoints(om2.MSpace.kWorld), float).reshape(-1, 4)[:, :3]
    tri_n, tri_v = fn.getTriangles()
    counts, conn = fn.getVertices()
    tri_n, tris = np.array(tri_n), np.array(tri_v).reshape(-1, 3)
    counts, conn = np.array(counts), np.array(conn)
    face = np.repeat(np.arange(len(tri_n)), tri_n)
    if path.inclusiveMatrix().det4x4() < 0:              # mirrored: turn it the right way out
        tris = tris[:, ::-1]
        start = np.cumsum(counts) - counts
        conn = np.concatenate([conn[s:s + c][::-1] for s, c in zip(start, counts)])
    if parts:
        keep = np.zeros(len(counts), bool)
        for part in parts:
            a, _, b = part[2:-1].partition(':')
            a, b = (0, len(counts) - 1) if a == '*' else (int(a), int(b or a))
            keep[a:b + 1] = True
        on = keep[face]
        tris, face = tris[on], (np.cumsum(keep) - 1)[face[on]]
        conn = conn[np.repeat(keep, counts)]
        counts = counts[keep]
    return pts, tris, face, counts, conn


def read(src):
    """Every picked face in the scene, as one Surface."""
    if not src:
        raise PanelGenError('Select an object, a NURBS surface or some faces first.')
    bits = []
    for entry in src:
        node = _node(entry)
        if not node:
            raise PanelGenError('%s has been deleted, so the panels have nothing to follow. Select another '
                                'surface and click Move to selection.' % entry[1])
        for shape in cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True) or []:
            kind = cmds.nodeType(shape)
            if kind == 'mesh':
                bits.append(_read_mesh(shape, entry[2]))
            elif kind == 'nurbsSurface':
                with _quiet():
                    temp = cmds.nurbsToPoly(shape, constructionHistory=False, format=2, polygonType=1,
                                            uType=3, uNumber=4, vType=3, vNumber=4)[0]
                    try:
                        bits.append(_read_mesh(temp, []))
                    finally:
                        cmds.delete(temp)
    if not bits or not sum(len(b[1]) for b in bits):
        raise PanelGenError('There are no faces there to panel.')
    vo = np.cumsum([0] + [len(b[0]) for b in bits])
    fo = np.cumsum([0] + [len(b[3]) for b in bits])
    pts = np.concatenate([b[0] for b in bits])
    tris = np.concatenate([b[1] + o for b, o in zip(bits, vo)])
    conn = np.concatenate([b[4] + o for b, o in zip(bits, vo)])
    # points in the same place count as one, so split edges don't become gaps
    owner = np.concatenate([np.full(len(b[0]), k) for k, b in enumerate(bits)])
    size = max(float(np.ptp(pts[np.unique(tris)], axis=0).max()), 1e-6)
    key = np.column_stack([np.round(pts / (size * 1e-6)), owner]).astype(np.int64)
    _, first, same = np.unique(key, axis=0, return_index=True, return_inverse=True)
    same = same.reshape(-1)
    tris = same[tris]
    good = (tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2]) & (tris[:, 0] != tris[:, 2])
    face = np.concatenate([b[2] + o for b, o in zip(bits, fo)])
    return Surface(_from_scene(pts[first]), tris[good], face[good],
                   np.concatenate([b[3] for b in bits]), same[conn])


def suggest_scale(src, **params):
    return core.suggested_scale(read(src), clean(params))


# ── building in the scene ────────────────────────────────────────────────────

def _make_mesh(mesh, name, parent):
    """Create a mesh transform under parent, in a way Maya can undo and redo."""
    pts = om2.MPointArray(_to_scene(mesh.verts).tolist())
    modifier = om2.MDagModifier()
    temp = modifier.createNode('transform')
    modifier.doIt()
    fn = om2.MFnMesh()
    fn.create(pts, mesh.counts.tolist(), mesh.conn.tolist(), parent=temp)
    fn.setUVs(mesh.uvs[:, 0].tolist(), mesh.uvs[:, 1].tolist())
    fn.assignUVs(mesh.counts.tolist(), mesh.uv_conn.tolist())
    src = om2.MFnDagNode(temp).fullPathName()
    was = cmds.undoInfo(query=True, stateWithoutFlush=True)
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        cmds.polySoftEdge(src, angle=35, constructionHistory=False)
    finally:
        cmds.undoInfo(stateWithoutFlush=was)
    # API-made nodes are invisible to undo; a duplicate made by cmds is not
    node = cmds.duplicate(src, name=name)[0]
    node = cmds.parent(node, parent, relative=True)[0]
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        cmds.delete(src)
    finally:
        cmds.undoInfo(stateWithoutFlush=was)
    return cmds.ls(node, long=True)[0]


def _material(look):
    name = 'panelGen_%s_MAT' % look
    sg = name.replace('_MAT', '_SG')
    colour, metal, rough = MATERIALS[look]
    if not cmds.objExists(name):
        cmds.shadingNode('standardSurface', asShader=True, name=name)
        cmds.setAttr(name + '.baseColor', *colour, type='double3')
        cmds.setAttr(name + '.base', 1.0)
        cmds.setAttr(name + '.metalness', metal)
        cmds.setAttr(name + '.specularRoughness', rough)
        if look == 'glass':
            cmds.setAttr(name + '.transmission', 0.85)
            cmds.setAttr(name + '.transmissionColor', *colour, type='double3')
            cmds.setAttr(name + '.thinWalled', True)
    if not cmds.objExists(sg):
        cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=sg)
        cmds.connectAttr(name + '.outColor', sg + '.surfaceShader', force=True)
    return sg


def _shading_group(node):
    for shape in cmds.listRelatives(node, allDescendents=True, type='mesh', fullPath=True) or []:
        sgs = cmds.listConnections(shape, type='shadingEngine') or []
        if sgs and sgs[0] != 'initialShadingGroup':
            return sgs[0]
    return None


def _children(grp):
    """Our own children by part, tagged so renaming them is safe."""
    out = {}
    for node in cmds.listRelatives(grp, children=True, fullPath=True, type='transform') or []:
        if cmds.objExists('%s.%s' % (node, PART)):
            out[cmds.getAttr('%s.%s' % (node, PART))] = node
    return out


def _tag(node, part):
    if not cmds.objExists('%s.%s' % (node, PART)):
        cmds.addAttr(node, longName=PART, dataType='string')
    cmds.setAttr('%s.%s' % (node, PART), part, type='string')


def _pieces(mesh):
    """Split into one mesh per panel."""
    owner = np.repeat(mesh.piece, mesh.counts)
    fo, co = np.argsort(mesh.piece, kind='stable'), np.argsort(owner, kind='stable')
    fs = np.cumsum(np.bincount(mesh.piece))[:-1]
    cs = np.cumsum(np.bincount(owner))[:-1]
    for f, c in zip(np.split(fo, fs), np.split(co, cs)):
        if not len(f):
            continue
        v, conn = np.unique(mesh.conn[c], return_inverse=True)
        t, tc = np.unique(mesh.uv_conn[c], return_inverse=True)
        yield core.Mesh(mesh.verts[v], mesh.counts[f], conn.reshape(-1), mesh.uvs[t], tc.reshape(-1),
                        np.zeros(len(f), int))


def _separate(mesh, part, grp):
    top = cmds.ls(cmds.createNode('transform', name=part + '_GRP', parent=grp), long=True)[0]
    for k, piece in enumerate(_pieces(mesh)):
        node = _make_mesh(piece, '%s_%04d_GEO' % (part, k + 1), top)
        cmds.xform(node, pivots=cmds.objectCenter(node, gl=True), worldSpace=True)
    return top


def _fill(grp, params, parts):
    """Put freshly built geometry in the group, replacing what was there."""
    old = _children(grp)
    ours = ['panelGen_%s_SG' % k for k in MATERIALS]
    by_hand = {}                             # materials put on by hand stay
    for part, node in old.items():
        sg = _shading_group(node)
        if sg and sg not in ours and part != 'rest':
            by_hand[part] = sg
    split = [k for k in ('panels', 'accents') if params['separate'] and k in parts]
    count = sum(int(parts[k].piece.max()) + 1 for k in split)
    if count > MAX_SEPARATE:
        raise PanelGenError('That would be %d separate objects. Make the panels bigger, or leave them as one object.' % count)
    for node in old.values():                # gone first, so the new ones get their names
        cmds.delete(node)
    made = {}
    for part in ('panels', 'accents', 'details', 'trim', 'fixings', 'frames', 'glass', 'backing'):
        if part in parts:
            made[part] = (_separate if part in split else lambda m, n, g: _make_mesh(m, n + '_GEO', g))(parts[part], part, grp)
    style = core.STYLES[params['style']]['material']
    for part, node in made.items():
        look = LOOKS.get(part) or (style if part == 'panels' or style in ('iron', 'container') else 'trim')
        _tag(node, part)
        cmds.sets(node, edit=True, forceElement=by_hand.get(part) or _material(look))


def _hide_original(grp, src, hide):
    """Hide the surface (leaving a copy of any faces that weren't picked), or show it again."""
    attr = '%s.%s' % (grp, HIDDEN)
    hidden = json.loads(cmds.getAttr(attr) or '[]') if cmds.objExists(attr) else []
    now = []
    for entry in src if hide else []:
        node = _node(entry)
        if entry[0] in hidden or cmds.getAttr(node + '.visibility'):
            now.append(entry[0])
        if entry[2]:
            copy = cmds.ls(cmds.duplicate(node, name='rest_GEO')[0], long=True)[0]
            inner = cmds.listRelatives(copy, children=True, fullPath=True, type='transform')
            if inner:
                cmds.delete(inner)
            total = cmds.polyEvaluate(copy, face=True)
            faces = ['%s.%s' % (copy, f) for f in entry[2]]
            if len(cmds.ls(faces, flatten=True)) < total:
                cmds.delete(faces)
                cmds.delete(copy, constructionHistory=True)
                copy = cmds.ls(cmds.parent(copy, grp)[0], long=True)[0]
                if not cmds.getAttr(copy + '.visibility'):
                    cmds.setAttr(copy + '.visibility', True)
                _tag(copy, 'rest')
            else:
                cmds.delete(copy)
    for uid in set(hidden) | set(now):
        for node in cmds.ls(uid, long=True) or []:
            if cmds.getAttr(node + '.visibility', settable=True):
                cmds.setAttr(node + '.visibility', uid not in now)
    if not cmds.objExists(attr):
        cmds.addAttr(grp, longName=HIDDEN, dataType='string')
    cmds.setAttr(attr, json.dumps(now), type='string')


class _undo(object):
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        cmds.undoInfo(openChunk=True, chunkName=self.name)

    def __exit__(self, *_):
        cmds.undoInfo(closeChunk=True)


def _store(grp, params, src):
    for attr, value in ((ATTR, params), (SOURCE, src)):
        if not cmds.objExists('%s.%s' % (grp, attr)):
            cmds.addAttr(grp, longName=attr, dataType='string')
        cmds.setAttr('%s.%s' % (grp, attr), json.dumps(value, sort_keys=True), type='string')


def _group_name(style):
    return 'windows_GRP' if style == 'none' else style + 'Panels_GRP'


def create(surfaces=None, **kwargs):
    """Panel some objects or faces (the selection if none are given). Returns (group, info)."""
    params = clean(kwargs)
    src = surfaces if surfaces and isinstance(surfaces[0], list) else pick(surfaces)
    parts, info = core.build(params, read(src))          # fails before touching the scene
    with _undo('panelGen create'):
        grp = cmds.ls(cmds.createNode('transform', name=_group_name(params['style'])), long=True)[0]
        try:
            _fill(grp, params, parts)
            _hide_original(grp, src, not info['keep'])
        except Exception:
            cmds.delete(grp)
            raise
        _store(grp, params, src)
        cmds.select(grp)
    return grp, info


def rebuild(grp, surfaces=None, **kwargs):
    """Change settings (or the surface) of an existing one, in place. Returns (group, info)."""
    found = find_group(grp)
    if not found:
        raise PanelGenError('%s was not made by this tool.' % grp)
    was = settings(found)
    start = dict(was)
    if kwargs.get('style', was['style']) != was['style']:
        start.update(core.style_settings(kwargs['style']))
    if kwargs.get('window', was['window']) != was['window']:
        start.update(core.window_settings(kwargs['window']))
    start.update(kwargs)
    params = clean(start)
    src = source(found)
    if surfaces:
        src = surfaces if isinstance(surfaces[0], list) else pick(surfaces)
    parts, info = core.build(params, read(src))
    picked, start_path = cmds.ls(selection=True, long=True) or [], found
    with _undo('panelGen rebuild'):
        _fill(found, params, parts)
        _hide_original(found, src, not info['keep'])
        _store(found, params, src)
        # follow the style in the name, unless it has been renamed by hand
        if params['style'] != was['style'] and re.match(_group_name(was['style']) + r'\d*$', found.rpartition('|')[2]):
            uid = cmds.ls(found, uuid=True)[0]
            cmds.rename(found, _group_name(params['style']))
            found = cmds.ls(uid, long=True)[0]
        _reselect(picked, start_path, found)
    return found, info


def describe(params, info):
    """One plain line about what was built."""
    bits = []
    for key, name in (('panels', 'panel'), ('windows', 'window'), ('fixings', 'bolt' if params['fixing'] == 'hex' else
                                                                  'screw' if params['fixing'] == 'screw' else 'rivet')):
        if info[key]:
            bits.append('{:,} {}{}'.format(info[key], name, '' if info[key] == 1 else 's'))
    bits.append('{:,} faces'.format(info['faces']))
    line = ',  '.join(bits)
    if not info['keep']:
        line += '.  Your original is hidden behind them'
    if params['style'] == 'scifi' and info['vents'] < params['vents']:
        line += '.  Only %d vent%s fitted' % (info['vents'], '' if info['vents'] == 1 else 's')
    if info['skipped']:
        line += '.  Left out %d narrow piece%s of the surface' % (info['skipped'], '' if info['skipped'] == 1 else 's')
    return line
