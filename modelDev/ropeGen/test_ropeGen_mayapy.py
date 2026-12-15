"""
mayapy test for ropeGen: run with
    mayapy modelDev/ropeGen/test_ropeGen_mayapy.py
"""
import os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maya.standalone; maya.standalone.initialize()
import numpy as np
import maya.cmds as cmds
import ropeGen_core as core
import ropeGen_api as api

results = []


def check(label, ok, note=''):
    results.append(bool(ok))
    print('%s  %s  %s' % ('PASS' if ok else 'FAIL', label, note))


def new(up='y'):
    cmds.file(new=True, force=True)
    cmds.upAxis(axis=up)
    cmds.undoInfo(state=True, infinity=True)


def meshes(grp):
    return cmds.listRelatives(grp, allDescendents=True, type='mesh', fullPath=True) or []


def geo(grp):
    return api._child(grp, 'geo')


def uv_box(node):
    (u0, u1), (v0, v1) = cmds.polyEvaluate(node, boundingBox2d=True)
    return u0, v0, u1, v1


def uv_flipped(node):
    """Faces whose UVs wind the wrong way."""
    import maya.api.OpenMaya as om2
    fn = om2.MFnMesh(om2.MSelectionList().add(node).getDagPath(0).extendToShape())
    u, v = (np.array(x) for x in fn.getUVs())
    counts, ids = (np.array(x) for x in fn.getAssignedUVs())
    start = np.cumsum(counts) - counts
    after = np.arange(len(ids)) + 1
    after[start + counts - 1] = start
    a, b = ids, ids[after]
    area = np.add.reduceat(u[a] * v[b] - u[b] * v[a], start)
    return int((area <= 0).sum())


# every type, straight
new()
for kind in core.TYPE_ORDER:
    t = 1.0 if kind.startswith('chain') else 2.0
    grp, info = api.create(type=kind, length=60, thickness=t, pattern='straight', messy=0)
    box = cmds.exactWorldBoundingBox(geo(grp))
    size = [box[3] - box[0], box[4] - box[1], box[5] - box[2]]
    long_ok = abs(size[0] - 60) < (4.0 if kind.startswith('chain') else 0.5)
    wide = t if not kind.startswith('chain') else core.chain_dims(dict(type=kind, thickness=t))[2]
    check('%s size' % kind, long_ok and wide * 0.7 < max(size[1:]) < wide * 1.08 and -0.02 < box[1] < 0.06,
          '%.2f x %.2f x %.2f, floor %.3f' % (size[0], size[1], size[2], box[1]))
    bad = cmds.polyInfo(geo(grp), nonManifoldEdges=True, laminaFaces=True)
    check('%s clean mesh, UVs face up' % kind, not bad and uv_flipped(geo(grp)) == 0)

# rope construction
for kw in (dict(strands=2), dict(strands=4, leftHanded=True), dict(strands=6, twist=2.2)):
    grp, _ = api.create(type='rope_twisted', length=40, pattern='straight', **kw)
    shells = cmds.polyEvaluate(geo(grp), shell=True)
    check('twisted %s' % kw, shells == kw['strands'] + (kw['strands'] > 3), '%d shells' % shells)
for weave in core.WEAVE_ORDER:
    for carriers in (8, 16, 24):
        grp, _ = api.create(type='rope_braided', weave=weave, carriers=carriers, length=12, pattern='straight')
        shells = cmds.polyEvaluate(geo(grp), shell=True)
        box = cmds.exactWorldBoundingBox(geo(grp))
        check('braid %s %d' % (weave, carriers),
              shells == 1 + carriers * (2 if weave == 'basket' else 1) and abs(box[4] - box[1] - 2) < 0.12,
              '%d shells, %.2f thick' % (shells, box[4] - box[1]))

# every pattern from neat to messy, on ropes and chains
new()
for kind, t in (('rope_twisted', 2.0), ('cable_smooth', 1.0), ('chain_short', 0.8)):
    for pattern in ('coil', 'eight', 'hook'):
        for messy in (0.0, 0.5, 1.0):
            grp, info = api.create(type=kind, thickness=t, pattern=pattern, messy=messy, length=800)
            box = cmds.exactWorldBoundingBox(grp)
            check('%s %s %.1f' % (kind, pattern, messy),
                  info['overlap'] < 0.01 and box[1] > -0.05 and abs(info['length'] - 800) < 0.5,
                  api.describe(api.settings(grp), info))
            cmds.delete(grp)

# UV modes
new()
for kind, t in (('rope_twisted', 2.0), ('rope_braided', 2.0), ('cable_smooth', 2.0), ('chain_short', 0.8),
                ('chain_stud', 0.8)):
    start = time.time()
    grp, _ = api.create(type=kind, thickness=t, length=300, detail=0, uvMode='unique')
    took = time.time() - start
    u0, v0, u1, v1 = uv_box(geo(grp))
    clash = cmds.polyUVOverlap(cmds.polyListComponentConversion(geo(grp), toFace=True),
                               overlappingComponents=True) or []
    check('%s unique UVs' % kind, u0 >= 0 and v0 >= 0 and u1 <= 1 and v1 <= 1 and max(u1, v1) > 0.85
          and not clash and uv_flipped(geo(grp)) == 0,
          'used %.2f x %.2f, %d overlapping, %.1fs' % (u1 - u0, v1 - v0, len(clash), took))

new()
grp, _ = api.create(length=300, detail=0, uvMode='tile')
check('overlap test can tell the difference', cmds.polyUVOverlap(
    cmds.polyListComponentConversion(geo(grp), toFace=True), overlappingComponents=True))

# editing in place
new()
grp, _ = api.create(type='rope_twisted', length=300)
cmds.setAttr(grp + '.translateX', 50)
grp = cmds.ls(cmds.rename(grp, 'myRope'), long=True)[0]
mat = cmds.shadingNode('lambert', asShader=True)
sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True)
cmds.connectAttr(mat + '.outColor', sg + '.surfaceShader')
cmds.sets(geo(grp), edit=True, forceElement=sg)
before = cmds.polyEvaluate(geo(grp), face=True)
grp2, _ = api.rebuild(grp, length=500, messy=0.8)
check('rebuild keeps name, place and material',
      grp2 == grp and cmds.getAttr(grp + '.translateX') == 50 and api._shading_group(geo(grp)) == sg
      and len(meshes(grp)) == 1 and cmds.polyEvaluate(geo(grp), face=True) > before)
after = cmds.polyEvaluate(geo(grp), face=True)
cmds.undo()
check('undo rebuild', len(meshes(grp)) == 1 and cmds.polyEvaluate(geo(grp), face=True) == before
      and api.settings(grp)['length'] == 300)
cmds.redo()
check('redo rebuild', len(meshes(grp)) == 1 and cmds.polyEvaluate(geo(grp), face=True) == after)
check('no stray nodes', set(cmds.ls(assemblies=True)) == {'persp', 'top', 'front', 'side', 'myRope'},
      cmds.ls(assemblies=True))
grp, _ = api.create(length=100)
cmds.undo()
check('undo create', not cmds.objExists(grp))
cmds.redo()
check('redo create', cmds.objExists(grp) and len(meshes(grp)) == 1)

grp, _ = api.rebuild(grp, type='chain_short', thickness=0.8)
check('name follows the type', grp == '|chain_short_GRP', grp)

# hook placement follows until moved
new()
grp, info = api.create(pattern='hook')
check('hook hangs clear of the ground', cmds.exactWorldBoundingBox(grp)[1] > 0 and api._child(grp, 'hook'))
api.rebuild(grp, pattern='coil')
check('back to the ground', abs(cmds.getAttr(grp + '.translateY')) < 1e-6 and not api._child(grp, 'hook'))
api.rebuild(grp, pattern='hook')
cmds.setAttr(grp + '.translateY', 200)
api.rebuild(grp, hangDrop=40)
check('stays where you moved it', cmds.getAttr(grp + '.translateY') == 200)

# separate links match the combined mesh
for up in 'yz':
    new(up)
    kw = dict(type='chain_curb', thickness=0.8, length=200, messy=0.4)
    a, i1 = api.create(**kw)
    b, i2 = api.create(separateLinks=True, **kw)
    va, vb = (np.concatenate([np.reshape(cmds.xform(m + '.vtx[*]', query=True, worldSpace=True, translation=True),
                                         (-1, 3)) for m in meshes(g)]) for g in (a, b))
    p = va - vb
    check('separate links, %s up' % up, i1['links'] == i2['links'] == len(meshes(b)) and np.abs(p).max() < 1e-3,
          'worst %.5f' % np.abs(p).max())
    c, _ = api.create(type='cable_smooth', length=300)
    box = cmds.exactWorldBoundingBox(c)
    flat = box[4] - box[1] if up == 'y' else box[5] - box[2]
    check('coil lies flat, %s up' % up, flat < 15 and box[1 if up == 'y' else 2] > -0.05, '%.1f' % flat)
    api.rebuild(b, messy=0.1)
    check('separate links rebuild', len(meshes(b)) == i2['links'])
    crv = cmds.circle(radius=40, sections=12)[0]
    cmds.move(0, 100, 0, crv)
    c, info = api.create(type='rope_twisted', length=200, pattern='curve', curve=crv, messy=0, keepCurve=True)
    q, r = cmds.exactWorldBoundingBox(geo(c)), cmds.exactWorldBoundingBox(crv)
    check('follows a curve, %s up' % up, abs(q[4] - r[4]) < 1.2 and abs(info['length'] - 200) < 0.5
          and api._child(c, 'curve'))

# knots and joiners
def fitted(grp):
    top = api._child(grp, 'fittings')
    return cmds.listRelatives(top, children=True, fullPath=True) or [] if top else []


new()
for kind in core.FITTINGS:
    link = core.FITTINGS[kind]['group'] == 'link'
    on = 'chain_short' if link else 'rope_twisted' if core.FITTINGS[kind]['group'] == 'knot' else 'cable_smooth'
    grp, info = api.create(type=on, thickness=1.0, length=400, pattern='straight', messy=0,
                           fitKind=kind, fitCount=3, fitStart=20, fitEnd=80, uvMode='unique')
    parts = fitted(grp)
    whole = cmds.exactWorldBoundingBox(geo(grp))
    along = [(cmds.objectCenter(n)[0] - whole[0]) / (whole[3] - whole[0]) * 100 for n in parts]
    low = min(cmds.exactWorldBoundingBox(n)[1] for n in parts)
    uv = [uv_box(n) for n in parts]
    check('%s: three, separate, in place' % kind,
          len(parts) == 3 and np.abs(np.array(along) - [20, 50, 80]).max() < 3 and -0.03 < low < 0.3
          and abs(info['length'] - 400) < 0.5,
          'at %s, lowest %.2f' % (', '.join('%.1f%%' % x for x in along), low))
    check('%s: clean mesh and UVs' % kind,
          not any(cmds.polyInfo(n, nonManifoldEdges=True, laminaFaces=True) for n in parts)
          and all(uv_flipped(n) == 0 for n in parts)
          and all(min(b) >= 0 and max(b) <= 1 for b in uv))
    cmds.delete(grp)

for kw in (dict(type='rope_twisted', fitKind='overhand', fitCount=6), dict(type='rope_braided', fitKind='eight', fitCount=3),
           dict(type='rope_twisted', fitKind='reef', fitCount=2), dict(type='cable_smooth', fitKind='plug', fitCount=3),
           dict(type='cable_smooth', fitKind='box', fitCount=2), dict(type='chain_short', thickness=0.8, fitKind='shackle', fitCount=4)):
    for pattern in ('coil', 'eight', 'hook'):
        worst, slow = 0.0, 0.0
        for messy in (0.0, 0.3, 0.7, 1.0):
            begin = time.time()
            grp, info = api.create(**dict(dict(thickness=2.0, length=1000, pattern=pattern, messy=messy), **kw))
            slow = max(slow, time.time() - begin)
            worst = max(worst, info['overlap'])
            ok = len(fitted(grp)) == kw['fitCount']
            cmds.delete(grp)
        check('%s in a %s, neat to messy' % (kw['fitKind'], pattern), ok and worst < 0.05,
              'worst overlap %.1f%%, slowest %.1fs' % (worst * 100, slow))

grp, info = api.create(type='rope_twisted', length=500, pattern='straight', messy=0, fitKind='overhand', fitEven=False,
                       fitCount=3, fitList=[['reef', 90], ['overhand', 10], ['whipping', 50]])
check('placed by hand, mixed kinds', [n.rpartition('|')[2][:5] for n in fitted(grp)] == ['overh', 'reef_', 'whipp']
      or sorted(f['kind'] for f in info['fittings']) == ['overhand', 'reef', 'whipping'], api.describe(api.settings(grp), info))
lam = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name='mine_SG')
whip = [n for n in fitted(grp) if 'whipping' in n][0]
cmds.sets(whip, edit=True, forceElement=lam)
api.rebuild(grp, messy=0.5)
whip = [n for n in fitted(grp) if 'whipping' in n][0]
check('joiner keeps a material you gave it', api._shading_group(whip) == lam)
cmds.undo()
check('undo with knots', len(fitted(grp)) == 3)
api.rebuild(grp, fitEven=True, fitKind='none')
check('none removes them all', not fitted(grp))
grp, _ = api.rebuild(grp, type='chain_short', thickness=0.8, fitKind='overhand')
check('a chain ignores rope knots', not fitted(grp))
a, i1 = api.create(type='chain_short', thickness=0.8, length=200, fitKind='quicklink', fitCount=3)
b, i2 = api.create(type='chain_short', thickness=0.8, length=200, fitKind='quicklink', fitCount=3, separateLinks=True)
check('joiners replace links', i1['links'] == i2['links'] == len(meshes(b)), '%d, %d objects' % (i1['links'], len(meshes(b))))
c, info = api.create(type='rope_twisted', length=300, fitKind='overhand', fitCount=2, fitStart=0, fitEnd=100)
check('stopper knots at both ends', len(fitted(c)) == 2 and info['overlap'] < 0.02)

# refusals leave nothing behind
new()
for label, kw in (('too many knots', dict(length=100, fitKind='barrel', fitCount=9)), ('too short', dict(length=1, thickness=5)), ('no curve', dict(pattern='curve')),
                  ('too long', dict(length=1e6, thickness=0.1)), ('zero', dict(thickness=0)),
                  ('too heavy', dict(type='cable_steel', length=20000, detail=2))):
    try:
        api.create(**kw)
        msg = ''
    except api.RopeGenError as err:
        msg = str(err)
    check('refuses %s' % label, msg and len(cmds.ls(assemblies=True)) == 4, msg)

print('\n%d/%d passed' % (sum(results), len(results)))
sys.stdout.flush()
os._exit(0 if all(results) else 1)
