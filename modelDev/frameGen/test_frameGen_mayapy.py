"""Headless checks of the building frame tool. Run with: mayapy test_frameGen_mayapy.py"""
import math
import os
import sys
import time
import traceback

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.dont_write_bytecode = True
from PySide6 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(os.path.dirname(HERE), d) for d in ('modelKit', 'panelGen')]
jobs = {}


def script_job(**k):                         # Maya only sends events with its own window open
    if 'event' in k:
        jobs[len(jobs) + 1] = k['event']
        return len(jobs)
    if 'exists' in k:
        return k['exists'] in jobs
    jobs.pop(k['kill'], None)


cmds.scriptJob = script_job
import frameGen_api as api
import frameGen_core as core
import frameGen_ui
import panelGen_api
import panelGen_core

results = []


def check(name, ok, note=''):
    results.append(bool(ok))
    print('%s  %s  %s' % ('PASS' if ok else 'FAIL', name, note))


def shed(faces):
    made = [cmds.polyCreateFacet(p=[tuple(map(float, q)) for q in f], ch=False)[0] for f in faces]
    node = cmds.polyUnite(made, ch=False, name='shed')[0]
    cmds.polyMergeVertex(node, d=0.001, ch=False)
    return cmds.ls(node, long=True)[0]


def prism(prof, length, parts=1):
    """A profile (x, y), going round from bottom left, stretched along z with both ends shut."""
    z, out = np.linspace(0, length, parts + 1), []
    for a, b in zip(prof, prof[1:] + prof[:1]):
        out += [[(*a, p), (*a, q), (*b, q), (*b, p)] for p, q in zip(z, z[1:])]
    return out + [[(*q, length) for q in prof][::-1], [(*q, 0) for q in prof]]


def slab(w, h, d, *at, name='door'):
    node = cmds.polyCube(w=w, h=h, d=d, name=name)[0]
    cmds.move(*at, node)
    return node


GABLE = [(-600, 0), (-600, 450), (0, 760), (600, 450), (600, 0)]


def buildings():
    a = np.linspace(math.pi, 0, 9)[1:-1]
    e = [(-600, 450, 0), (600, 450, 0), (600, 450, 2400), (-600, 450, 2400)]
    r = [(0, 800, 600), (0, 800, 1800)]
    b = [(x, 0, z) for x, _, z in e]
    hip = [[e[1], e[0], r[0]], [r[0], r[1], e[2], e[1]], [r[1], e[3], e[2]], [r[1], r[0], e[0], e[3]]] + \
        [[e[i], e[(i + 1) % 4], b[(i + 1) % 4], b[i]] for i in range(4)]
    return {
        'gable': (prism(GABLE, 2400, 3), [(400, 350, 10, 0, 175, 2400), (10, 320, 350, 600, 160, 1075)]),
        'single slope': (prism([(-400, 0), (-400, 350), (400, 520), (400, 0)], 1500), []),
        'flat': (prism([(-500, 0), (-500, 400), (500, 400), (500, 0)], 1500), [(10, 300, 300, -500, 150, 750)]),
        'arched': (prism([(-700, 0), (-700, 300)] + [(700 * math.cos(x), 300 + 420 * math.sin(x)) for x in a] + [(700, 300), (700, 0)], 2000), []),
        'hipped': (hip, [])}


def edge_points(m):
    start = np.cumsum(m.counts) - m.counts
    after = np.arange(len(m.conn)) + 1
    after[start + m.counts - 1] = start
    a, b = m.verts[m.conn], m.verts[m.conn[after]]
    return (a + (b - a) * np.linspace(0, 1, 12)[:, None, None]).reshape(-1, 3)


def test_shapes():
    """Every style on every shape: whole, inside the walls, off the ground, and clear of openings."""
    for name, (faces, doors) in buildings().items():
        cmds.file(new=True, force=True)
        node = shed(faces)
        surface, roles, clouds = api.read(api.pick([node] + [slab(*d) for d in doors]))
        check('%s: doors found' % name, len(clouds) == len(doors))
        for style in core.STYLE_ORDER:
            bad, n = [], 0
            for extra in (dict(), dict(roofType='truss'), dict(roofType='rafter', window='all'), dict(detail=2, heft=1.8, brace='all'),
                          dict(heft=0.5, middle=1), dict(wear=1.0, messy=1.0), dict(seen='both'), dict(seen='outside')):
                p = api.clean(dict(extra, style=style))
                try:
                    b = core._Build(p, surface, roles, clouds)
                    parts, info = b.run()
                except Exception as e:
                    bad.append('%s: %r' % (extra, e))
                    continue
                n += 1
                if info['frames'] != len(b.frames) or not {'posts', 'rafters', 'purlins', 'girts', 'footings'} <= set(parts):
                    bad.append('%s: gaps' % extra)
                for part, m in parts.items():
                    if not np.isfinite(m.verts).all():
                        bad.append('%s: broken %s' % (extra, part))
                    if part == 'footings':
                        continue
                    if p['seen'] == 'inside' and max(((m.verts - r.at) @ r.n).max() for r in b.roof + b.walls) > 0.3:
                        bad.append('%s: %s pokes out' % (extra, part))
                    if m.verts[:, 1].min() < -0.3:
                        bad.append('%s: %s below the floor' % (extra, part))
                    x = edge_points(m)
                    for r, h, q in b.doors + ([] if part in ('windowFrames', 'glass', 'braces') else b.made):
                        u = x @ h
                        if ((u > q[0] + .5) & (u < q[1] - .5) & (x[:, 1] > q[2] + .5) & (x[:, 1] < q[3] - .5) & (np.abs((x - r.at) @ r.n) < 60)).any():
                            bad.append('%s: %s in an opening' % (extra, part))
            check('%s, %s' % (name, style), not bad, '%d builds %s' % (n, bad[:3]))


def test_scene():
    cmds.file(new=True, force=True)
    faces = prism(GABLE, 2400, 3)
    node = shed(faces)
    door, small = slab(400, 350, 10, 0, 175, 2400), slab(10, 120, 160, -600, 260, 1200, name='glass')
    before = set(cmds.ls(dag=True))
    cmds.select(node, door, small)
    grp, info = api.create(bay=500)
    check('shed, door and window told apart', info['doors'] == 1 and info['windows'] == 1, api.describe(api.settings(grp), info))
    check('shed hidden, door still showing', not cmds.getAttr(node + '.visibility') and cmds.getAttr(door + '.visibility'))
    grp, info = api.rebuild(grp, style='timber', shell='show')
    check('restyled and renamed', grp.endswith('timberFrame_GRP') and cmds.getAttr(node + '.visibility'), grp)
    cmds.undo()
    check('undo the change', api.settings(cmds.ls('steelFrame_GRP', long=True)[0])['style'] == 'steel' and not cmds.getAttr(node + '.visibility'))
    cmds.undo()
    check('undo the lot', set(cmds.ls(dag=True)) == before and cmds.getAttr(node + '.visibility'))
    # metres, moved, turned, mirrored and inside out all give the same building
    grp, want = api.create([node, door])
    size = np.ptp(np.array(cmds.exactWorldBoundingBox(grp)).reshape(2, 3), axis=0)
    cmds.delete(grp)
    cmds.setAttr(node + '.visibility', True)
    both = cmds.group(node, door)
    cmds.xform(both, scale=(0.01, 0.01, -0.01), rotation=(0, 30, 0), translation=(40, 2, -9))
    kids = cmds.listRelatives(both, children=True, fullPath=True)
    src = api.pick(kids)
    scale = api.suggest_scale(src)
    grp, info = api.create(src, scale=scale)
    check('in metres, turned and mirrored', scale == 0.01 and all(info[k] == want[k] for k in ('frames', 'doors', 'beams')), '%s %s' % (scale, info))
    cmds.delete(grp)
    cmds.xform(both, scale=(1, 1, 1), rotation=(0, 0, 0), translation=(0, 0, 0))
    cmds.polyNormal(kids[0], normalMode=0, ch=False)
    grp, info = api.create(kids)
    now = np.ptp(np.array(cmds.exactWorldBoundingBox(grp)).reshape(2, 3), axis=0)
    check('inside-out normals', info['beams'] == want['beams'] and np.allclose(now, size, atol=1), str(now - size))
    # saying which faces are which
    src = api.with_role(api.source(grp), 'skip', [kids[0] + '.f[%d]' % k for k in range(cmds.polyEvaluate(kids[0], face=True))])
    try:
        api.rebuild(grp, src)
        check('nothing left to frame is explained', False)
    except core.FrameGenError as e:
        check('nothing left to frame is explained', 'no walls or roof' in str(e), str(e))
    # follows the building
    was = cmds.exactWorldBoundingBox(grp)
    cmds.move(0, 100, 0, both, relative=True)
    grp, _ = api.rebuild(grp)
    check('follows the building when it moves', abs(cmds.exactWorldBoundingBox(grp)[4] - was[4] - 100) < 0.1)
    # panelled buildings
    cmds.file(new=True, force=True)
    node = shed(faces)
    pan, _ = panelGen_api.create([node], style='iron')
    grp, info = api.create([pan])
    check('works on a panelled shed', info['frames'] > 2 and api.source(grp)['shell'][0][0] == cmds.ls(node, uuid=True)[0])
    api.rebuild(grp, shell='show')
    check('and leaves what Panels hid alone', not cmds.getAttr(node + '.visibility'))
    try:
        api.create([grp])
        check('refuses its own frames', False)
    except core.FrameGenError:
        check('refuses its own frames', True)
    grp, info = api.create([node], separate=True, plates=False, purlins=False)
    kids = cmds.listRelatives(api.children(grp)['posts'], children=True)
    check('separate beams', len(kids) > 8, '%d posts' % len(kids))


def test_wear_and_uvs():
    cmds.file(new=True, force=True)
    s = api.read(api.pick([shed(prism(GABLE, 1800))]))
    new, _ = core.build(api.clean(dict()), *s)
    worn, _ = core.build(api.clean(dict(wear=1.0)), *s)
    check('wear bends rails, and moves nothing else', np.allclose(new['posts'].verts, worn['posts'].verts) and
          np.allclose(new['rafters'].verts, worn['rafters'].verts) and worn['purlins'].piece.max() == new['purlins'].piece.max() and
          len(worn['purlins'].verts) > len(new['purlins'].verts))
    for style in core.STYLE_ORDER:
        parts, _ = core.build(api.clean(dict(style=style, window='sides', detail=0)), *s)
        m = panelGen_core.join(list(parts.values()))
        # every UV shell keeps to its own box, and no face in it is flipped or squashed
        start = np.cumsum(m.counts) - m.counts
        shell = core.components(len(m.uvs), m.uv_conn, np.repeat(m.uv_conn[start], m.counts))
        n = shell.max() + 1
        lo, hi = np.full((n, 2), np.inf), np.full((n, 2), -np.inf)
        np.minimum.at(lo, shell, m.uvs)
        np.maximum.at(hi, shell, m.uvs)
        order = np.argsort(lo[:, 1])
        lo, hi = lo[order], hi[order]
        hits = 0
        for i in range(n):
            j = slice(i + 1, np.searchsorted(lo[:, 1], hi[i, 1] - 1e-7))
            hits += int(((lo[j, 0] < hi[i, 0] - 1e-7) & (hi[j, 0] > lo[i, 0] + 1e-7)).sum())
        after = np.arange(len(m.uv_conn)) + 1
        after[start + m.counts - 1] = start
        area = np.add.reduceat(core.cross2(m.uvs[m.uv_conn], m.uvs[m.uv_conn[after]]), start)
        check('%s: UVs never overlap' % style, not hits and (area > -1e-12).all(), '%d shells, %d overlap, %d flipped' % (n, hits, (area < -1e-12).sum()))


def fire(event):
    for name, job in list(jobs.values()):
        if name == event:
            job()


def select(*nodes):
    cmds.select(*nodes) if nodes else cmds.select(clear=True)
    fire('SelectionChanged')


def wait(seconds=1.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_window():
    cmds.file(new=True, force=True)
    one, two = shed(prism(GABLE, 2400)), shed(prism(GABLE, 1200))
    cmds.move(3000, 0, 0, two)
    door, late = slab(400, 350, 10, 0, 175, 2400), slab(10, 300, 200, 600, 150, 700, name='late')
    win = frameGen_ui.show()
    select(one, door)
    win._create()
    a = win._target
    get = lambda u: api.settings(cmds.ls(u, long=True)[0])
    check('window: makes one', a and get(a)['scale'] == 1.0, win.status.text())
    win.w['style'].setValue('timber')
    wait()
    check('window: style sets the sliders too', get(a)['style'] == 'timber' and get(a)['bay'] == 360 and win.w['bay'].value() == 360)
    select(late)
    win.openings_button.click()
    check('window: add a door later', win._target == a and len(api.source(cmds.ls(a, long=True)[0])['openings']) == 2, win.status.text())
    select(two)
    check('window: another building lets go of the first', win._target is None, win.status.text())
    win.w['style'].setValue('iron')
    win._create()
    b = win._target
    check('window: both there', a != b and get(a)['style'] == 'timber' and get(b)['style'] == 'iron' and win.target_box.count() == 3)
    select(cmds.ls(a, long=True)[0])
    check('window: clicking the first loads it', win._target == a and win.w['style'].value() == 'timber')
    select(two)
    check('window: clicking the second shed finds its frame', win._target == b)
    select(two + '.f[1]')
    was = win.status.text()
    win.role_buttons['skip'].click()
    roles = api.source(cmds.ls(b, long=True)[0])['roles']
    check('window: say what a face is', list(roles.values()) == [{'1': 'skip'}], win.status.text())
    small = shed([[(x * 0.01, y * 0.01, z * 0.01) for x, y, z in f] for f in prism(GABLE, 2400)])
    select(small)
    win._create()
    check('window: each building gets its own scale', win.w['scale'].value() == 0.01, win.status.text())
    select()
    cmds.select(clear=True)
    win.close()
    check('window: closing stops watching', not jobs)


for test in (test_shapes, test_scene, test_wear_and_uvs, test_window):
    if sys.argv[1:] and test.__name__ not in sys.argv[1:]:
        continue
    try:
        test()
    except Exception:
        check(test.__name__ + ' ran', False, traceback.format_exc())
print('%d/%d passed' % (sum(results), len(results)))
sys.stdout.flush()
os._exit(0 if all(results) else 1)
