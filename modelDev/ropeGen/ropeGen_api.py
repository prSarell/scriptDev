"""ropeGen_api -- builds ropes, cables and chains in the Maya scene.

    import ropeGen_api as api
    grp, info = api.create(type='chain_short', thickness=0.8, pattern='hook', messy=0.4)
    api.rebuild(grp, messy=0.9)

The settings live on the group as JSON, so anything built here can be picked
up and changed later, including in another session.
"""
import json
import re

import numpy as np
import maya.api.OpenMaya as om2
import maya.cmds as cmds

import ropeGen_core as core

ATTR = 'ropeGenSettings'
RopeGenError = core.RopeGenError

MATERIALS = {
    'rope':  ('ropeGen_rope_MAT', (0.50, 0.36, 0.20), 0.0, 0.80),
    'cable': ('ropeGen_cable_MAT', (0.03, 0.03, 0.035), 0.0, 0.40),
    'steel': ('ropeGen_steel_MAT', (0.45, 0.46, 0.48), 1.0, 0.35),
    'plastic': ('ropeGen_plastic_MAT', (0.80, 0.30, 0.03), 0.0, 0.45),
    'twine': ('ropeGen_twine_MAT', (0.70, 0.64, 0.52), 0.0, 0.85),
}


# ── settings ─────────────────────────────────────────────────────────────────

def clean(params):
    """Defaults filled in, unknown keys dropped, values made safe."""
    p = dict(core.DEFAULTS)
    p.update({k: v for k, v in params.items() if k in core.DEFAULTS})
    for key, allowed in (('type', core.TYPES), ('pattern', core.PATTERNS),
                         ('weave', core.WEAVES), ('uvMode', core.UV_MODES)):
        if p[key] not in allowed:
            raise RopeGenError('Unknown %s: %s' % (key, p[key]))
    for key in ('length', 'thickness', 'coilDiameter', 'hookDiameter', 'hookWidth', 'hangDrop', 'twist'):
        if not p[key] > 0:
            raise RopeGenError('%s has to be more than zero.' % key)
    p['messy'] = min(max(float(p['messy']), 0.0), 1.0)
    p['detail'] = min(max(int(p['detail']), 0), 2)
    p['strands'] = min(max(int(p['strands']), 2), 8)
    p['carriers'] = min(max(int(p['carriers']), 4), 32)
    p['looseEnd'] = max(float(p['looseEnd']), 0.0)
    p['fitCount'] = min(max(int(p['fitCount']), 0), core.MAX_FITTINGS)
    p['fitSize'] = min(max(float(p['fitSize']), 1.0), 3.0)
    percent = lambda x: min(max(float(x), 0.0), 100.0)
    p['fitStart'], p['fitEnd'] = percent(p['fitStart']), percent(p['fitEnd'])
    if p['fitKind'] != 'none' and p['fitKind'] not in core.FITTINGS:
        raise RopeGenError('Unknown knot or joiner: %s' % p['fitKind'])
    p['fitList'] = [[k, percent(x)] for k, x in p['fitList'] if k in core.FITTINGS][:core.MAX_FITTINGS]
    return p


def find_group(node):
    """The ropeGen group that this node is, or sits inside. None if neither."""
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


def selected_curve():
    """Transform of the first selected NURBS curve, or ''."""
    for node in cmds.ls(selection=True, long=True, objectsOnly=True) or []:
        shapes = [node] if cmds.nodeType(node) == 'nurbsCurve' else \
            cmds.listRelatives(node, shapes=True, fullPath=True, type='nurbsCurve') or []
        if shapes:
            return cmds.listRelatives(shapes[0], parent=True, fullPath=True)[0]
    return ''


# ── Maya <-> core ────────────────────────────────────────────────────────────

def _z_up():
    return cmds.upAxis(query=True, axis=True) == 'z'


def _to_scene(pts):
    """Core works Y-up; rotate for a Z-up scene."""
    return np.stack([pts[:, 0], -pts[:, 2], pts[:, 1]], -1) if _z_up() else pts


def _from_scene(pts):
    return np.stack([pts[:, 0], pts[:, 2], -pts[:, 1]], -1) if _z_up() else pts


def _curve_points(curve):
    if not curve or not cmds.objExists(curve):
        raise RopeGenError('Pick a NURBS curve to follow first.')
    sel = om2.MSelectionList().add(curve)
    fn = om2.MFnNurbsCurve(sel.getDagPath(0))
    n = max(200, fn.numSpans * 24)
    lengths = np.linspace(0.0, fn.length(), n)
    pts = [fn.getPointAtParam(fn.findParamFromLength(x), om2.MSpace.kWorld) for x in lengths]
    return _from_scene(np.array([(q.x, q.y, q.z) for q in pts]))


def _make_mesh(mesh, name, parent, crease=None):
    """Create a mesh transform under parent, in a way Maya can undo and redo."""
    pts = om2.MPointArray(_to_scene(mesh.verts).tolist())
    modifier = om2.MDagModifier()
    temp = modifier.createNode('transform')
    modifier.doIt()
    fn = om2.MFnMesh()
    fn.create(pts, mesh.counts.tolist(), mesh.conn.tolist(), parent=temp)
    fn.setUVs(mesh.uvs[:, 0].tolist(), mesh.uvs[:, 1].tolist())
    fn.assignUVs(mesh.counts.tolist(), mesh.uv_conn.tolist())
    # smooth all over, except round the end caps. Caps are the only n-gons
    caps = np.flatnonzero(mesh.counts != 4)
    if len(caps):
        edges = om2.MItMeshPolygon(fn.object())
        hard = set()
        for f in caps.tolist():
            edges.setIndex(f)
            hard.update(edges.getEdges())
        for e in hard:
            fn.setEdgeSmoothing(e, False)
        fn.cleanupEdgeSmoothing()
    if crease:                               # sharp corners on hardware
        owner = np.repeat(np.arange(mesh.faces), mesh.counts)
        start = np.cumsum(mesh.counts) - mesh.counts
        v = mesh.verts[mesh.conn]
        after = np.arange(len(mesh.conn)) + 1
        after[start + mesh.counts - 1] = start
        normal = np.add.reduceat(np.cross(v, v[after]), start)
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        a, b = mesh.conn, mesh.conn[after]
        key = np.minimum(a, b).astype(np.int64) * len(mesh.verts) + np.maximum(a, b)
        order = np.argsort(key, kind='stable')
        pair = np.flatnonzero(key[order][1:] == key[order][:-1])
        f1, f2 = owner[order[pair]], owner[order[pair + 1]]
        sharp = (normal[f1] * normal[f2]).sum(axis=1) < np.cos(np.radians(crease))
        wanted = set(key[order[pair[sharp]]].tolist())
        for e in range(fn.numEdges):
            x, y = fn.getEdgeVertices(e)
            if min(x, y) * len(mesh.verts) + max(x, y) in wanted:
                fn.setEdgeSmoothing(e, False)
        fn.cleanupEdgeSmoothing()
    source = om2.MFnDagNode(temp).fullPathName()
    # API-made nodes are invisible to undo; a duplicate made by cmds is not
    node = cmds.duplicate(source, name=name)[0]
    node = cmds.parent(node, parent, relative=True)[0]
    recording = cmds.undoInfo(query=True, stateWithoutFlush=True)
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        cmds.delete(source)
    finally:
        cmds.undoInfo(stateWithoutFlush=recording)
    return cmds.ls(node, long=True)[0]


def _material(family):
    name, colour, metal, rough = MATERIALS[family]
    sg = name.replace('_MAT', '_SG')
    if not cmds.objExists(name):
        cmds.shadingNode('standardSurface', asShader=True, name=name)
        cmds.setAttr(name + '.baseColor', *colour, type='double3')
        cmds.setAttr(name + '.base', 1.0)
        cmds.setAttr(name + '.metalness', metal)
        cmds.setAttr(name + '.specularRoughness', rough)
    if not cmds.objExists(sg):
        cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=sg)
        cmds.connectAttr(name + '.outColor', sg + '.surfaceShader', force=True)
    return sg


def _shading_group(node):
    shapes = cmds.listRelatives(node, allDescendents=True, type='mesh', fullPath=True) or []
    for shape in shapes:
        sgs = cmds.listConnections(shape, type='shadingEngine') or []
        if sgs and sgs[0] != 'initialShadingGroup':
            return sgs[0]
    return None


def _child(grp, part):
    """Our own child of this kind (geo, hook, curve), tagged so renaming is safe."""
    for node in cmds.listRelatives(grp, children=True, fullPath=True, type='transform') or []:
        if cmds.objExists(node + '.ropeGenPart') and cmds.getAttr(node + '.ropeGenPart') == part:
            return node
    return None


def _tag(node, part):
    if not cmds.objExists(node + '.ropeGenPart'):      # duplicates carry it over
        cmds.addAttr(node, longName='ropeGenPart', dataType='string')
    cmds.setAttr(node + '.ropeGenPart', part, type='string')


# ── build ────────────────────────────────────────────────────────────────────

def _solve(params):
    pts = _curve_points(params['curve']) if params['pattern'] == 'curve' else None
    path, info = core.centreline(params, pts)
    return path, info


def _links(params, path, parent, fits):
    """Every link as its own object, pivot at its centre, for rigging or sims."""
    link, centres, axes = core.place_links(params, path)
    if params['uvMode'] == 'unique':
        link = core.pack_uvs(link)
    top = cmds.createNode('transform', name='links_GRP', parent=parent)
    top = cmds.ls(top, long=True)[0]
    first = None
    swapped = core.link_fittings(params, fits, len(centres))
    for k in range(len(centres)):
        if k in swapped:
            continue                         # a quick link or shackle goes here
        if first is None:
            # vertices go through _to_scene, so match it in the matrices below
            first = node = _make_mesh(link, 'link_%03d_GEO' % (k + 1), top)
        else:
            node = cmds.ls(cmds.duplicate(first, name='link_%03d_GEO' % (k + 1))[0], long=True)[0]
        rows = np.eye(4)
        # row-vector convention: local axes are the rows
        rows[:3, :3] = _to_scene(_to_scene(axes[k].T).T) if _z_up() else axes[k]
        rows[3, :3] = _to_scene(centres[k][None])[0]
        cmds.xform(node, matrix=rows.reshape(-1).tolist())
    return top


def _fill(grp, params, path, info):
    """Put freshly built geometry in the group, replacing what was there."""
    old = _child(grp, 'geo')
    old_fits = _child(grp, 'fittings')
    ours = [m[0].replace('_MAT', '_SG') for m in MATERIALS.values()]
    # materials put on knots and joiners by hand, kept if it's still that kind
    by_hand = {}
    for node in cmds.listRelatives(old_fits, children=True, fullPath=True) or [] if old_fits else []:
        sg = _shading_group(node)
        if sg and sg not in ours and sg != _shading_group(old):
            by_hand[cmds.getAttr(node + '.ropeGenPart')] = sg
    shade = _shading_group(old) if old else None
    if shade in ours:
        shade = None                         # ours: follow the type instead
    shade = shade or _material(core.TYPES[params['type']]['family'])

    mesh, extras, info['links'] = core.build_mesh(params, path, info['fittings'])
    info['faces'] = mesh.faces + sum(m.faces for _, m in extras)
    for part in ('geo', 'hook', 'curve', 'fittings'):      # gone first, so the new ones get their names
        node = _child(grp, part)
        if node:
            cmds.delete(node)
    if core.is_chain(params) and params['separateLinks']:
        geo = _links(params, path, grp, info['fittings'])
    else:
        geo = _make_mesh(mesh, 'geo_GEO', grp)
    _tag(geo, 'geo')
    cmds.sets(geo, edit=True, forceElement=shade)

    if extras:
        top = cmds.ls(cmds.createNode('transform', name='fittings_GRP', parent=grp), long=True)[0]
        _tag(top, 'fittings')
        for k, (fit, mesh) in enumerate(extras):
            kind = fit['kind']
            look = core.FITTINGS[kind].get('look')
            node = _make_mesh(mesh, '%s_%02d_GEO' % (kind, k + 1), top, crease=40 if look in ('steel', 'plastic') else None)
            _tag(node, kind)
            cmds.xform(node, pivots=cmds.objectCenter(node, gl=True), worldSpace=True)
            # a knot is tied in the rope, so it looks like the rope
            cmds.sets(node, edit=True, forceElement=by_hand.get(kind) or (_material(look) if look else shade))

    if params['pattern'] == 'hook' and params['buildHook']:
        hook = _make_mesh(core.hook_mesh(params), 'hook_GEO', grp)
        _tag(hook, 'hook')
        cmds.sets(hook, edit=True, forceElement=_material('steel'))
    if params['keepCurve']:
        d = core.body_diameter(params)
        pts = _to_scene(core.resample(path, d * 2)).tolist()
        crv = cmds.curve(degree=3 if len(pts) > 3 else 1, editPoint=pts) if len(pts) > 1 else None
        crv = cmds.rename(cmds.parent(crv, grp, relative=True)[0], 'centreline_CRV')
        _tag(cmds.ls(crv, long=True)[0] if cmds.ls(crv) else crv, 'curve')


def _rest_lift(params, info):
    """How far up a hook has to go for its coil to hang clear of the ground."""
    if params['pattern'] != 'hook':
        return 0.0
    return round(info['drop'] * 1.15 + core.body_diameter(params), 1)


def _up_attr(grp):
    return grp + ('.translateZ' if _z_up() else '.translateY')


class _undo(object):
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        cmds.undoInfo(openChunk=True, chunkName=self.name)

    def __exit__(self, *_):
        cmds.undoInfo(closeChunk=True)


def _store(grp, params, lift):
    if not cmds.objExists('%s.%s' % (grp, ATTR)):
        cmds.addAttr(grp, longName=ATTR, dataType='string')
        cmds.addAttr(grp, longName='ropeGenLift', attributeType='double', hidden=True)
    cmds.setAttr('%s.%s' % (grp, ATTR), json.dumps(params, sort_keys=True), type='string')
    cmds.setAttr(grp + '.ropeGenLift', lift)


def create(**kwargs):
    """Build a new one. Returns (group, info)."""
    params = clean(kwargs)
    path, info = _solve(params)              # fails before touching the scene
    with _undo('ropeGen create'):
        grp = cmds.createNode('transform', name='%s_GRP' % params['type'])
        grp = cmds.ls(grp, long=True)[0]
        lift = _rest_lift(params, info)
        _store(grp, params, lift)
        try:
            _fill(grp, params, path, info)
        except Exception:
            cmds.delete(grp)
            raise
        if lift:
            cmds.setAttr(_up_attr(grp), lift)
        cmds.select(grp)
    return grp, info


def rebuild(grp, **kwargs):
    """Change settings on an existing one, in place. Returns (group, info).

    Keeps its position, name and any material you have given it.
    """
    found = find_group(grp)
    if not found:
        raise RopeGenError('%s was not made by this tool.' % grp)
    params = settings(found)
    old_type = params['type']
    params.update(kwargs)
    params = clean(params)
    path, info = _solve(params)
    picked, start_path = cmds.ls(selection=True, long=True) or [], found
    with _undo('ropeGen rebuild'):
        _fill(found, params, path, info)
        was, lift = cmds.getAttr(found + '.ropeGenLift'), _rest_lift(params, info)
        attr = _up_attr(found)
        # re-hang it only if nobody has moved it since we placed it
        if abs(cmds.getAttr(attr) - was) < 1e-3 and cmds.getAttr(attr, settable=True):
            cmds.setAttr(attr, lift)
        else:
            lift = was
        _store(found, params, lift)
        # follow the type in the name, unless it has been renamed by hand
        if params['type'] != old_type and re.match(old_type + r'_GRP\d*$', found.rpartition('|')[2]):
            uid = cmds.ls(found, uuid=True)[0]
            cmds.rename(found, params['type'] + '_GRP')
            found = cmds.ls(uid, long=True)[0]
        _reselect(picked, start_path, found)
    return found, info


def describe(params, info):
    """One plain line about what was built."""
    bits = ['%.2f m' % (info['length'] / 100.0)]
    if info.get('links'):
        bits.append('%d links' % info['links'])
    if info['fittings']:
        kinds = [f['kind'] for f in info['fittings']]
        for kind in sorted(set(kinds), key=kinds.index):
            bits.append('%d x %s' % (kinds.count(kind), core.FITTINGS[kind]['label'].split(' - ')[-1]))
    bits.append('{:,} faces'.format(info['faces']))
    if 'loops' in info:
        bits.append('%d loops, hangs %.0f cm' % (info['loops'], info['drop']))
    elif 'height' in info:
        bits.append('%.1f cm high' % info['height'])
    line = ',  '.join(bits)
    if info['overlap'] > 0.01:
        line += '.  Intersects itself slightly: ' + (
            'the curve passes too close to itself' if params['pattern'] == 'curve'
            else 'try a wider coil or another variation')
    elif 'curveLength' in info and info['length'] < params['length'] - 0.5:
        line += '.  Stopped at the end of the curve'
    elif info.get('height', 0) > params['coilDiameter'] * 0.6 and params['pattern'] == 'coil':
        line += '.  Tall stack: try a wider coil'
    return line
