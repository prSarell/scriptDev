"""Headless checks for panelGen. Run with: mayapy test_panelGen_mayapy.py"""
import os
import sys
import time
import traceback

import maya.standalone
maya.standalone.initialize()
import maya.api.OpenMaya as om2
import maya.cmds as cmds
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panelGen_api as api
import panelGen_core as core
import panelGen_surface as surface

results = []


def check(name, ok, note=''):
    results.append(bool(ok))
    print('%s  %s  %s' % ('PASS' if ok else 'FAIL', name, note))


def section(fn):
    cmds.file(new=True, force=True)
    cmds.undoInfo(state=True, infinity=True)
    try:
        fn()
    except Exception:
        check(fn.__name__ + ' ran', False, traceback.format_exc())


def points(grp):
    return sum(cmds.polyEvaluate(s, vertex=True) for s in
               cmds.listRelatives(grp, allDescendents=True, type='mesh', fullPath=True) or [])


def bad_mesh(node):
    """Anything Maya would complain about: missing UVs, zero or repeated points, NaNs."""
    out = []
    for shape in cmds.listRelatives(node, allDescendents=True, type='mesh', fullPath=True) or []:
        fn = om2.MFnMesh(om2.MSelectionList().add(shape).getDagPath(0))
        pts = np.array(fn.getPoints())
        counts, conn = (np.array(x) for x in fn.getVertices())
        uv_counts, _ = fn.getAssignedUVs()
        if not np.isfinite(pts).all():
            out.append(shape + ' has broken points')
        if (np.array(uv_counts) != counts).any():
            out.append(shape + ' has faces with no UVs')
        start = np.cumsum(counts) - counts
        same = conn == np.roll(conn, -1)
        same[start + counts - 1] = conn[start + counts - 1] == conn[start]
        if same.any():
            out.append(shape + ' has faces that repeat a point')
    return out


def shapes():
    """Things people will really panel."""
    out = {'box': cmds.polyCube(w=600, h=300, d=400)[0], 'cylinder': cmds.polyCylinder(r=200, h=500, sx=24)[0],
           'sphere': cmds.polySphere(r=250)[0], 'ring': cmds.polyTorus(r=300, sr=90, sx=30, sy=16)[0]}
    tri = cmds.polyCylinder(r=200, h=500, sx=24)[0]
    cmds.polyTriangulate(tri)
    out['triangles'] = tri
    hull = cmds.polySphere(r=100, ax=(1, 0, 0))[0]
    cmds.xform(hull, scale=(8, 1.6, 2))
    out['hull'] = hull
    out['doorway'] = cmds.polyCreateFacet(ch=False, p=[
        (-500, 0, 0), (500, 0, 0), (500, 400, 0), (0, 560, 0), (-500, 400, 0), (), (-260, 20, 0), (-260, 220, 0),
        (-140, 220, 0), (-140, 20, 0), (), (100, 150, 0), (100, 250, 0), (200, 250, 0), (200, 150, 0)])[0]
    bevel = cmds.polyCube(w=500, h=300, d=400)[0]
    cmds.polyBevel3(bevel, offset=40, segments=4, ch=False)
    out['bevelled'] = bevel
    inside = cmds.polyCylinder(r=300, h=400, sx=20)[0]
    cmds.polyNormal(inside, normalMode=0, ch=False)
    out['inside'] = inside
    curves = [cmds.circle(r=r, normal=(0, 0, 1), center=(0, y, z))[0] for r, y, z in ((200, 0, 0), (120, 30, 500), (160, 0, 900))]
    out['nurbs'] = cmds.loft(*curves, ch=False)[0]
    cmds.delete(curves)
    lump = cmds.polySphere(r=200, sx=40, sy=30)[0]
    cmds.polyTriangulate(lump)
    fn = om2.MFnMesh(om2.MSelectionList().add(lump).getDagPath(0))
    p = np.array(fn.getPoints())[:, :3]
    p *= 1 + 0.35 * np.sin(p[:, :1] / 60) * np.cos(p[:, 2:] / 50)
    fn.setPoints(om2.MPointArray(p.tolist()))
    out['lumpy'] = lump
    return out


def test_every_style_on_every_shape():
    made = shapes()
    read = {k: api.read(api.pick([n])) for k, n in made.items()}
    worst = 0.0
    for style in core.STYLE_ORDER:
        if style == 'none':
            continue
        bad = []
        for name, s in read.items():
            lo, hi = s.verts.min(0), s.verts.max(0)
            for extra in ({}, dict(wear=1.0, messy=1.0), dict(turn=True, detail=0), dict(window='porthole', wear=0.4),
                          dict(uvMode='unique', scale=0.6)):
                p = api.clean(dict(extra, style=style))
                start = time.time()
                parts, info = core.build(p, s)
                worst = max(worst, time.time() - start)
                # smoothing can bulge a little past a faceted surface
                room = 24 + 0.04 * (hi - lo).max() + (40 if extra.get('wear') else 0)
                for part, m in parts.items():
                    if not np.isfinite(m.verts).all() or max((lo - m.verts).max(), (m.verts - hi).max()) > room:
                        bad.append('%s %s %s strays' % (name, extra, part))
                    if not np.isfinite(m.uvs).all():
                        bad.append('%s %s %s UVs' % (name, extra, part))
        check('%s on %d shapes, 5 ways' % (style, len(read)), not bad, '; '.join(bad[:4]))
    # the worst is fine corrugated iron on a curvy block; most take well under half a second
    check('never slow enough to look stuck', worst < 5, 'slowest %.2fs' % worst)


def _flat_area(m):
    """Area of each face, flat on the XY plane."""
    out = np.zeros(m.faces)
    owner = np.repeat(np.arange(m.faces), m.counts)
    start = np.cumsum(m.counts) - m.counts
    after = np.arange(len(m.conn)) + 1
    after[start + m.counts - 1] = start
    a, b = m.verts[m.conn][:, :2], m.verts[m.conn[after]][:, :2]
    np.add.at(out, owner, surface.cross2(a, b) / 2)
    return out


def test_panels_fit_the_outline():
    wall = api.read(api.pick([shapes()['doorway']]))
    real = wall.area.sum()
    parts, _ = core.build(api.clean(dict(style='flat', gap=0, bevel=0)), wall)
    m = parts['panels']
    top = np.maximum(_flat_area(m), 0).sum()
    check('panels cover the wall exactly, round the door and window', abs(top - real) < 0.002 * real,
          '%.0f of %.0f sq cm' % (top, real))
    inside = [(-200, 100), (150, 200), (450, 480), (-450, 520)]
    owner = np.repeat(np.arange(m.faces), m.counts)
    hit = 0
    for x, y in inside:
        for f in np.flatnonzero(_flat_area(m) > 1e-3):
            q = m.verts[m.conn[owner == f]][:, :2]
            hit += bool(core.inside_loop(q, np.array([[x, y]]))[0])
    check('nothing across the openings or past the gable', hit == 0)
    gap, _ = core.build(api.clean(dict(style='flat', gap=2, bevel=0)), wall)
    less = np.maximum(_flat_area(gap['panels']), 0).sum()
    check('gaps leave gaps', 0.93 * real < less < 0.995 * real, '%.1f%%' % (100 * less / real))


def test_panels_dont_overlap():
    """No two panels share any of the wall, at any setting that isn't a lap."""
    wall = api.read(api.pick([cmds.polyPlane(w=1000, h=600, sx=1, sy=1, axis=(0, 0, 1))[0]]))
    for style in ('flat', 'scifi'):
        parts, info = core.build(api.clean(dict(style=style, extras=0, trim=False, fixing='none', seed=3)), wall)
        area = sum(np.maximum(_flat_area(m), 0)[_faces_up(m)].sum() for k, m in parts.items() if k in ('panels', 'accents'))
        check('%s panels add up to less than the wall' % style, 0.8 * 6e5 < area < 6e5, '%.1f%%' % (area / 6e3))


def _faces_up(m):
    start = np.cumsum(m.counts) - m.counts
    v = m.verts[m.conn]
    n = np.cross(v[start + 1] - v[start], v[start + 2] - v[start])
    return n[:, 2] > 0.95 * np.linalg.norm(n, axis=1)


def test_dents_stay_in_front():
    wall = api.read(api.pick([cmds.polyPlane(w=1000, h=600, sx=1, sy=1, axis=(0, 0, 1))[0]]))
    for style in ('iron', 'plates', 'container', 'flat', 'scifi'):
        p = api.clean(dict(style=style, wear=1.0, dents=1.0, bends=1.0, lifted=0.0, trim=False))
        parts, _ = core.build(p, wall)
        m = parts['panels']
        up = np.unique(m.conn[np.repeat(_faces_up(m), m.counts)])
        flat = core.build(api.clean(dict(p, wear=0.0)), wall)[0]['panels']
        check('%s dents but never through the wall' % style, m.verts[up, 2].min() > -0.01 and len(m.verts) > len(flat.verts),
              'lowest %.2f' % m.verts[up, 2].min())


def test_windows():
    wall = cmds.polyPlane(w=1200, h=400, sx=1, sy=1, axis=(0, 0, 1))[0]
    tower = cmds.polyCylinder(r=300, h=500, sx=24)[0]
    cmds.move(0, 0, -2000, tower)
    for kind in ('factory', 'arched', 'porthole', 'viewport'):
        grp, info = api.create([wall], style='plates', window=kind)
        kids = api._children(grp)
        check('%s windows across a wall' % kind, info['windows'] >= 2 and {'frames', 'glass', 'backing'} <= set(kids),
              '%d windows' % info['windows'])
        check('%s: original hidden, not deleted' % kind, not cmds.getAttr(wall + '.visibility'))
        # look straight through the middle of one with the glass off
        grp, info = api.rebuild(grp, winGlass=False, winFill=False, winCount=1, panesX=2, panesY=1, winFrame=3)
        fn = [om2.MFnMesh(om2.MSelectionList().add(cmds.listRelatives(k, s=True, f=True)[0]).getDagPath(0))
              for n, k in api._children(grp).items()]
        w = core.WINDOWS[kind]['width']
        ray = [f.anyIntersection(om2.MFloatPoint(w * 0.2, 5, 500), om2.MFloatVector(0, 0, -1), om2.MSpace.kWorld, 1000, False)
               for f in fn]
        check('%s: the opening goes right through' % kind, not any(r and r[2] >= 0 for r in ray))
        check('%s: clean meshes' % kind, not bad_mesh(grp), str(bad_mesh(grp)[:2]))
        cmds.delete(grp)
        cmds.setAttr(wall + '.visibility', True)
    grp, info = api.create([tower], style='iron', window='arched', winWidth=100, winHeight=160, winFill=False, winCount=5)
    check('exactly 5 round a tower', info['windows'] == 5, str(info['windows']))
    grp, info = api.create([wall], window='factory', winRows=2, winHeight=100, winFill=False, winCount=3)
    check('2 rows of 3', info['windows'] == 6, str(info['windows']))
    try:
        api.create([wall], window='factory', winHeight=900)
        check('refuses windows that are too big', False)
    except api.PanelGenError as e:
        check('refuses windows that are too big', 'smaller' in str(e), str(e))


def test_sawtooth():
    box = cmds.polyCube(w=1200, h=300, d=900)[0]
    grp, info = api.create([box], style='iron', window='sawtooth', winWidth=300, winHeight=150)
    top = cmds.exactWorldBoundingBox(api._children(grp)['glass'])
    check('sawtooth sits on the roof', top[1] > 149 and 250 < top[4] < 310, '%.0f to %.0f' % (top[1], top[4]))
    check('sawtooth clean', not bad_mesh(grp), str(bad_mesh(grp)[:2]))
    wall = cmds.polyCylinder(r=100, h=300)[0]
    try:
        api.create([wall + '.f[0:19]'], window='sawtooth')
        check('needs a flat roof', False)
    except api.PanelGenError as e:
        check('needs a flat roof', 'flat roof' in str(e), str(e))


def test_faces_only():
    box = cmds.polyCube(w=600, h=300, d=400)[0]
    grp, info = api.create([box + '.f[0]'], style='flat')
    bb = cmds.exactWorldBoundingBox(grp)
    check('only on the picked face', bb[2] > 199 and bb[5] < 206, str([round(x) for x in bb]))
    check('original still showing', cmds.getAttr(box + '.visibility'))
    grp, info = api.rebuild(grp, window='factory')
    rest = api._children(grp).get('rest')
    check('hidden, with a copy of its other faces', not cmds.getAttr(box + '.visibility') and rest and
          cmds.polyEvaluate(rest, face=True) == 5)
    check('original keeps all its faces', cmds.polyEvaluate(box, face=True) == 6)
    grp, info = api.rebuild(grp, window='none')
    check('back again without windows', cmds.getAttr(box + '.visibility') and 'rest' not in api._children(grp))


def test_settings():
    box = cmds.polyCube(w=600, h=300, d=400)[0]
    grp, _ = api.create([box], style='iron', messy=0.3, overlap=20)
    p = api.settings(grp)
    check('settings kept', p['style'] == 'iron' and p['messy'] == 0.3 and p['overlap'] == 20 and p['waveWidth'] == 7.6)
    a = points(grp)
    again = np.array(cmds.exactWorldBoundingBox(grp))
    grp, _ = api.rebuild(grp)
    check('same settings, same result', points(grp) == a and
          np.allclose(cmds.exactWorldBoundingBox(grp), again))
    cmds.move(500, 0, 0, box)
    grp, _ = api.rebuild(grp)
    check('follows the surface when it moves', abs(cmds.exactWorldBoundingBox(grp)[0] - again[0] - 500) < 1)
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name='mine_SG')
    cmds.sets(api._children(grp)['panels'], edit=True, forceElement=sg)
    grp, _ = api.rebuild(grp, seed=5)
    check('keeps a material you gave it', api._shading_group(api._children(grp)['panels']) == 'mine_SG')
    grp, _ = api.rebuild(grp, style='container', doors=True)
    check('name follows the style', grp.endswith('containerPanels_GRP'), grp)
    path = os.path.join(cmds.internalVar(userTmpDir=True), 'panelGenTest.ma')
    cmds.file(rename=path)
    cmds.file(save=True, type='mayaAscii', force=True)
    cmds.file(path, open=True, force=True)
    grp, info = api.rebuild(cmds.ls('containerPanels_GRP')[0], doors=False)
    check('still editable after saving and reopening', info['panels'] > 0)
    os.remove(path)
    cmds.delete(api._node(api.source(grp)[0]))
    try:
        api.rebuild(grp)
        check('says so when the surface is gone', False)
    except api.PanelGenError as e:
        check('says so when the surface is gone', 'deleted' in str(e), str(e))
    cmds.select(grp)
    try:
        api.create()
        check('refuses to panel its own panels', False)
    except api.PanelGenError as e:
        check('refuses to panel its own panels', 'Edit selected' in str(e))


def test_undo():
    box = cmds.polyCube(w=600, h=300, d=400)[0]
    before = set(cmds.ls(dag=True))
    grp, _ = api.create([box], style='plates')
    count = points(grp)
    grp, _ = api.rebuild(grp, window='factory')
    cmds.undo()
    check('undo a change', points(grp) == count and cmds.getAttr(box + '.visibility') and
          api.settings(grp)['window'] == 'none')
    cmds.redo()
    check('rebuilt parts keep their names', 'panels_GEO' in {c.rpartition('|')[2] for c in api._children(grp).values()})
    check('redo it', points(grp) != count and not cmds.getAttr(box + '.visibility'))
    cmds.undo()
    cmds.undo()
    check('undo the lot', set(cmds.ls(dag=True)) == before, str(set(cmds.ls(dag=True)) - before))


def test_awkward_input():
    box = cmds.polyCube(w=600, h=300, d=400)[0]
    cmds.setAttr(box + '.scaleX', -1)
    grp, _ = api.create([box], style='flat')
    bb = cmds.exactWorldBoundingBox(grp)
    check('mirrored objects get panels on the outside', bb[3] > 302, '%.1f' % bb[3])
    grp2, _ = api.create([box], style='flat', flip=True)
    bb = cmds.exactWorldBoundingBox(grp2)
    check('Other side puts them inside', bb[3] < 301, '%.1f' % bb[3])
    ball = cmds.sphere(r=200, ch=False)[0]
    cmds.move(0, 0, 70, cmds.group(ball))
    cmds.move(0, 900, 0, ball)
    cmds.scale(1, 0.5, 1, ball)
    grp, _ = api.create([ball], style='plates')
    bb = cmds.exactWorldBoundingBox(grp)
    check('NURBS, where it really is', abs((bb[1] + bb[4]) / 2 - 900) < 3 and bb[4] - bb[1] < 225, str([round(x) for x in bb]))
    check('NURBS clean', not bad_mesh(grp), str(bad_mesh(grp)[:2]))
    toy = cmds.polyCube(w=12, h=6, d=8)[0]
    s = api.suggest_scale(api.pick([toy]), style='scifi')
    grp, info = api.create([toy], style='scifi', scale=s)
    check('toy size gets its own scale', 0.01 < s < 0.1 and info['panels'] > 20, 'scale %s, %d panels' % (s, info['panels']))
    group = cmds.group(box, ball)
    check('a group means everything in it', len(api.pick([group])) == 2)
    for bad, word in (([], 'Select'), ([box + '.e[0]'], 'faces')):
        try:
            cmds.select(clear=True)
            api.create(bad)
            check('refuses %s' % bad, False)
        except api.PanelGenError as e:
            check('refuses %s' % bad, word in str(e), str(e))
    try:
        api.create([box], width=1, height=1)
        check('refuses a silly number of panels', False)
    except api.PanelGenError as e:
        check('refuses a silly number of panels', 'bigger' in str(e), str(e))
    cmds.upAxis(axis='z')
    wall = cmds.polyCube(w=400, h=50, d=300)[0]
    grp, info = api.create([wall], style='flat')
    cmds.upAxis(axis='y')
    check('Z-up scenes', np.allclose(np.array(cmds.exactWorldBoundingBox(grp)), [-203, -28, -153, 203, 28, 153], atol=0.5),
          str([round(x) for x in cmds.exactWorldBoundingBox(grp)]))


def test_uvs():
    box = cmds.polyCube(w=600, h=300, d=400)[0]
    for style in ('scifi', 'iron', 'container'):
        grp, _ = api.create([box], style=style, uvMode='unique', window='factory' if style == 'scifi' else 'none')
        bad = []
        for part, node in api._children(grp).items():
            fn = om2.MFnMesh(om2.MSelectionList().add(cmds.listRelatives(node, s=True, f=True)[0]).getDagPath(0))
            u, v = (np.array(x) for x in fn.getUVs())
            if u.min() < -1e-6 or v.min() < -1e-6 or u.max() > 1 + 1e-6 or v.max() > 1 + 1e-6:
                bad.append(part + ' outside 0-1')
            if u.max() < 0.8 or v.max() < 0.6:
                bad.append(part + ' wastes space')
        check('%s: unique UVs fit 0-1' % style, not bad, str(bad))
        check('%s: clean meshes' % style, not bad_mesh(grp), str(bad_mesh(grp)[:2]))


def test_separate():
    box = cmds.polyCube(w=600, h=300, d=400)[0]
    grp, info = api.create([box], style='flat', separate=True, trim=False)
    kids = cmds.listRelatives(api._children(grp)['panels'], children=True, fullPath=True)
    check('one object per panel', len(kids) == info['panels'], '%d of %d' % (len(kids), info['panels']))
    check('pivots in the middle', np.allclose(cmds.xform(kids[0], q=True, rp=True, ws=True), cmds.objectCenter(kids[0]), atol=0.1))


for test in (test_every_style_on_every_shape, test_panels_fit_the_outline, test_panels_dont_overlap,
             test_dents_stay_in_front, test_windows, test_sawtooth, test_faces_only, test_settings, test_undo,
             test_awkward_input, test_uvs, test_separate):
    section(test)

print('%d/%d passed' % (sum(results), len(results)))
sys.stdout.flush()
os._exit(0 if all(results) else 1)
