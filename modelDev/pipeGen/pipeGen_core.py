"""pipeGen_core -- pipes and air conditioning ducts over a surface.

Plain numpy, no Maya. build(params, surface, holes, curves) gives ({part: Mesh}, info).

The surface is laid out flat, clear ways are found across it, and each way carries
a few pipes side by side. Everything on them (joints, clamps, valves, vents) is
placed on the straight parts between bends, in slots so nothing lands on anything.

holes are point clouds of things to go round, such as doors and windows. curves are
rows of points drawn on the surface for pipes to follow.
"""
import math

import numpy as np

from modelKit_beams import Kit, UP, rect_section, round_section, rounded
from panelGen_core import UV_MODES
from panelGen_surface import PanelGenError, cross2, split, unit
from pipeGen_route import Router, domains


class PipeGenError(PanelGenError):
    """Something to tell the user, in plain words."""


# size: across, in cm. bend: middle-line radius over size. joint, support: spacing in cm
STYLES = {
    'industrial': dict(label='Oil refinery: flanged steel', size=12.0, vary=0.4, gap=0.9, standoff=9.0, bend=1.5, runs=4, lanes=3, joint=300, support=200, valves=45, vents=0, branches=30),
    'iron': dict(label='Industrial revolution: cast iron', size=14.0, vary=0.5, gap=0.8, standoff=7.0, bend=1.3, runs=3, lanes=2, joint=180, support=240, valves=40, vents=0, branches=30),
    'plumbing': dict(label='Plumbing: copper', size=2.8, vary=0.4, gap=1.3, standoff=2.5, bend=1.6, runs=4, lanes=3, joint=250, support=90, valves=30, vents=0, branches=40),
    'conduit': dict(label='Electrical conduit', size=2.5, vary=0.2, gap=0.8, standoff=1.0, bend=4.0, runs=5, lanes=4, joint=200, support=80, valves=50, vents=0, branches=40),
    'duct': dict(label='Air con: square duct', size=45.0, vary=0.25, gap=0.35, standoff=10.0, bend=1.0, runs=2, lanes=1, joint=130, support=240, valves=0, vents=60, branches=40),
    'spiral': dict(label='Air con: round duct', size=40.0, vary=0.3, gap=0.4, standoff=12.0, bend=1.2, runs=2, lanes=1, joint=250, support=250, valves=0, vents=60, branches=40),
    'scifi': dict(label='Sci-fi', size=14.0, vary=0.7, gap=0.5, standoff=8.0, bend=1.2, runs=4, lanes=3, joint=110, support=160, valves=40, vents=0, branches=25),
}
STYLE_ORDER = ['industrial', 'iron', 'plumbing', 'conduit', 'duct', 'spiral', 'scifi']
STYLE_KEYS = ('size', 'vary', 'gap', 'standoff', 'bend', 'runs', 'lanes', 'joint', 'support', 'valves', 'vents', 'branches')
LAYOUTS = {'along': 'Along', 'up': 'Up and down', 'mixed': 'Both ways'}
WHERE = {'walls': 'Walls', 'top': 'Roofs and floors', 'under': 'Ceilings', 'all': 'Everywhere'}
ENDS = {'into': 'Turn into the surface', 'edge': 'Run to the edge', 'cap': 'Stop with a cap'}
AIR = ('duct', 'spiral')
SMALL = ('plumbing', 'conduit')

DEFAULTS = dict(
    {k: STYLES['industrial'][k] for k in STYLE_KEYS}, style='industrial', scale=1.0, where='walls', layout='along',
    reach=85.0, wander=0.35, layers=1, edge=12.0, ends='into', flat=0.6, unit=False,
    joints=True, supports=True, gauges=True, fixings=True, lights=True,
    wear=0.0, missing=0.0, seed=1, detail=1, uvMode='spread', separate=False)

MAX_PIECES = 30000


def style_settings(style):
    return {k: STYLES[style][k] for k in STYLE_KEYS}


def suggested_scale(surface):
    """1 for a real-size object, otherwise what its units seem to be."""
    size = float(np.ptp(surface.verts[np.unique(surface.tris)], axis=0).max())
    if size >= 60:
        return 1.0
    return 0.01 if size >= 0.8 else float('%.2g' % (size / 1000.0))


class _Lane(object):
    """One pipe of a run: how far to the side it goes, and its size."""

    def __init__(self, off, wide, deep, h):
        self.off, self.w, self.d, self.h = off, wide, deep, h


class _Run(object):
    """A way across one domain, and the pipes on it."""

    def __init__(self, dom, router, path, lanes, layer, half, bend, index):
        self.dom, self.router, self.path, self.lanes = dom, router, path, lanes
        self.layer, self.half, self.bend, self.index = layer, half, bend, index
        self.start = self.end = 'into'


class _Build(object):

    def __init__(self, params, surface, holes=(), curves=()):
        p = self.p = params
        self.k = p['scale']
        self.kit = Kit(self.k, p['detail'], p['seed'])
        self.style = p['style']
        self.n = (8, 12, 20)[p['detail']]
        self.steps = (3, 5, 9)[p['detail']]
        if self.style == 'spiral':
            self.steps = (3, 4, 6)[p['detail']]            # they really are made in segments
        self.holes, self.curves = holes, curves
        self.lost = self.valves = self.vents = self.length = 0
        patches = split(surface, 40.0)
        if not curves and p['where'] != 'all':
            want = {'walls': lambda y: abs(y) <= 0.5, 'top': lambda y: y > 0.5, 'under': lambda y: y < -0.5}[p['where']]
            some = [q for q in patches if want(q.mean[1]) or (q.kind == 'round' and p['where'] == 'walls')]
            if not some:
                raise PipeGenError('There are no %s there. Change Where, or pick some faces.' % {
                    'walls': 'walls', 'top': 'roofs or floors', 'under': 'ceilings'}[p['where']])
            patches = some
        self.doms = sorted(domains(patches, self.k), key=lambda d: -d.area)
        self.routers = {}
        self.runs, self.lines = [], []

    def router(self, dom):
        key = id(dom)
        if key not in self.routers:
            cell = max(0.35 * self.p['size'], 0.8) * self.k
            holes = []
            for cloud in self.holes:
                near = [dom.find(q) for q in cloud[np.linspace(0, len(cloud) - 1, min(len(cloud), 40)).astype(int)]]
                d = min(q[0] for q in near)
                if d < 40 * self.k:
                    uv = np.array([q[1:] for q in near if q[0] < d + 60 * self.k])
                    if np.ptp(uv, axis=0).max() > 2 * self.k:
                        holes.append((uv.min(0) - 4 * self.k, uv.max(0) + 4 * self.k))
            self.routers[key] = Router(dom, cell, self.p['edge'] * self.k, self.p['layers'], holes, pinch=min(1 / (1 + 0.6 * self.p['gap']) + 0.05, 0.9))
        return self.routers[key]

    # ── planning ─────────────────────────────────────────────────────────────

    def lanes(self, rng, count, layer):
        """Pipes side by side, sitting on the same supports."""
        p, k = self.p, self.k
        sizes = [p['size'] * k * max(1 + p['vary'] * rng.uniform(-0.7, 1.0), 0.25) for _ in range(count)]
        if self.style in SMALL and p['vary']:              # these come in sizes
            sizes = [p['size'] * k * [0.7, 1.0, 1.0, 1.4][int(rng.integers(0, 4))] if p['vary'] > 0.15 else q for q in sizes]
        gap = p['gap'] * p['size'] * k
        at, out = 0.0, []
        base = self.base(layer)
        for s in sizes:
            deep = s * p['flat'] if self.style == 'duct' else s
            out.append(_Lane(at + s / 2, s, deep, base + deep / 2))
            at += s + gap
        wide = at - gap
        for q in out:
            q.off -= wide / 2
        return out, wide / 2

    def base(self, layer):
        p = self.p
        tall = p['size'] * (1 + p['vary']) * (p['flat'] if self.style == 'duct' else 1)
        return (p['standoff'] + layer * (tall * 1.15 + p['standoff'] + 3)) * self.k

    def spare(self, lanes):
        """Room to leave beside a run, so fittings on it and the next one don't touch."""
        least = {'conduit': 2.0, 'scifi': 0.7, 'iron': 0.7, 'industrial': 0.65}.get(self.style, 0.0) if self.p['valves'] else 0.0
        return max(0.6 * self.p['gap'] * self.p['size'] * self.k, least * max(q.w for q in lanes))

    def plan(self):
        p, k = self.p, self.k
        if self.curves:
            return self.plan_curves()
        areas = np.array([d.area for d in self.doms])
        share = areas / areas.sum()
        use = [d for d, s in zip(self.doms, share) if s > 0.02][:40]
        weight = np.array([d.area for d in use])
        # big pieces of surface get more runs; every piece worth having gets at least one
        total = p['runs']
        want = np.maximum(np.round(total * weight / weight.max()), 1).astype(int)
        index = 0
        for dom, many in zip(use, want):
            router = self.router(dom)
            for i in range(many):
                index += 1
                rng = self.kit.dice(1, index)
                layer = i % p['layers']
                for count in range(p['lanes'], 0, -1):     # fewer side by side if it won't fit
                    lanes, half = self.lanes(self.kit.dice(2, index), count, layer)
                    bend = half + max(p['bend'] * p['size'] * k, 0.55 * max(q.w for q in lanes))
                    bend = max(bend, half + 0.1 * p['size'] * k)
                    leg = max(2.15 * bend, 2 * half + 0.5 * p['size'] * k)
                    axis = {'along': 0, 'up': 1, 'mixed': int(i % 2)}[p['layout']]
                    if not dom.wall and dom.size[1] > dom.size[0] * 1.2:      # a roof's long way
                        axis = 1 - axis
                    h = max(q.h + q.d / 2 for q in lanes)
                    for go in range(5):                    # a few tries, settling for shorter ones
                        reach = p['reach'] / 100 * (rng.uniform(0.6, 1) if p['wander'] else 1) * (1 - 0.15 * go)
                        path = router.way(rng, axis, half, leg, reach, p['wander'], layer, lambda a: bend + h * math.tan(abs(a)) + 1.2 * max(q.w for q in lanes))
                        if path is not None:
                            break
                    if path is not None:
                        break
                if path is None:
                    self.lost += 1
                    continue
                run = _Run(dom, router, path, lanes, layer, half, bend, index)
                for a, b in zip(path[:-1], path[1:]):
                    router.take(a, b, half + self.spare(lanes), [layer])
                self.finish(run, rng, axis)
                self.runs.append(run)
        if not self.runs:
            raise PipeGenError('These pipes are too big to fit there. Make Size smaller, or use fewer side by side.')

    def finish(self, run, rng, axis):
        """Decide what happens at each end, and make room for it."""
        p, k, path, dom, router = self.p, self.k, run.path, run.dom, run.router
        kinds = []
        for which in (0, 1):
            at, other = (path[0], path[1]) if which == 0 else (path[-1], path[-2])
            d = unit(at - other)
            kind = p['ends']
            # upright pipes on a wall stand on the floor
            if dom.wall and axis == 1 and d[1] < -0.9:
                kind = 'edge'
            if kind == 'edge':
                u = dom.hi if d.max() > 0.5 else dom.lo
                ax = int(np.argmax(np.abs(d)))
                far = at.copy()
                far[ax] = u[ax]
                probe = np.linspace(at, far, 24)
                ok = dom.inside(np.clip(probe - d * 1e-4, dom.lo, dom.hi))
                if not ok.all():
                    far = probe[max(int(np.argmin(ok)) - 1, 0)]
                gone = np.linalg.norm(far - at)
                if gone > 1e-6 and router.clear(at + d * (run.half + router.c), far, run.half, run.layer, margin=False):
                    if which == 0:
                        path[0] = far
                    else:
                        path[-1] = far
                elif gone > 1e-6:
                    kind = 'into'
            if kind == 'into' and run.layer:               # past the pipes underneath
                if not all(router.clear(at, at, run.half, q, margin=False) for q in range(run.layer)):
                    kind = 'cap'
                else:
                    router.take(at, at, run.half, range(run.layer))
            kinds.append(kind)
        run.start, run.end = kinds
        if p['unit'] and self.style in AIR and run.layer == 0:
            # it takes the place of the first part of the run
            d, side = unit(path[0] - path[1]), None
            side = np.array([-d[1], d[0]])
            wide, long_ = max(run.half * 1.25, 40 * k), max(run.half * 1.5, 45 * k)
            own = run.half + self.spare(run.lanes) + 2 * router.c
            a, b = path[0] - d * 0, path[0] - d * 2 * long_
            beside = [(a + side * x, b + side * x) for x in (-1, 1)]
            if np.linalg.norm(path[0] - path[1]) > 2 * long_ + run.bend * 1.2 and dom.inside(np.array([q + side * x * wide for q in (a, b) for x in (-1, 1)])).all() and \
                    (wide <= own or all(router.clear(q0 + side * x * (own + wide) / 2, q1 + side * x * (own + wide) / 2, 0.5 * min(wide - own, 2 * long_), 0, margin=False)
                                        for x, (q0, q1) in zip((-1, 1), [(a, b), (a, b)]))) and \
                    not any(min(a[0], b[0]) - wide < f[0] < max(a[0], b[0]) + wide for f in dom.folds):
                run.start = 'unit'
                run.box = (a - d * long_, d, wide, long_)
                path[0] = b
                router.take(a, b, wide, [0])

    def plan_curves(self):
        """One run along each drawn curve, on whichever surface is nearest."""
        p, k = self.p, self.k
        for c, pts in enumerate(self.curves):
            spots = []
            for q in pts:
                got = [dom.find(q) for dom in self.doms]
                i = int(np.argmin([g[0] for g in got]))
                spots.append((i, got[i][1:]))
            at = 0
            while at < len(spots):
                to = at
                while to < len(spots) and spots[to][0] == spots[at][0]:
                    to += 1
                dom = self.doms[spots[at][0]]
                uv = np.array([s[1] for s in spots[at:to]])
                whole = at == 0, to == len(spots)
                at = to
                if len(uv) < 2:
                    continue
                for ax, long_ in enumerate((dom.patches[0].period[0] if len(dom.patches) == 1 else dom.size[0] if dom.closed else 0,)):
                    if long_:                              # keep going the short way past the seam
                        uv[:, ax] = np.unwrap(uv[:, ax], period=long_)
                        uv[:, ax] -= max(min(uv[:, ax].min() - dom.lo[ax], 0), 0)
                uv = _simple(uv, 0.06 * p['size'] * k)
                _, half = self.lanes(self.kit.dice(2, c + 1), p['lanes'], 0)
                uv = _roomy(uv, 1.1 * half)
                long_ = np.linalg.norm(np.diff(uv, axis=0), axis=1).sum()
                if long_ < 2 * p['size'] * k:
                    continue
                lanes, half = self.lanes(self.kit.dice(2, c + 1), p['lanes'], 0)
                bend = half + max(p['bend'] * p['size'] * k, 0.55 * max(q.w for q in lanes))
                run = _Run(dom, self.router(dom), uv, lanes, 0, half, bend, c + 1)
                run.start = p['ends'] if whole[0] else 'cap'
                run.end = p['ends'] if whole[1] else 'cap'
                if run.start == 'edge':
                    run.start = 'cap'
                if run.end == 'edge':
                    run.end = 'cap'
                for a, b in zip(uv[:-1], uv[1:]):
                    run.router.take(a, b, half, [0])
                self.runs.append(run)
        if not self.runs:
            raise PipeGenError('That curve is too short, or not near the surface.')

    # ── pipes ────────────────────────────────────────────────────────────────

    def section(self, lane, grow=1.0, add=0.0):
        s, cut = self.style, 0.0
        if s == 'duct':
            return rect_section(lane.d * grow + 2 * add, lane.w * grow + 2 * add, 0.0)
        if s == 'scifi':
            r = lane.w / 2 * grow + add
            return round_section(r / math.cos(math.pi / 8), 8)
        return round_section(lane.w / 2 * grow + add, self.n)

    def corner(self, half_turn, lane):
        """Radius to go round a building's corner at, without clipping it."""
        want = max(self.p['bend'] * lane.d, 0.55 * lane.d)
        if half_turn is None:                              # an inside corner has room
            return want
        c = math.cos(half_turn)
        most = (lane.h / c - lane.d / 2 - 0.5 * self.k) / max(1 / c - 1, 1e-6)
        return max(min(want, most), 0.52 * lane.d)

    def pipe(self, run, lane):
        """One pipe from end to end."""
        dom, k = run.dom, self.k
        flat, sign = _beside(run.path, lane.off)
        radius = np.zeros(len(flat))
        radius[1:-1] = np.maximum(run.bend - sign * lane.off, 0.5 * lane.w + 0.02 * lane.w)
        uv, _ = rounded(np.column_stack([flat, np.zeros(len(flat))]), radius, self.steps)
        uv = uv[:, :2]
        if self.p['wear']:
            uv = self.knock(run, lane, uv)
        fine = (9.0, 6.0, 3.5)[self.p['detail']]
        pts, nor, r = dom.trace(uv, lane.h, fine, lambda a: self.corner(a, lane))
        pts, nor, r = list(pts), list(nor), list(r)
        dip = min(max(self.p['bend'] * lane.d, 0.55 * lane.d), 0.97 * lane.h)
        for which, kind in ((0, run.start), (-1, run.end)):
            if kind != 'into':
                continue
            p0, n0 = pts[which], nor[which]
            q = p0 - n0 * (lane.h + 0.3 * k)
            go = unit(pts[0] - pts[1]) if which == 0 else unit(pts[-1] - pts[-2])
            if which == 0:
                pts, nor, r = [q] + pts, [go] + nor, [0.0] + r
                r[1] = max(dip, 0.52 * lane.d)
                nor[1] = unit(n0 + go)
            else:
                pts, nor, r = pts + [q], nor + [go], r + [0.0]
                r[-2] = max(dip, 0.52 * lane.d)
                nor[-2] = unit(n0 + go)
        pts, nor, r = np.array(pts), np.array(nor), np.array(r)
        line, src = rounded(pts, r, self.steps)
        i = np.clip(src.astype(int), 0, len(pts) - 2)
        f = (src - i)[:, None]
        ups = nor[i] * (1 - f) + nor[i + 1] * f
        if self.style == 'duct':                           # round bends, the way out turns evenly with them
            t = np.gradient(line, axis=0)
            ups = ups - (ups * unit(t)).sum(1)[:, None] * unit(t)
        self.kit.sweep('pipes' if self.style not in AIR else 'ducts', self.section(lane), line, ups=ups)
        self.lines.append((run.index, line, lane))
        self.length += float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())
        for which, kind in ((0, run.start), (-1, run.end)):
            if kind == 'into':
                at = pts[which] + nor[which] * 0 + (pts[1] - pts[0] if which == 0 else pts[-2] - pts[-1]) / max(lane.h, 1e-9) * 0.3 * k
                out = unit(pts[1] - pts[0] if which == 0 else pts[-2] - pts[-1])
                self.wall_plate(lane, at, out, nor[which])
            elif kind in ('cap', 'edge'):
                go = unit(pts[0] - pts[1]) if which == 0 else unit(pts[-1] - pts[-2])
                self.cap(lane, pts[which], go, nor[which], kind)

    def knock(self, run, lane, uv):
        """Old pipes wander a little out of line between their clamps."""
        rng = self.kit.dice(6, run.index, int(abs(lane.off) * 1000 / self.k) % 9973)
        out = [uv[0]]
        for a, b in zip(uv[:-1], uv[1:]):
            long_ = np.linalg.norm(b - a)
            if long_ > 12 * lane.w:
                n = int(long_ // (6 * lane.w))
                side = np.array([-(b - a)[1], (b - a)[0]]) / long_
                for f in np.arange(1, n) / n:
                    at = a + (b - a) * f
                    if any(abs(at[0] - q[0]) < lane.h + 5 * lane.w for q in run.dom.folds):
                        continue                           # room to go round the building's corner
                    out.append(at + side * rng.uniform(-1, 1) * 0.09 * lane.w * self.p['wear'])
            out.append(b)
        return np.array(out)

    def straights(self, run):
        """The straight parts of a run's middle line: [(start, direction, length)]."""
        out = []
        path, dom = run.path, run.dom
        widest = max(run.lanes, key=lambda q: q.w)
        for i, (a, b) in enumerate(zip(path[:-1], path[1:])):
            long_ = np.linalg.norm(b - a)
            d = (b - a) / long_
            t0 = self.turn_back(run, i) if i else self.end_room(run, run.start, widest)
            t1 = long_ - (self.turn_back(run, i + 1) if i < len(path) - 2 else self.end_room(run, run.end, widest))
            spans = [(t0, t1)]
            for u, half, _ in dom.folds:                   # not across a corner of the building
                if abs(d[0]) > 1e-6:
                    t = (u - a[0]) / d[0]
                    far = max(q.h * abs(math.tan(half)) + self.corner(abs(half) if half > 0 else None, q) * math.tan(abs(half)) for q in run.lanes) + 0.2 * widest.w
                    new = []
                    for s0, s1 in spans:
                        if t + far <= s0 or t - far >= s1:
                            new.append((s0, s1))
                        else:
                            new += [(s0, t - far), (t + far, s1)]
                    spans = new
            out += [(a + d * s0, d, s1 - s0) for s0, s1 in spans if s1 - s0 > 0.6 * widest.w]
        return out

    def turn_back(self, run, i):
        """How far a bend reaches either side of its corner."""
        a, b, c = run.path[i - 1:i + 2]
        turn = math.acos(float(np.clip(unit(b - a) @ unit(c - b), -1, 1)))
        return min(run.bend * math.tan(turn / 2), 0.49 * min(np.linalg.norm(b - a), np.linalg.norm(c - b))) + 0.02 * self.k

    def end_room(self, run, kind, lane):
        if kind == 'into':
            return max(min(max(self.p['bend'], 0.55) * q.d, 0.97 * q.h) for q in run.lanes)
        return 0.1 * lane.w

    # ── what goes on them ────────────────────────────────────────────────────

    def stamp(self, draw, at, t, n):
        """draw's x goes along the pipe and y away from the surface."""
        self.kit.stamp(draw, at, t, n)

    def ring(self, kit, part, lane, grow, long_, at=0.0, add=0.0):
        """A collar round the pipe at the origin."""
        kit.beam(part, self.section(lane, grow, add), (at - long_ / 2, 0, 0), (at + long_ / 2, 0, 0), up=(0, 1, 0))

    def bolts(self, kit, lane, r, x, size, count):
        if not self.p['fixings'] or not self.p['detail']:
            return
        a = (np.arange(count) + 0.5) * 2 * math.pi / count
        pts = np.column_stack([np.full(count, x), np.cos(a) * r, np.sin(a) * r])
        kit.bolt('rivet' if self.style == 'iron' else 'hex', pts, (1 if x > 0 else -1, 0, 0), UP, size)

    def joint(self, kit, lane):
        """Where two lengths meet."""
        s, w, k = self.style, lane.w, self.k
        if s == 'industrial':
            t = max(0.09 * w, 0.5 * k)
            for x in (-1, 1):
                self.ring(kit, 'joints', lane, 1.6, t * 0.96, at=x * t * 0.55)
                self.ring(kit, 'joints', lane, 1.12, 0.25 * w, at=x * (t + 0.12 * w))
            for x in (-1, 1):
                self.bolts(kit, lane, 0.66 * w, x * t * 1.03, max(0.11 * w, 0.4 * k), 8 if w > 9 * k else 6)
        elif s == 'iron':
            self.ring(kit, 'joints', lane, 1.34, 0.42 * w)
            self.ring(kit, 'joints', lane, 1.5, 0.12 * w, at=0.2 * w)
            self.ring(kit, 'joints', lane, 1.18, 0.16 * w, at=-0.28 * w)
        elif s == 'plumbing':
            self.ring(kit, 'joints', lane, 1.2, 1.1 * w)
            self.ring(kit, 'joints', lane, 1.3, 0.14 * w, at=-0.5 * w)
            self.ring(kit, 'joints', lane, 1.3, 0.14 * w, at=0.5 * w)
        elif s == 'conduit':
            self.ring(kit, 'joints', lane, 1.22, 1.5 * w)
        elif s == 'duct':
            for x in (-1, 1):
                self.ring(kit, 'joints', lane, 1.0, 0.45 * k, at=x * 0.5 * k, add=2.0 * k)
            if self.p['detail'] and self.p['fixings']:
                for y in (-1, 1):
                    for z in (-1, 1):
                        c = np.array([(0, y * (lane.d / 2 + 0.6 * k), z * (lane.w / 2 + 0.6 * k))])
                        kit.beam('supports', rect_section(2.6 * k, 2.6 * k), c[0] - [1.3 * k, 0, 0], c[0] + [1.3 * k, 0, 0], up=(0, 1, 0))
        elif s == 'spiral':
            self.ring(kit, 'joints', lane, 1.025, 5 * k)
            for x in (-1, 1):
                self.ring(kit, 'joints', lane, 1.05, 0.8 * k, at=x * 2.4 * k)
        else:
            self.ring(kit, 'joints', lane, 1.22, 0.5 * w)
            self.ring(kit, 'joints', lane, 1.34, 0.16 * w)
            if self.p['lights']:
                self.ring(kit, 'lights', lane, 1.1, 0.08 * w, at=0.36 * w)

    def bend_end(self, kit, lane):
        """Either end of a bend."""
        s, w, k = self.style, lane.w, self.k
        if s == 'industrial':
            self.ring(kit, 'joints', lane, 1.045, 0.07 * w)
        elif s == 'scifi':
            self.ring(kit, 'joints', lane, 1.15, 0.3 * w)
        elif s == 'conduit':
            self.ring(kit, 'joints', lane, 1.22, 0.9 * w)
        else:
            self.joint(kit, lane)

    def wall_plate(self, lane, at, out, up):
        """Where a pipe goes into the surface."""
        s, w, k = self.style, lane.w, self.k
        up = unit(up - (up @ out) * out)

        def draw(kit):
            if s == 'duct':
                self.ring(kit, 'joints', lane, 1.0, 1.0 * k, at=0.4 * k, add=4 * k)
                return
            grow, t = {'industrial': (1.75, 0.1), 'iron': (1.8, 0.14), 'plumbing': (2.2, 0.12), 'conduit': (1.7, 0.2),
                       'spiral': (1.25, 0.02), 'scifi': (1.55, 0.22)}[s]
            t = max(t * w, 0.25 * k)
            if t < lane.h * 0.6:
                self.ring(kit, 'joints', lane, grow, t, at=t / 2 - 0.1 * k)
            if s in ('industrial', 'iron'):
                self.bolts(kit, lane, 0.72 * w, t - 0.1 * k, max(0.11 * w, 0.4 * k), 6)
            if s == 'scifi' and self.p['lights'] and t < lane.h * 0.5:
                self.ring(kit, 'lights', lane, 1.25, 0.06 * w, at=t + 0.02 * w)
        self.stamp(draw, at, out, up)

    def cap(self, lane, at, go, up, kind):
        """A blank end."""
        s, w, k = self.style, lane.w, self.k
        up = unit(up - (up @ go) * go)

        def draw(kit):
            if s == 'duct':
                self.ring(kit, 'joints', lane, 1.0, 0.8 * k, at=0, add=2.0 * k)
            elif s == 'industrial':
                t = max(0.1 * w, 0.5 * k)
                self.ring(kit, 'joints', lane, 1.6, t * 2, at=-0.9 * t)
                self.bolts(kit, lane, 0.66 * w, 0.1 * t, max(0.12 * w, 0.4 * k), 8)
            else:
                self.ring(kit, 'joints', lane, {'iron': 1.5, 'plumbing': 1.2, 'conduit': 1.2, 'spiral': 1.04}.get(s, 1.25), 0.25 * w, at=-0.1 * w)
        self.stamp(draw, at, go, up)

    def support(self, run, at, d, rng):
        """Hold a whole run up at one spot."""
        s, k, p, dom = self.style, self.k, self.p, run.dom
        side = np.array([-d[1], d[0]])
        base = self.base(run.layer)
        uv = np.array([at + side * q.off for q in run.lanes])
        _, t, n = dom.frame(uv, 0.0, d)
        if s in SMALL or s == 'scifi':                     # each on its own little stand
            for q, x, tt, nn in zip(run.lanes, uv, t, n):
                r = q.w / 2
                foot, _ = dom.lift([[x[0], x[1], 0]])

                def draw(kit, q=q, r=r):
                    if s == 'scifi':
                        kit.beam('supports', rect_section(0.5 * q.w, 1.1 * q.w, 0.1 * q.w), (0, 0, 0), (0, q.h - r * 0.8, 0), up=(1, 0, 0))
                        self.band(kit, q, q.h, 0.28 * q.w, 0.07 * q.w)
                        return
                    kit.beam('supports', rect_section(1.6 * q.w, 1.1 * q.w), (0, 0, 0), (0, 0.15 * q.w, 0), up=(0, 0, 1))
                    if q.h - r > 0.2 * q.w:
                        kit.beam('supports', round_section(0.22 * q.w, 6), (0, 0.1 * q.w, 0), (0, q.h - r, 0), up=(1, 0, 0))
                    self.band(kit, q, q.h, 0.5 * q.w, 0.08 * q.w)
                self.stamp(draw, foot, tt, nn)
            return
        a, b = run.lanes[0], run.lanes[-1]
        reach0, reach1 = a.off - a.w / 2 - min(0.35 * a.w, 7 * k) - 2 * k, b.off + b.w / 2 + min(0.35 * b.w, 7 * k) + 2 * k
        mid = at + side * (reach0 + reach1) / 2
        half = (reach1 - reach0) / 2
        foot, _ = dom.lift([[mid[0], mid[1], 0]])
        _, t, n = dom.frame([mid], 0.0, d)
        if dom.bends and half > 0.3 * dom.size.min():
            half = 0.5 * half
        deep = min(base * 0.7, (4.5 if s == 'iron' else 4.1) * k)
        wide = 4.1 * k if s != 'iron' else 6 * k
        hung = s in AIR and n[0][1] < -0.5                 # below a ceiling: a tray on rods
        top = max(q.h + q.d / 2 for q in run.lanes)
        below = [router_clear for router_clear in [run.router.clear(mid - side * half, mid + side * half, 2 * k, i, margin=False) for i in range(run.layer)]]
        if not all(below):
            return

        def draw(kit):
            zs = (-half, half)
            if hung:
                y = top + deep / 2
                kit.beam('supports', rect_section(deep, wide), (0, y, -half - 2 * k), (0, y, half + 2 * k), up=(0, 1, 0))
                for z in zs:
                    kit.beam('supports', round_section(0.6 * k, 6), (0, 0, z), (0, y + deep / 2 + 2.5 * k, z), up=(1, 0, 0))
                    kit.beam('supports', rect_section(5 * k, 5 * k), (0, 0, z), (0, 0.5 * k, z), up=(1, 0, 0))
                    kit.bolt('hex', (0, y + deep / 2, z), (0, 1, 0), (1, 0, 0), 2.2 * k)
                return
            y = base - deep / 2
            kit.beam('supports', rect_section(deep, wide, 0.3 * k if p['detail'] else 0), (0, y, -half), (0, y, half), up=(0, 1, 0))
            if base - deep > 1.0 * k:
                for z in zs:
                    z = z * (1 - 2.5 * k / half) if half > 5 * k else z * 0.7
                    kit.beam('supports', rect_section(wide * 0.9, deep), (0, 0, z), (0, base - deep, z), up=(1, 0, 0))
                    kit.beam('supports', rect_section(wide * 2.4, deep * 1.8), (0, 0, z), (0, 0.7 * k, z), up=(1, 0, 0))
                    if p['fixings']:
                        kit.bolt('rivet' if s == 'iron' else 'hex', [(x * wide * 0.85, 0.7 * k, z) for x in (-1, 1)], (0, 1, 0), (1, 0, 0), 1.8 * k)
        self.stamp(draw, foot, t, n)
        if hung:
            return
        for q, x, tt, nn in zip(run.lanes, uv, t if len(t) > 1 else np.repeat(t, len(uv), 0), n if len(n) > 1 else np.repeat(n, len(uv), 0)):
            if rng.random() < p['wear'] * 0.3 or rng.random() < p['missing'] / 100:
                continue
            foot, _ = dom.lift([[x[0], x[1], 0]])
            self.stamp(lambda kit, q=q: self.band(kit, q, q.h, max(0.16 * q.w, 2.0 * k) if s in AIR + ('iron',) else max(0.1 * q.w, 0.8 * k),
                                                  0.25 * k if s in AIR else 0.6 * k if s == 'iron' else max(0.08 * q.w, 0.6 * k), feet=True), foot, tt, nn)

    def band(self, kit, q, h, wide, thick, feet=False):
        """A strap over a pipe, its middle h off the surface."""
        r = q.w / 2 + thick / 2
        if self.style == 'duct':
            y = q.d / 2 + thick / 2
            pts = [(0, h - q.d / 2, -r), (0, h + y, -r), (0, h + y, r), (0, h - q.d / 2, r)]
        else:
            if self.style == 'scifi':
                r = r / math.cos(math.pi / 8)
            a = np.linspace(math.pi if feet else 1.45 * math.pi, 0 if feet else -0.45 * math.pi, (6, 10, 18)[self.p['detail']] + 1)
            pts = [(0, h + math.sin(x) * r, math.cos(x) * r) for x in a]
            if feet:
                pts = [(0, h - q.d / 2, -r)] + pts + [(0, h - q.d / 2, r)]
        sec = rect_section(thick, wide) if wide > 1.5 * thick else round_section(thick / 2, 6)
        c = np.array([0, h, 0])
        pts = np.array(pts, float)
        kit.sweep('clamps', sec, pts, ups=pts - c)
        if feet and self.p['fixings']:
            for z in (-1, 1):
                kit.beam('clamps', rect_section(0.5 * self.k, max(wide * 1.2, 1.6 * self.k)), (0, h - q.d / 2 + 0.25 * self.k, z * r), (0, h - q.d / 2 + 0.25 * self.k, z * (r + 2.4 * self.k)), up=(0, 1, 0))

    def wheel(self, kit, at, r, thick, spokes):
        """A hand wheel, facing along y."""
        a = np.linspace(0, 2 * math.pi, (10, 18, 32)[self.p['detail']] + 1)[:-1]
        ring = np.column_stack([np.cos(a) * r, np.full(len(a), at), np.sin(a) * r])
        kit.sweep('wheels', round_section(thick, (5, 6, 10)[self.p['detail']]), ring, closed=True)
        for i in range(spokes):
            b = 2 * math.pi * i / spokes
            kit.beam('wheels', round_section(thick * 0.7, 5), (0, at, 0), (math.cos(b) * r, at, math.sin(b) * r))
        kit.beam('wheels', round_section(thick * 2, 8), (0, at - thick * 1.4, 0), (0, at + thick * 1.8, 0), up=(1, 0, 0))

    def valve(self, kit, lane, gauge):
        """Something to turn, or a box."""
        s, w, k = self.style, lane.w, self.k
        if s in ('industrial', 'iron'):
            t = max(0.1 * w, 0.5 * k)
            # a body that swells in the middle
            xs = np.array([-0.95, -0.55, -0.35, 0.35, 0.55, 0.95]) * w
            rs = np.array([1.1, 1.15, 1.5, 1.5, 1.15, 1.1]) * w / 2
            for x0, x1, r0, r1 in zip(xs[:-1], xs[1:], rs[:-1], rs[1:]):
                self.cone(kit, 'valves', (x0, 0, 0), (x1, 0, 0), r0, r1)
            for x in (-1, 1):
                self.ring(kit, 'valves', lane, 1.65, t, at=x * 0.95 * w)
                self.ring(kit, 'joints', lane, 1.65, t, at=x * (0.95 * w + t * 1.04))
                self.bolts(kit, lane, 0.68 * w, x * (0.95 * w + t * 1.56), max(0.11 * w, 0.4 * k), 8 if w > 9 * k else 6)
            tall = (1.5 if s == 'industrial' else 1.7) * w
            self.cone(kit, 'valves', (0, 0.3 * w, 0), (0, 0.95 * w, 0), 0.45 * w, 0.32 * w)
            kit.beam('valves', round_section(0.5 * w, self.n), (0, 0.95 * w, 0), (0, 1.07 * w, 0), up=(1, 0, 0))
            kit.beam('joints', round_section(0.08 * w, 8), (0, 1.0 * w, 0), (0, tall + 0.25 * w, 0), up=(1, 0, 0))
            self.wheel(kit, tall, (0.62 if s == 'industrial' else 0.85) * w, 0.055 * w, 4 if s == 'industrial' else 6)
            if gauge:
                self.gauge(kit, lane, 1.9 * w)
        elif s == 'plumbing':
            self.ring(kit, 'valves', lane, 1.55, 2.0 * w)
            for x in (-1, 1):
                self.ring(kit, 'valves', lane, 1.75, 0.6 * w, at=x * 1.2 * w)
            kit.beam('valves', round_section(0.35 * w, 8), (0, 0.5 * w, 0), (0, 1.35 * w, 0), up=(1, 0, 0))
            lever = np.array([(-0.5 * w, 1.4 * w, 0), (0.8 * w, 1.4 * w, 0), (1.4 * w, 1.9 * w, 0), (4.2 * w, 1.9 * w, 0)])
            kit.sweep('wheels', rect_section(0.18 * w, 0.75 * w, 0.05 * w), lever, ups=(0, 1, 0.0))
        elif s == 'scifi':
            kit.beam('valves', rect_section(1.5 * w, 1.5 * w, 0.3 * w), (-1.1 * w, 0, 0), (1.1 * w, 0, 0), up=(0, 1, 0))
            for x in (-1, 1):
                kit.beam('joints', rect_section(1.7 * w, 1.7 * w, 0.36 * w), (x * 1.1 * w - 0.12 * w, 0, 0), (x * 1.1 * w + 0.12 * w, 0, 0), up=(0, 1, 0))
            kit.beam('joints', rect_section(0.9 * w, 1.0 * w, 0.1 * w), (0, 0.7 * w, 0), (0, 0.84 * w, 0), up=(1, 0, 0))
            if self.p['lights']:
                for x in (-0.25, 0, 0.25):
                    kit.beam('lights', rect_section(0.12 * w, 0.7 * w), (x * w, 0.8 * w, 0), (x * w, 0.87 * w, 0), up=(1, 0, 0))

    def junction(self, kit, run, w):
        """A box that all the conduits in a run go through."""
        k = self.k
        b, long_ = run.half + 0.8 * w, 2.4 * w
        hi = max(q.h + q.d / 2 for q in run.lanes) + 0.6 * w
        kit.beam('valves', rect_section(2 * long_, 2 * b, 0.15 * w), (0, 0.02 * k, 0), (0, hi, 0), up=(1, 0, 0))
        kit.beam('valves', rect_section(2 * long_ + 0.3 * w, 2 * b + 0.3 * w, 0.15 * w), (0, hi, 0), (0, hi + 0.2 * w, 0), up=(1, 0, 0))
        if self.p['fixings']:
            kit.bolt('hex', [(x * (long_ - 0.3 * w), hi + 0.2 * w, z * (b - 0.3 * w)) for x in (-1, 1) for z in (-1, 1)], (0, 1, 0), (1, 0, 0), 0.32 * w)

    def gauge(self, kit, lane, x):
        w = lane.w
        r = min(max(0.34 * w, 2.5 * self.k), 6 * self.k)
        y = 0.5 * w + 2.0 * r
        kit.beam('joints', round_section(0.16 * r, 8), (x, 0.45 * w, 0), (x, y - 0.5 * r, 0), up=(1, 0, 0))
        kit.beam('wheels', round_section(r, self.n + 4), (x, y - 0.5 * r, 0), (x, y, 0), up=(1, 0, 0))
        kit.beam('dials', round_section(0.86 * r, self.n + 4), (x, y - 0.02 * r, 0), (x, y + 0.05 * r, 0), up=(1, 0, 0))

    def cone(self, kit, part, a, b, r0, r1):
        """A round piece with a different size at each end."""
        n = self.n
        kit.beam(part, round_section(1.0, n), a, b, up=(0, 0, 1) if abs(b[1] - a[1]) > 0 else (0, 1, 0))
        v = kit.parts[part].p[-1]
        a, b = np.asarray(a, float), np.asarray(b, float)
        v[:n] = a + (v[:n] - a) * r0
        v[n:] = b + (v[n:] - b) * r1

    def vent(self, kit, lane, long_):
        """Where the air comes out: a grille on a square duct, a cone on a round one."""
        k, w = self.k, lane.w
        if self.style == 'duct':
            y = lane.d / 2
            a, b = long_ / 2, 0.4 * w
            f, t = min(3 * k, 0.1 * w), 1.5 * k
            for x, z, u, v in ((0, b - f / 2, a, 0), (0, -b + f / 2, a, 0), (a - f / 2, 0, 0, b - f), (-a + f / 2, 0, 0, b - f)):
                kit.beam('vents', rect_section(t, f), (x - u, y + t / 2, z - v), (x + u, y + t / 2, z + v), up=(0, 1, 0))
            kit.beam('dark', rect_section(0.1 * k, 2 * (b - f)), (-a + f, y + 0.06 * k, 0), (a - f, y + 0.06 * k, 0), up=(0, 1, 0))
            n = max(int(2 * (b - f) / ((7, 4, 2.5)[self.p['detail']] * k)), 2)
            for z in (np.arange(n) + 0.5) / n * 2 * (b - f) - (b - f):
                kit.beam('vents', rect_section(0.25 * k, 1.7 * k), (-a + f, y + 0.85 * k, z), (a - f, y + 0.85 * k, z), up=(0, 0.8, 0.6))
        else:
            r = 0.36 * w
            y = 0.42 * w
            kit.beam('vents', round_section(r, self.n + 4), (0, y, 0), (0, y + 0.34 * w, 0), up=(1, 0, 0))
            kit.beam('vents', round_section(r * 1.08, self.n + 4), (0, y + 0.2 * w, 0), (0, y + 0.23 * w, 0), up=(1, 0, 0))
            top = y + 0.34 * w
            for i, f in enumerate((1.0, 0.68, 0.38)):      # rings, stepping out
                self.cone(kit, 'vents', (0, top + i * 1.6 * k, 0), (0, top + i * 1.6 * k + 1.2 * k, 0), r * f, r * (f + 0.42))
            kit.beam('dark', round_section(r * 0.34, self.n), (0, top, 0), (0, top + 5.2 * k, 0), up=(1, 0, 0))

    def ribs(self, run, lane, start, d, long_, at):
        """The seam that winds round spiral duct."""
        gap = (26.0, 13.0, 9.0)[self.p['detail']] * self.k
        n = int(long_ / gap)
        if n < 1:
            return
        x = (np.arange(n) + 0.5) / n * long_
        p, t, nor = run.dom.frame(start + d * x[:, None] + at, lane.h, d)
        self.stamp(lambda kit: self.ring(kit, 'ducts', lane, 1.0, 0.9 * self.k, add=0.35 * self.k), p, t, nor)

    def dress(self, run):
        """Everything that goes on one run."""
        p, k, s = self.p, self.k, self.style
        d_ = self.kit.dice
        straights = self.straights(run)
        for n, (a, d, long_) in enumerate(straights):
            side = np.array([-d[1], d[0]])
            rng = d_(3, run.index, n)
            widest = max(q.w for q in run.lanes)
            shared = []
            if s == 'conduit' and rng.random() < p['valves'] / 100 and long_ > 14 * widest:
                x = long_ * rng.uniform(0.3, 0.7)
                at, t, nor = run.dom.frame([a + d * x], 0.0, d)
                self.stamp(lambda kit: self.junction(kit, run, widest), at, t, nor)
                shared = [(x, 3.2 * widest)]
                self.valves += 1
            for i, q in enumerate(run.lanes):
                taken = list(shared)

                def room(x, half):
                    if x - half < 0 or x + half > long_ or any(abs(x - y) < half + h for y, h in taken):
                        return False
                    taken.append((x, half))
                    return True

                def put(draw, xs):
                    at, t, nor = run.dom.frame([a + side * q.off + d * x for x in xs], q.h, d)
                    self.stamp(draw, at, t, nor)

                # bends on either side get their own collars
                if p['joints']:
                    ends = []
                    for x, near in ((0.0, run.path[:-1]), (long_, run.path[1:])):
                        ends.append(x)
                    if s == 'industrial' or s == 'scifi':
                        put(lambda kit: self.bend_end(kit, q), [0.04 * q.w if s == 'industrial' else 0.15 * q.w, long_ - (0.04 if s == 'industrial' else 0.15) * q.w])
                    elif long_ > 2.6 * q.w:
                        half = {'iron': 0.4, 'plumbing': 0.6, 'conduit': 0.5}.get(s, 0.0) * q.w or 2.8 * k
                        put(lambda kit: self.bend_end(kit, q), [half, long_ - half])
                        taken += [(half, half), (long_ - half, half)]
                roll = d_(4, run.index, n, i)
                if roll.random() < p['valves'] / 100 and s not in AIR and s != 'conduit':
                    half = {'industrial': 1.25, 'iron': 1.25, 'plumbing': 4.4, 'scifi': 1.4}[s] * q.w
                    gauge = p['gauges'] and s in ('industrial', 'iron') and roll.random() < 0.5
                    if gauge:
                        half = 2.4 * q.w
                    # side by side ones are staggered, so their wheels don't meet
                    x = long_ * (0.3 + 0.4 * ((i * 0.5 + roll.random() * 0.2) % 1.0))
                    if self.beside_clear(run, i, q, x, straights, n) and room(x, half):
                        put(lambda kit: self.valve(kit, q, gauge), [x])
                        self.valves += 1
                if s in AIR and p['vents']:
                    size = min(1.3 * q.w, 90 * k) if s == 'duct' else 0.9 * q.w
                    m = int(long_ / max(2.4 * size, 150 * k))
                    for j in range(m):
                        if roll.random() < p['vents'] / 100 and room((j + 0.5) / m * long_, size / 2 + 3 * k):
                            put(lambda kit: self.vent(kit, q, size), [(j + 0.5) / m * long_])
                            self.vents += 1
                if p['branches'] and i in (0, len(run.lanes) - 1):
                    self.branch(run, q, a, d, long_, -1 if i == 0 else 1, room, d_(5, run.index, n, i))
                if p['joints'] and p['joint'] * k < long_:
                    m = int(long_ / (p['joint'] * k))
                    half = {'industrial': 0.35, 'iron': 0.4, 'plumbing': 0.6, 'conduit': 0.8, 'scifi': 0.45}.get(s, 0.0) * q.w or 3 * k
                    xs = [x for x in (np.arange(m) + 1) / (m + 1) * long_ if room(x, half)]
                    if xs:
                        put(lambda kit: self.joint(kit, q), xs)
                q.taken = taken
                if s == 'spiral':
                    self.ribs(run, q, a, d, long_, side * q.off)
            if p['supports']:
                m = max(int(round(long_ / (p['support'] * k))), 1 if long_ > 0.5 * p['support'] * k or len(straights) == 1 else 0)
                for j in range(m):
                    x = (j + 0.5) / m * long_
                    half = max(3.5 * k, 0.1 * widest) if s not in SMALL else 0.5 * widest
                    for shift in (0, 1, -1, 2, -2, 3, -3):
                        y = x + shift * 1.3 * max(half, 0.3 * widest)
                        if half < y < long_ - half and not any(abs(y - z) < half + h for q in run.lanes for z, h in q.taken):
                            if rng.random() * 100 < p['missing']:
                                self.lost += 1
                            else:
                                self.support(run, a + d * y, d, rng)
                            break
        if self.kit.beams > MAX_PIECES:
            raise PipeGenError('That needs more than {:,} pieces. Use fewer runs, or check Scale.'.format(MAX_PIECES))

    def beside_clear(self, run, i, q, x, straights, n):
        """Room either side for a valve's wheel, next to neighbours that have one there."""
        seen = run.__dict__.setdefault('wheels', [])
        wide = {'iron': 0.9, 'industrial': 0.85}.get(self.style, 0.8) * q.w
        for m, off, y, w in seen:
            if m == n and abs(off - q.off) < wide + w and abs(y - x) < 1.3 * (wide + w):
                return False
        seen.append((n, q.off, x, wide))
        return True

    def branch(self, run, q, a, d, long_, way, room, rng):
        """A smaller one off to the side and into the surface."""
        p, k, s, dom = self.p, self.k, self.style, run.dom
        m = max(int(long_ / (9 * q.w + 60 * k)), 1)
        side = np.array([-d[1], d[0]]) * way
        for j in range(m):
            if rng.random() > p['branches'] / 100:
                continue
            x = (j + rng.uniform(0.3, 0.7)) / m * long_
            w = q.w * (rng.uniform(0.5, 0.7) if s != 'conduit' else 0.85)
            small = _Lane(0.0, w, w * p['flat'] / 1.0 if s == 'duct' else w, q.h)
            small.d = min(small.d, q.d * 0.8)
            reach = q.w / 2 + max(p['bend'] * small.d, 0.6 * small.d) + rng.uniform(0.5, 6) * q.w + 2 * k
            at = a + np.array([-d[1], d[0]]) * q.off + d * x
            far = at + side * reach
            start = at + side * (q.w / 2 + max(p['gap'] * p['size'] * k * 0.6, 0) + w / 2 + 2.2 * run.router.c)
            if (far - start) @ side < 0:
                continue
            if not run.router.clear(start, far, w / 2 + 0.2 * w, run.layer) or \
                    not all(run.router.clear(far, far, w * 0.7, i, margin=False) for i in range(run.layer)):
                continue
            if dom.folds and any(min(at[0], far[0]) - w < f[0] < max(at[0], far[0]) + w for f in dom.folds):
                continue
            if not room(x, 0.75 * w + 1 * k):
                continue
            run.router.take(at, far, w * 0.7, range(run.layer + 1))
            uv = np.array([at, far])
            fine = (9.0, 6.0, 3.5)[p['detail']]
            pts, nor, r = dom.trace(uv, q.h, fine, lambda _: 0.0)
            end, n0 = pts[-1], nor[-1]
            go = unit(pts[-1] - pts[-2])
            pts = np.concatenate([pts, [end - n0 * (q.h + 0.3 * k)]])
            nor = np.concatenate([nor, [go]])
            r = np.zeros(len(pts))
            r[-2] = max(min(max(p['bend'], 0.55) * small.d, 0.97 * q.h), 0.52 * small.d)
            nor[-2] = unit(n0 + go)
            line, src = rounded(pts, r, self.steps)
            i = np.clip(src.astype(int), 0, len(pts) - 2)
            f = (src - i)[:, None]
            self.kit.sweep('ducts' if s in AIR else 'pipes', self.section(small), line, ups=nor[i] * (1 - f) + nor[i + 1] * f)
            self.wall_plate(small, end - n0 * q.h, n0, go)
            # the collar where it leaves
            spot = at + side * (q.w / 2 + (0.12 * w if s != 'duct' else 0.6 * k))
            c, t, nn = dom.frame([spot], q.h, side)
            small.h = q.h
            if s == 'duct':
                self.stamp(lambda kit: self.ring(kit, 'joints', small, 1.0, 1.0 * k, add=1.6 * k), c, t, nn)
            else:
                self.stamp(lambda kit: self.ring(kit, 'joints', small, 1.2, 0.3 * w), c, t, nn)

    def box(self, run):
        """An air conditioning unit for a run to start from."""
        at, d, wide, long_ = run.box
        k = self.k
        tall = max(q.h + q.d / 2 for q in run.lanes) + 12 * k
        p, _ = run.dom.lift([[at[0], at[1], 0]])
        _, t, n = run.dom.frame([at], 0.0, d)
        far = long_ - 1.5 * k

        def draw(kit):
            kit.beam('units', rect_section(tall - 6 * k, 2 * wide, 1.5 * k), (-far, (tall + 6 * k) / 2, 0), (far, (tall + 6 * k) / 2, 0), up=(0, 1, 0))
            for x in (-0.75, 0.75):
                kit.beam('supports', rect_section(6 * k, 6 * k), (x * far, 3 * k, -wide * 0.9), (x * far, 3 * k, wide * 0.9), up=(0, 1, 0))
            r = 0.78 * min(wide, far)
            kit.beam('dark', round_section(r, self.n * 2), (0, tall, 0), (0, tall + 0.3 * k, 0), up=(1, 0, 0))
            rings = (3, 5, 8)[self.p['detail']]
            for i in range(rings):
                q = r * (i + 1) / rings
                a = np.linspace(0, 2 * math.pi, self.n * 2 + 1)[:-1]
                kit.sweep('vents', round_section(0.4 * k if i < rings - 1 else 1.2 * k, 5), np.column_stack([np.cos(a) * q, np.full(len(a), tall + 2.6 * k), np.sin(a) * q]), closed=True)
            for i in range(4):
                a = math.pi / 4 + i * math.pi / 2
                kit.beam('vents', round_section(0.6 * k, 5), (0, tall + 2.6 * k, 0), (math.cos(a) * r, tall + 2.6 * k, math.sin(a) * r))
                kit.beam('vents', round_section(0.8 * k, 5), (math.cos(a) * r, tall - 0.5 * k, math.sin(a) * r), (math.cos(a) * r, tall + 2.6 * k, math.sin(a) * r), up=(1, 0, 0))
            for i in range(5):                             # blades
                a = 2 * math.pi * i / 5
                u, v = np.array([math.cos(a), 0, math.sin(a)]), np.array([-math.sin(a), 0, math.cos(a)])
                kit.beam('vents', rect_section(0.3 * k, 0.42 * r), u * 0.12 * r + UP * (tall + 1.2 * k), u * 0.9 * r + UP * (tall + 1.2 * k), up=UP + v * 0.18)
            kit.beam('vents', round_section(0.16 * r, self.n), (0, tall, 0), (0, tall + 2 * k, 0), up=(1, 0, 0))
            m = max(int((tall - 16 * k) / ((6, 4, 2.6)[self.p['detail']] * k)), 2)
            for z in (-1, 1):                              # louvres down both sides
                for y in np.linspace(11 * k, tall - 5 * k, m):
                    kit.beam('vents', rect_section(0.3 * k, 2.2 * k), (-far * 0.85, y, z * (wide + 0.5 * k)), (far * 0.85, y, z * (wide + 0.5 * k)), up=(0, 0.8, 0.6 * z))
        self.stamp(draw, p, t, n)

    def run(self):
        self.plan()
        for run in self.runs:
            for lane in run.lanes:
                self.pipe(run, lane)
            if run.start == 'unit':
                self.box(run)
            self.dress(run)
        parts = self.kit.finish(self.p['uvMode'])
        info = dict(runs=len(self.runs), pipes=sum(len(r.lanes) for r in self.runs), length=round(self.length / self.k, 1), valves=self.valves, vents=self.vents,
                    lost=self.lost, pieces=self.kit.beams, fixings=self.kit.bolts, faces=sum(m.faces for m in parts.values()))
        return parts, info


def _beside(path, off):
    """A flat path moved sideways. Returns it, and +1 or -1 for which way each corner turns."""
    d = unit(np.diff(path, axis=0))
    n = np.column_stack([-d[:, 1], d[:, 0]])
    out, sign = [path[0] + n[0] * off], []
    for i in range(1, len(path) - 1):
        c = 1 + n[i - 1] @ n[i]
        out.append(path[i] + (n[i - 1] + n[i]) * off / max(c, 0.3))
        sign.append(1.0 if cross2(d[i - 1], d[i]) > 0 else -1.0)
    return np.array(out + [path[-1] + n[-1] * off]), np.array(sign)


def _simple(p, tol):
    """Fewest points that keep an open line within tol."""
    keep, stack = {0, len(p) - 1}, [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        d = p[b] - p[a]
        long_ = np.linalg.norm(d)
        s = p[a + 1:b] - p[a]
        off = np.abs(cross2(d, s)) / long_ if long_ > 1e-9 else np.linalg.norm(s, axis=1)
        c = int(np.argmax(off))
        if off[c] > tol:
            keep.add(a + 1 + c)
            stack += [(a, a + 1 + c), (a + 1 + c, b)]
    return p[sorted(keep)]


def _roomy(p, least):
    """Take out corners too close together to bend round at this radius."""
    p = p.copy()
    while len(p) > 2:
        d = np.diff(p, axis=0)
        long_ = np.linalg.norm(d, axis=1)
        u = d / np.maximum(long_, 1e-9)[:, None]
        half = np.arccos(np.clip((u[:-1] * u[1:]).sum(1), -1, 1)) / 2
        need = np.concatenate([[0], least * np.tan(np.minimum(half, 1.5)), [0]])
        short = long_ - (2.04 * np.maximum(need[:-1], need[1:]) * np.where((np.arange(len(d)) == 0) | (np.arange(len(d)) == len(d) - 1), 0.55, 1) + 0)
        i = int(np.argmin(short))
        if short[i] >= 0:
            return p
        if i == 0:
            p = np.delete(p, 1, 0)
        elif i == len(d) - 1:
            p = np.delete(p, len(p) - 2, 0)
        else:
            p[i] = (p[i] + p[i + 1]) / 2
            p = np.delete(p, i + 1, 0)
    return p


def build(params, surface, holes=(), curves=()):
    """Make them. Returns ({part: Mesh}, info)."""
    return _Build(params, surface, holes, curves).run()
