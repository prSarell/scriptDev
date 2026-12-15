"""Headless checks of the pipe and duct tool. Run with: mayapy test_pipeGen_mayapy.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'modelKit')]
from kitTesting import check, cmds, facets, jobs, np, open_edges, run, select, uprights, uv_trouble, volume, wait
import panelGen_api
import pipeGen_api as api
import pipeGen_core as core
import pipeGen_ui
from modelKit_plan import Plan

ELL = [(0, 0), (0, 900), (400, 900), (400, 400), (1000, 400), (1000, 0)]


def room(w=800, h=300, d=600):
    """Four walls, a floor and a ceiling, all facing in."""
    node = cmds.polyCube(w=w, h=h, d=d, name='room')[0]
    cmds.move(0, h / 2, 0, node)
    cmds.polyNormal(node, normalMode=0, ch=False)
    return cmds.ls(node, long=True)[0]


def things():
    tank = cmds.polyCylinder(r=300, h=700, sx=40, name='tank')[0]
    cmds.move(0, 350, 0, tank)
    ball = cmds.polySphere(r=300, name='ball')[0]
    turned = uprights(ELL, 420, 'ell')
    cmds.rotate(0, 27, 0, turned)
    return {'L-shape, turned': (turned, 'walls'), 'tank': (tank, 'walls'), 'ball': (ball, 'all'), 'ceiling': (room(), 'under'), 'room': (room(), 'walls'),
            'roof': (cmds.polyPlane(w=1500, h=900, sx=1, sy=1, name='roof')[0], 'top')}


def buried(plan, v):
    """How many points are inside the object, allowing for the grid its outline is read on."""
    c = ((np.stack([v @ plan.A, v @ plan.B], 1) - plan.lo) / plan.cell).astype(int)
    ok = ((c >= 2) & (c < np.array(plan.shape) - 2)).all(1)
    c, v = c[ok], v[ok]
    near = np.min([plan.high[c[:, 0] + i, c[:, 1] + j] for i in (-2, 0, 2) for j in (-2, 0, 2)], axis=0)
    return int(((v[:, 1] < near - 3) & (v[:, 1] > plan.base + 1)).sum())


def meet(lines):
    """Pairs of pipes from different places that run into each other, and by how much."""
    out = []
    thick = []
    for i, (n, p, lane) in enumerate(lines):
        step = np.linalg.norm(np.diff(p, axis=0), axis=1)
        s = np.concatenate([[0], np.cumsum(step)])
        at = np.arange(0.5 * lane.w, s[-1] - 0.5 * lane.w, max(0.4 * min(lane.w, lane.d), s[-1] / 3000))
        thick.append((np.column_stack([np.interp(at, s, p[:, k]) for k in range(3)]), min(lane.w, lane.d) / 2))
    for i in range(len(thick)):
        for j in range(i):
            (a, r0), (b, r1) = thick[i], thick[j]
            if not len(a) or not len(b) or (a.min(0) - r0 > b.max(0) + r1).any() or (b.min(0) - r1 > a.max(0) + r0).any():
                continue
            d = min(np.linalg.norm(a[k:k + 300, None] - b[None], axis=2).min() for k in range(0, len(a), 300))
            if d < 0.97 * (r0 + r1):
                out.append((i, j, round(r0 + r1 - d, 2)))
    return out


def test_shapes():
    """Every style on every sort of surface: solid, off the surface, and no two pipes touching."""
    for name, (node, where) in things().items():
        surface, _, _ = api.read(api.pick([node]))
        plan = Plan(surface, 1.0)
        flat = [(q.mean, q.pos[0, 0]) for q in core.split(surface) if q.flat]
        for style in core.STYLE_ORDER:
            bad, n = [], 0
            for extra in (dict(), dict(layout='up', runs=6, wander=0.8), dict(layout='mixed', layers=2, runs=6, seed=5), dict(wander=0.0, ends='cap', vary=1.0),
                          dict(wear=1.0, missing=40, ends='edge', seed=3), dict(detail=2, unit=True, valves=100, branches=100, vents=100, seed=2)):
                p = api.clean(dict(extra, style=style, where=where))
                if name in ('ball', 'tank') and style in core.AIR:
                    p['size'] *= 0.6
                try:
                    b = core._Build(p, surface)
                    parts, info = b.run()
                except Exception as e:
                    bad.append('%s: %r' % (extra, e))
                    continue
                n += 1
                for part, m in parts.items():
                    if not np.isfinite(m.verts).all():
                        bad.append('%s: broken %s' % (extra, part))
                    elif part != 'fixings' and (open_edges(m) or volume(m) <= 0):
                        bad.append('%s: %s not solid (%d, %.0f)' % (extra, part, open_edges(m), volume(m)))
                    if name == 'ball':
                        deep = 300 - np.linalg.norm(m.verts, axis=1).min()
                    elif name == 'tank':
                        deep = 300 * np.cos(np.pi / 40) - np.linalg.norm(m.verts[:, [0, 2]], axis=1).min()
                    elif name in ('ceiling', 'room', 'roof'):
                        deep = max(-((m.verts - at) @ nor).min() for nor, at in flat)
                    else:
                        deep = 0
                        if part != 'fixings' and buried(plan, m.verts):
                            bad.append('%s: %s inside the walls (%d)' % (extra, part, buried(plan, m.verts)))
                    if deep > 2.5 + (6 if name in ('ball', 'tank') else 0) + 0.06 * p['size'] * (name in ('ball', 'tank')):
                        bad.append('%s: %s %.1f through the surface' % (extra, part, deep))
                hit = meet(b.lines)
                if hit:
                    bad.append('%s: pipes meet %s' % (extra, hit[:4]))
            check('%s, %s' % (name, style), not bad, '%d builds, %d bad %s' % (n, len(bad), bad[:4]))


def test_sense():
    cmds.file(new=True, force=True)
    wall = cmds.polyPlane(w=800, h=300, sx=1, sy=1, axis=(0, 0, 1), name='wall')[0]
    cmds.move(0, 150, 0, wall)
    door, window = cmds.polyCube(w=120, h=210, d=10, name='door')[0], cmds.polyCube(w=100, h=80, d=10, name='win')[0]
    cmds.move(-150, 105, 0, door)
    cmds.move(200, 190, 0, window)
    src = api.pick([wall, door, window])
    check('wall told from its door and window', src['items'][0][1] == 'wall' and len(src['openings']) == 2, api.describe_source(src))
    got = api.read(src)
    bad, n = 0, 0
    for seed in range(12):
        for style in ('industrial', 'plumbing', 'conduit'):
            b = core._Build(api.clean(dict(style=style, seed=seed, wander=0.6, runs=5)), *got)
            b.run()
            for _, p, lane in b.lines:
                n += 1
                q = np.concatenate([a + (c - a) * np.linspace(0, 1, 20)[:, None] for a, c in zip(p, p[1:])])
                for x0, x1, y0, y1 in ((-210, -90, 0, 210), (150, 250, 150, 230)):
                    bad += bool(((q[:, 0] > x0) & (q[:, 0] < x1) & (q[:, 1] > y0) & (q[:, 1] < y1)).any())
    check('nothing crosses the door or window', n > 60 and not bad, '%d of %d pipes' % (bad, n))
    a = core.build(api.clean(dict(style='industrial')), *got)[0]
    b = core.build(api.clean(dict(style='industrial', wear=0.3)), *got)[0]
    check('wear keeps the layout', abs(np.ptp(a['pipes'].verts, axis=0) - np.ptp(b['pipes'].verts, axis=0)).max() < 4 and a['pipes'].piece.max() == b['pipes'].piece.max())
    c = core.build(api.clean(dict(style='industrial', valves=0, branches=0, supports=False, joints=False, ends='cap')), *got)[0]
    check('parts can be turned off', 'valves' not in c and 'supports' not in c, sorted(c))
    for style in core.STYLE_ORDER:
        parts, _ = core.build(api.clean(dict(style=style, detail=0, size=min(core.STYLES[style]['size'], 20))), *got)
        trouble = uv_trouble(list(parts.values()))
        if trouble[1] or trouble[2]:
            check('UVs ' + style, False, trouble)
    check('UVs never overlap', True)
    try:
        core.build(api.clean(dict(size=500)), *got)
        check('too big is explained', False)
    except core.PipeGenError as e:
        check('too big is explained', 'too big' in str(e), e)
    try:
        core.build(api.clean(dict(where='under')), *got)
        check('no ceiling is explained', False)
    except core.PipeGenError as e:
        check('no ceiling is explained', 'no ceilings' in str(e), e)


def test_scene():
    cmds.file(new=True, force=True)
    box = cmds.ls(cmds.polyCube(w=900, h=400, d=500, name='block')[0], long=True)[0]
    cmds.move(0, 200, 0, box)
    before = set(cmds.ls(dag=True))
    cmds.select(box)
    grp, info = api.create()
    check('made, named, object untouched', grp.endswith('industrialPipes_GRP') and cmds.getAttr(box + '.visibility'), api.describe(api.settings(grp), info))
    grp, info = api.rebuild(grp, style='duct')
    check('turned into ducts', grp.endswith('ductDucts_GRP') and 'ducts' in api.children(grp) and 'pipes' not in api.children(grp), api.describe(api.settings(grp), info))
    cmds.undo()
    cmds.undo()
    check('undo the lot', set(cmds.ls(dag=True)) == before)
    top = next(f for f in cmds.ls(box + '.f[*]', flatten=True, long=True) if float(cmds.polyInfo(f, faceNormals=True)[0].split()[-2]) > 0.9)
    grp, info = api.create([top], style='spiral', unit=True)
    b = cmds.exactWorldBoundingBox(grp)
    check('only on the picked face', b[1] > 395 and b[0] > -452 and b[3] < 452, np.round(b))
    # along a curve that goes round a corner
    line = cmds.curve(d=1, p=[(-300, 300, 260), (200, 300, 260), (200, 120, 260), (460, 120, 260), (460, 120, -200)], name='line')
    grp, info = api.create([box, line], style='plumbing', lanes=2)
    b = cmds.exactWorldBoundingBox(api.children(grp)['pipes'])
    check('follows a curve', info['runs'] == 1 and info['pipes'] == 2 and b[0] < -290 and b[3] > 450 and b[2] < -190, '%s %s' % (np.round(b), api.describe_source(api.source(grp))))
    cmds.move(0, 40, 0, line, relative=True)
    grp, info = api.rebuild(grp)
    check('and keeps following it', abs(cmds.exactWorldBoundingBox(api.children(grp)['pipes'])[4] - b[4] - 40) < 1)
    smooth = cmds.curve(d=3, p=[(-400, 100, 251), (-200, 350, 251), (0, 50, 251), (200, 350, 251), (400, 100, 251)])
    grp, info = api.create([box, smooth], style='duct', size=25)
    check('a smooth curve too', info['length'] > 800, info['length'])
    pan, _ = panelGen_api.create([box], style='iron')
    grp, info = api.create([pan])
    check('on a panelled object', api.source(grp)['items'][0][1] == 'block')
    for items, word in (([], 'Select an object'), ([grp], 'already pipework')):
        try:
            api.create(items)
            check('explains: ' + word, False)
        except core.PanelGenError as e:
            check('explains: ' + word, word in str(e), e)
    cmds.xform(box, scale=(0.01, 0.01, -0.01), translation=(0, 2, 0))
    src = api.pick([box])
    grp, info = api.create(src, scale=api.suggest_scale(src), style='iron')
    check('in metres, mirrored', api.suggest_scale(src) == 0.01 and info['pipes'] > 2 and np.ptp(np.array(cmds.exactWorldBoundingBox(grp)).reshape(2, 3), axis=0).max() < 10.5, info)
    grp, info = api.create(src, scale=0.01, separate=True)
    check('separate pipes', len(cmds.listRelatives(api.children(grp)['pipes'], children=True)) >= info['pipes'])


def test_window():
    cmds.file(new=True, force=True)
    one, two = cmds.polyCube(w=900, h=400, d=500, name='one')[0], cmds.polyCube(w=9, h=4, d=5, name='two')[0]
    cmds.move(0, 200, 0, one)
    cmds.move(1500, 2, 0, two)
    line = cmds.curve(d=1, p=[(-300, 300, 260), (300, 300, 260)], name='line')
    win = pipeGen_ui.show()
    get = lambda u: api.settings(cmds.ls(u, long=True)[0])
    select(one)
    win._create()
    a = win._target
    check('window: makes some', a and get(a)['scale'] == 1.0, win.status.text())
    win.w['style'].setValue('spiral')
    wait()
    check('window: style sets the sliders too', get(a)['style'] == 'spiral' and get(a)['size'] == 40 and win.w['size'].value() == 40, win.status.text())
    select(line)
    check('window: picking a curve keeps hold of the pipes', win._target == a)
    win.more_button.click()
    check('window: add the curve', len(api.source(cmds.ls(a, long=True)[0])['curves']) == 1, win.status.text())
    win.drop_button.click()
    check('window: and clear it', not api.source(cmds.ls(a, long=True)[0])['curves'])
    select(two)
    win._release('')
    select(two)
    win._create()
    b = win._target
    check('window: another gets its own scale', a != b and get(b)['scale'] == 0.01 and len(api.all_groups()) == 2, win.status.text())
    select(cmds.ls(a, long=True)[0])
    check('window: back to the first', win._target == a and win.w['scale'].value() == 1.0)
    cmds.select(clear=True)
    win.close()
    check('window: closing stops watching', not jobs)


run(test_shapes, test_sense, test_scene, test_window)
