"""Headless checks of the ladder, stair and scaffold tool. Run with: mayapy test_accessGen_mayapy.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'modelKit')]
from kitTesting import check, cmds, facets, jobs, np, open_edges, run, select, uprights, uv_trouble, volume, wait
import accessGen_api as api
import accessGen_core as core
import accessGen_ui
import frameGen_api
import panelGen_api
from modelKit_plan import Plan

ELL = [(0, 0), (0, 900), (400, 900), (400, 400), (1000, 400), (1000, 0)]


def gable():
    g = [(-400, 0), (-400, 350), (0, 560), (400, 350), (400, 0)]
    out = [[(*a, 0), (*a, 1200), (*b, 1200), (*b, 0)] for a, b in zip(g, g[1:] + g[:1])]
    return facets(out + [[(*q, 1200) for q in g][::-1], [(*q, 0) for q in g]], 'shed')


def things():
    tank = cmds.polyCylinder(r=300, h=700, sx=40, name='tank')[0]
    cmds.move(0, 350, 0, tank)
    turned = uprights(ELL, 420, 'ell')
    cmds.rotate(0, 27, 0, turned)
    return {'shed': gable(), 'tank': cmds.ls(tank, long=True)[0], 'L-shape, turned': turned,
            'box': cmds.ls(cmds.polyCube(w=500, h=300, d=200, name='box')[0], long=True)[0]}


def inside(plan, v, near=2):
    """How many points are inside the object, allowing for the grid the outline is read on."""
    c = ((np.stack([v @ plan.A, v @ plan.B], 1) - plan.lo) / plan.cell).astype(int)
    ok = ((c >= 2) & (c < np.array(plan.shape) - 2)).all(1)
    c, v = c[ok], v[ok]
    low = np.min([plan.high[np.clip(c[:, 0] + i, 0, plan.shape[0] - 1), np.clip(c[:, 1] + j, 0, plan.shape[1] - 1)] for i in (-near, 0, near) for j in (-near, 0, near)], axis=0)
    return int(((v[:, 1] < low - 3) & (v[:, 1] > plan.base + 1)).sum())


SETS = dict(
    ladder=[dict(), dict(ladder='lean'), dict(ladder='ship'), dict(cage='always', ladderWidth=60, detail=2), dict(fit=False, height=220, over=False),
            dict(position=3, heft=1.8), dict(ladder='ship', rails='none', flip=True),
            dict(wear=1), dict(wear=1, ladder='lean', seed=5)],
    stairs=[dict(stairs=s, **o) for s in core.STAIRS for o in (dict(), dict(flip=True, position=10, flight=8), dict(closed=True, rails='one', stairWidth=140, detail=2), dict(wear=1, seed=3))],
    scaffold=[dict(), dict(access='stairs', position=20), dict(access='none', decked='top', brace='every'), dict(wear=1, messy=1, missing=30, netting=True),
              dict(follow=False, heft=1.5), dict(levels=2, guards=False, couplers=False, wallGap=60, detail=0),
              dict(grown=1, wear=1), dict(grown=1, seed=7, wear=1, deckWidth=160, lift=260, bay=300), dict(grown=0.4, seed=3, access='ladder', piped=False, detail=2),
              dict(grown=0.7, seed=4, decked='top', access='stairs', brace='every', bay=120)])


def test_shapes():
    """Every kind and style against every shape: whole, above ground, and not through the object."""
    made = {name: api.read(api.pick([node])) for name, node in things().items()}
    for name, (surface, _, _) in made.items():
        plan = Plan(surface, 1.0)
        for kind, sets in SETS.items():
            bad, n = [], 0
            for style in core.STYLE_ORDER:
                for extra in sets:
                    p = api.clean(dict(extra, style=style, kind=kind))
                    tag = '%s %s' % (style, extra)
                    try:
                        parts, info = core.build(p, surface)
                    except Exception as e:
                        bad.append('%s: %r' % (tag, e))
                        continue
                    n += 1
                    for part, m in parts.items():
                        if not np.isfinite(m.verts).all():
                            bad.append('%s: broken %s' % (tag, part))
                        elif m.verts[:, 1].min() < plan.base - 0.6:
                            bad.append('%s: %s %.1f below ground' % (tag, part, plan.base - m.verts[:, 1].min()))
                        deep = int(8 / plan.cell) + 3 if part.startswith('pipes') or part == 'flanges' else 2  # pipes go into it
                        if part not in ('ties', 'brackets', 'fixings') and inside(plan, m.verts, deep):
                            bad.append('%s: %s inside the object (%d)' % (tag, part, inside(plan, m.verts, deep)))
                        if part not in ('netting', 'fixings') and (open_edges(m) or volume(m) <= 0):
                            bad.append('%s: %s not solid (%d, %.0f)' % (tag, part, open_edges(m), volume(m)))
            check('%s, %s' % (name, kind), not bad, '%d builds, %d bad %s' % (n, len(bad), bad[:6]))


def test_sense():
    """Heights and counts are what was asked for."""
    cmds.file(new=True, force=True)
    box = cmds.polyCube(w=500, h=600, d=300)[0]
    cmds.move(0, 300, 0, box)
    s = api.read(api.pick([box]))
    parts, info = core.build(api.clean(dict(kind='ladder', wear=0)), *s)
    check('ladder reaches the top', info['height'] == 600 and info['rungs'] == 20, info)
    top = parts['rungs'].verts[:, 1].max()
    check('top rung is level with the roof', abs(top - 601) < 1.5, top)
    for shape in core.STAIRS:
        parts, info = core.build(api.clean(dict(kind='stairs', stairs=shape, wear=0)), *s)
        top = parts['decks'].verts[:, 1].max()
        check('%s stairs land on the roof line' % shape, abs(top - 600) < 1 and info['steps'] == 33, '%s %s' % (top, info['steps']))
    parts, info = core.build(api.clean(dict(kind='scaffold', style='building')), *s)
    check('scaffold is high enough to work on the top', 600 - 200 <= info['height'] <= 600, info)
    for kind in core.KINDS:
        new, some, more = [core.build(api.clean(dict(kind=kind, style='refinery', grown=0, wear=q)), *s)[0] for q in (0, 0.5, 1)]
        far = [max(np.abs(m.verts - new['rungs' if 'rungs' in new else 'treads'].verts).max() for m in [q['rungs' if 'rungs' in q else 'treads']]) for q in (some, more)]
        check('wear bends the %s, more and more' % kind, 1 < far[0] < far[1] < 40, np.round(far, 1))
        check('and loses nothing', all(some[q].piece.max() == new[q].piece.max() for q in new))
    top = core.build(api.clean(dict(kind='stairs', wear=1)), *s)[0]['decks'].verts
    edge = top[(np.abs(top[:, 2]) < 162) & (top[:, 1] > 590)]
    check('worn stairs still meet the roof', len(edge) and abs(edge[:, 1].max() - 600) < 5, edge[:, 1].max() if len(edge) else None)
    for style in core.STYLE_ORDER:
        for kind in core.KINDS:
            parts, _ = core.build(api.clean(dict(kind=kind, style=style, detail=0)), *s)
            got = uv_trouble(list(parts.values()))
            if got[1] or got[2]:
                check('UVs %s %s' % (style, kind), False, got)
    check('UVs never overlap', True)
    plain = core.build(api.clean(dict(kind='scaffold', style='refinery', grown=0)), *s)[0]
    check('nothing is added when it is as built', not set(plain) & set(api.GROWN) - {'flanges'}, sorted(plain))
    one, two, again = [core.build(api.clean(dict(kind='scaffold', style='refinery', seed=q)), *s)[0] for q in (0, 1, 0)]
    check('the refinery has grown', {'additions', 'pipes'} <= set(one), sorted(one))
    check('each seed is another history', len(one['additions'].verts) != len(two['additions'].verts) and np.array_equal(one['additions'].verts, again['additions'].verts))
    dry = core.build(api.clean(dict(kind='scaffold', style='refinery', grown=1, piped=False)), *s)[0]
    check('pipes can be left out', 'additions' in dry and not {'pipes', 'pipesB', 'pipesC'} & {q for q in dry if len(dry[q].verts)}, sorted(dry))


def test_scene():
    cmds.file(new=True, force=True)
    box = cmds.ls(cmds.polyCube(w=700, h=500, d=400, name='block')[0], long=True)[0]
    cmds.move(0, 250, 0, box)
    before = set(cmds.ls(dag=True))
    cmds.select(box)
    grp, info = api.create()
    check('made, named, object untouched', grp.endswith('refineryLadder_GRP') and cmds.getAttr(box + '.visibility'), api.describe(api.settings(grp), info))
    grp, info = api.rebuild(grp, kind='scaffold', style='scifi')
    check('turned into scaffolding', grp.endswith('scifiScaffold_GRP') and info['bays'] > 6 and 'rungs' not in api.children(grp), api.describe(api.settings(grp), info))
    check('lights glow', cmds.getAttr('accessGen_lights_MAT.emission') > 0)
    cmds.undo()
    check('undo the change', cmds.objExists('refineryLadder_GRP'))
    cmds.undo()
    check('undo the lot', set(cmds.ls(dag=True)) == before)
    # only some walls: which face points along +z?
    front = next(f for f in cmds.ls(box + '.f[*]', flatten=True, long=True) if float(cmds.polyInfo(f, faceNormals=True)[0].split()[-1]) > 0.9)
    grp, info = api.create([front], kind='scaffold', style='building', wear=0)
    b = cmds.exactWorldBoundingBox(grp)
    check('only along the picked wall', b[2] > 199 and info['bays'] == 3, '%s %s' % (np.round(b), info['bays']))
    grp, info = api.create([front], kind='ladder', position=0)
    b = cmds.exactWorldBoundingBox(api.children(grp)['rungs'])
    check('ladder kept to the picked wall', b[2] > 200 and b[0] > -360 and b[3] < 360, np.round(b))
    try:
        api.create([box + '.f[1]'] if False else [next(f for f in cmds.ls(box + '.f[*]', flatten=True, long=True) if float(cmds.polyInfo(f, faceNormals=True)[0].split()[-2]) > 0.9)], kind='scaffold')
        check('a roof face is explained', False)
    except core.AccessGenError as e:
        check('a roof face is explained', 'outside' in str(e), e)
    # two points
    a, b_ = cmds.spaceLocator(name='foot')[0], cmds.spaceLocator(name='head')[0]
    cmds.move(1000, 0, 0, a)
    cmds.move(1000, 300, 450, b_)
    grp, info = api.create([a, b_], kind='stairs', wear=0)
    box_ = cmds.exactWorldBoundingBox(api.children(grp)['treads'])
    check('stairs between two locators', info['steps'] == 17 and abs(box_[2]) < 4 and 400 < box_[5] < 456 and abs((box_[0] + box_[3]) / 2 - 1000) < 2, np.round(box_))
    grp, info = api.create([a, b_], kind='ladder')
    box_ = cmds.exactWorldBoundingBox(api.children(grp)['rails'])
    check('a ladder between them leans', box_[2] < 12 and box_[5] > 440 and info['height'] == 300, np.round(box_))
    cmds.move(0, 100, 0, b_, relative=True)
    grp, info = api.rebuild(grp)
    check('and follows when one moves', info['height'] == 400)
    grp, info = api.create([box + '.vtx[0]', box + '.vtx[2]'], kind='ladder')
    check('two points on a mesh', info['height'] == 500)
    # nothing at all
    grp, info = api.create([], kind='stairs', stairs='spiral', height=500)
    check('stands on its own', info['height'] == 500, api.describe_source(api.source(grp)))
    cmds.move(50, 0, 0, grp)
    grp, _ = api.rebuild(grp, style='iron')
    check('and stays where it was moved', cmds.getAttr(grp + '.translateX') == 50 and cmds.exactWorldBoundingBox(api.children(grp)['posts'])[0] > 30)
    for items, kind, word in (([], 'scaffold', 'Select the object'), ([grp], 'ladder', 'already made')):
        try:
            api.create(items, kind=kind)
            check('explains: ' + word, False)
        except core.PanelGenError as e:
            check('explains: ' + word, word in str(e), e)
    # works on the other tools' results, in metres, mirrored
    pan, _ = panelGen_api.create([box], style='iron')
    grp, info = api.create([pan], kind='scaffold')
    check('against panelling', info['bays'] > 6 and api.source(grp)['items'][0][1] == 'block')
    house = gable()
    frame, _ = frameGen_api.create([house])
    grp, info = api.create([frame], kind='stairs')
    check('against a framed building', info['height'] >= 350, info['height'])
    cmds.xform(box, scale=(0.01, 0.01, -0.01), translation=(0, 2.5, 0))
    src = api.pick([box])
    grp, info = api.create(src, kind='scaffold', scale=api.suggest_scale(src))
    check('in metres', api.suggest_scale(src) == 0.01 and info['bays'] > 6 and cmds.exactWorldBoundingBox(grp)[4] < 14, info)
    grp, info = api.create([box], scale=0.01, separate=True)
    check('separate pieces', len(cmds.listRelatives(api.children(grp)['rungs'], children=True)) == info['rungs'])


def test_window():
    cmds.file(new=True, force=True)
    one, two = cmds.polyCube(w=500, h=400, d=300, name='one')[0], cmds.polyCube(w=5, h=4, d=3, name='two')[0]
    cmds.move(0, 200, 0, one)
    cmds.move(900, 2, 0, two)
    win = accessGen_ui.show()
    get = lambda u: api.settings(cmds.ls(u, long=True)[0])
    select(one)
    win._create()
    a = win._target
    check('window: makes a ladder', a and get(a)['kind'] == 'ladder' and get(a)['scale'] == 1.0, win.status.text())
    win.w['position'].setValue(20.0)
    wait()
    check('window: slides live', get(a)['position'] == 20.0)
    win._create()
    b = win._target
    check('window: create again adds another', a != b and len(api.all_groups()) == 2)
    win.w['kind'].setValue('scaffold')
    wait()
    check('window: becomes scaffolding, tabs follow', get(b)['kind'] == 'scaffold' and win.tabs.isTabVisible(win.scaffold_tab) and not win.tabs.isTabVisible(win.ladder_tab), win.status.text())
    select(two)
    check('window: another object starts a new one', win._target is None, win.status.text())
    win._create()
    c = win._target
    check('window: with its own scale', get(c)['scale'] == 0.01, win.status.text())
    select(cmds.ls(a, long=True)[0])
    check('window: back to the first', win._target == a and win.w['kind'].value() == 'ladder' and win.w['scale'].value() == 1.0)
    select()
    win._release('')
    win.w['kind'].setValue('stairs')
    win._create()
    check('window: nothing selected stands alone', win._target and not api.source(cmds.ls(win._target, long=True)[0])['items'], win.status.text())
    cmds.select(clear=True)
    win.close()
    check('window: closing stops watching', not jobs)


run(test_shapes, test_sense, test_scene, test_window)
