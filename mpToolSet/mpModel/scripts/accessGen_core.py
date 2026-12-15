"""accessGen_core -- ladders, stairs and scaffolding, on their own or against an object.

Plain numpy, no Maya. build(params, surface, picked, points) gives ({part: Mesh}, info).

With a surface, the object's outline from above says where walls are: ladders and
stairs stand at one place along it, scaffolding follows it round. picked is the
part of the surface to keep to. points is a bottom and a top to run between.

Local directions: X runs along the wall, Y is up, Z comes out from the wall.
Sizes come from common practice so it looks right. It is not engineering.
"""
import math

import numpy as np

from modelKit_beams import (Kit, UP, arc, c_section, i_section, l_section, rect_section, round_section, rounded,
                            subtract)
from modelKit_plan import Plan
from panelGen_core import UV_MODES
from panelGen_surface import PanelGenError, cross2, unit


class AccessGenError(PanelGenError):
    """Something to tell the user, in plain words."""


KINDS = {'ladder': 'Ladder', 'stairs': 'Stairs', 'scaffold': 'Scaffolding'}
STYLES = {
    'building': dict(label='Building site: tube and boards', deck='planks', bay=240, lift=200, brace='some', access='ladder', grown=0.0, wear=0.3),
    'refinery': dict(label='Oil refinery: steel and grating', deck='grating', bay=250, lift=220, brace='some', access='stairs', grown=0.65, wear=0.5),
    'iron': dict(label='Industrial revolution: iron, poles and rope', deck='planks', bay=280, lift=180, brace='some', access='ladder', grown=0.0, wear=0.5),
    'timber': dict(label='Timber', deck='planks', bay=240, lift=200, brace='every', access='ladder', grown=0.0, wear=0.5),
    'scifi': dict(label='Sci-fi', deck='panel', bay=260, lift=240, brace='every', access='stairs', grown=0.0, wear=0.0),
}
STYLE_ORDER = ['building', 'refinery', 'iron', 'timber', 'scifi']
STYLE_KEYS = ('deck', 'bay', 'lift', 'brace', 'access', 'grown', 'wear')
LADDERS = {'fixed': 'Fixed to the wall', 'ship': 'Ship\'s ladder: steep, with treads', 'lean': 'Leaning'}
STAIRS = {'straight': 'Straight', 'switch': 'Switchback', 'corner': 'Turns a corner', 'spiral': 'Spiral'}
CAGES = {'auto': 'When it\'s tall', 'always': 'Always', 'never': 'Never'}
RAILS = {'both': 'Both sides', 'one': 'Away from the wall', 'none': 'None'}
DECKS = {'planks': 'Timber boards', 'grating': 'Steel grating', 'plate': 'Steel plate', 'panel': 'Sci-fi panels'}
BRACES = {'none': 'None', 'some': 'Every third bay', 'every': 'Every bay'}
ACCESS = {'none': 'None', 'ladder': 'Ladders', 'stairs': 'Stairs on the outside'}
DECKED = {'all': 'Every level', 'top': 'Top level only'}

DEFAULTS = dict(
    {k: STYLES['refinery'][k] for k in STYLE_KEYS}, kind='ladder', style='refinery', scale=1.0, heft=1.0,
    fit=True, height=400.0, bottom=0.0, position=50.0, flip=False,
    ladder='fixed', ladderWidth=45.0, ladderGap=18.0, rungGap=30.0, cage='auto', cageFrom=230.0, over=True, pitch=68.0,
    stairs='straight', stairWidth=90.0, stairGap=8.0, riser=18.0, going=26.0, flight=14, topDeck=120.0, rails='both', closed=False,
    deckWidth=110.0, wallGap=25.0, levels=0, follow=True, decked='all', guards=True, ties=True, netting=False, piped=True,
    couplers=True, lights=True, messy=0.0, missing=0.0, seed=1, detail=1, uvMode='spread', separate=False)

MAX_MEMBERS = 40000


def style_settings(style):
    return {k: STYLES[style][k] for k in STYLE_KEYS}


def suggested_scale(surface):
    """1 for a real-size object, otherwise what its units seem to be."""
    size = float(np.ptp(surface.verts[np.unique(surface.tris)], axis=0).max())
    if size >= 100:
        return 1.0
    return 0.01 if size >= 1.5 else float('%.2g' % (size / 1000.0))


def _ball(kit, part, r):
    """A simple round knob at the origin."""
    n = (6, 8, 12)[kit.detail]
    a = np.linspace(-math.pi / 2, math.pi / 2, n // 2 + 1)
    for p, q in zip(a[:-1], a[1:]):                        # a stack of short cones
        kit.beam(part, round_section(1.0, n), UP * r * math.sin(p), UP * r * math.sin(q), up=(0, 0, 1))
        b = kit.parts[part]
        v = b.p[-1]
        v[:n, [0, 2]] *= max(r * math.cos(p), 1e-3 * r)
        v[n:, [0, 2]] *= max(r * math.cos(q), 1e-3 * r)


class _Build(object):

    def __init__(self, params, surface=None, picked=None, points=None):
        p = self.p = params
        k = self.k = p['scale']
        self.kit = Kit(k, p['detail'], p['seed'])
        self.style, self.h = p['style'], p['heft'] * k
        self.sides = (6, 10, 16)[p['detail']]
        self.bend = (2, 4, 7)[p['detail']]
        self.plan = Plan(surface, k) if surface is not None else None
        self.picked, self.points = picked, points
        self.lost = self.rungs = self.steps = self.levels = self.bays = 0
        self.tall = 0.0
        self.O, self.X, self.Z = np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 0, 1.0])

    def P(self, x, y, z):
        return self.O + self.X * x + UP * y + self.Z * z

    def count(self):
        if self.kit.beams > MAX_MEMBERS:
            raise AccessGenError('That needs more than {:,} pieces. Space things wider, or check Scale.'.format(MAX_MEMBERS))

    def tube(self, r):
        return round_section(r * self.h, self.sides)

    def box(self, deep, wide, cut=0.0):
        return rect_section(deep * self.h, wide * self.h, cut * self.h if self.p['detail'] else 0.0)

    # ── where it goes ────────────────────────────────────────────────────────

    def edges(self, close=0.0, tol=0.0):
        """[(outline number, edge number, start, end, outward)] that may be used."""
        self.loops = self.plan.loops(close, tol)
        out = []
        for n, loop in enumerate(self.loops):
            for i, a in enumerate(loop):
                b = loop[(i + 1) % len(loop)]
                d = unit(b - a)
                out.append([n, i, a, b, np.array([d[1], -d[0]])])
        if self.picked is None:
            return out
        v = self.picked.verts[self.picked.tris]
        nor = np.stack([self.picked.normal @ self.plan.A, self.picked.normal @ self.plan.B], 1)
        flat = np.stack([v @ self.plan.A, v @ self.plan.B], -1)
        some = []
        for n, i, a, b, out_ in out:
            d, long_ = unit(b - a), np.linalg.norm(b - a)
            near = ((flat - a) @ out_ > -(close * 2 + tol + 60 * self.k)).all(1) & (np.abs(nor @ out_) > 0.6 * np.linalg.norm(nor, axis=1).clip(0.2))
            if near.any():
                u = ((flat[near] - a) @ d).clip(0, long_)
                if np.ptp(u) > 0.02 * long_:
                    some.append([n, i, a + d * u.min(), a + d * u.max(), out_])
        if not some:
            raise AccessGenError('Those faces are not on the outside of the object. Pick some of its outer walls, or the whole object.')
        return some

    def stand(self, half, gap):
        """Find the place along the outline, and set the local directions there."""
        p = self.p
        if self.points is not None:
            lo, hi = sorted(np.asarray(self.points, float), key=lambda q: q[1])
            to = (hi - lo) * [1, 0, 1]
            self.O, self.reach, self.tall = lo, float(np.linalg.norm(to)), float(hi[1] - lo[1])
            if self.tall < 10 * self.k:
                raise AccessGenError('Those two points are level. One has to be higher than the other.')
            self.Z = -unit(to) if self.reach > 1e-3 * self.k else np.array([0, 0, 1.0])
            self.X = np.cross(UP, self.Z)
            return
        self.reach = None
        if self.plan is None:
            self.tall = p['height'] * self.k
        else:
            edges = self.edges()
            long_ = [np.linalg.norm(e[3] - e[2]) for e in edges]
            run = np.concatenate([[0], np.cumsum(long_)])
            i = int(np.argmax([q * (1 + 0.02 * self.plan.way(e[4])[2]) for q, e in zip(long_, edges)]))   # the front, if it's a tie
            at = (run[-1] if self.picked is not None else run[i] + run[i + 1]) / 2 + (p['position'] - 50) / 100 * run[-1]
            at = at % run[-1] if self.picked is None else at.clip(0, run[-1])
            i = min(int(np.searchsorted(run, at, side='right')) - 1, len(edges) - 1)
            _, _, a, b, n = edges[i]
            d, u = unit(b - a), at - run[i]
            u = u.clip(half, long_[i] - half) if long_[i] > 2 * half else long_[i] / 2
            q = a + d * u
            q = q + n * self.plan.bulge(a, b, 0.0)
            self.Z = self.plan.way(n)
            self.X = np.cross(UP, self.Z)
            self.O = self.plan.world(q, self.plan.base + p['bottom'] * self.k)
            top = self.plan.height(q, d, n, min(half, long_[i] / 2), 12 * self.k)
            if p['fit']:
                self.tall = (self.plan.top if top is None else top) - self.O[1]
            else:
                self.tall = p['height'] * self.k
            if self.tall < 20 * self.k:
                raise AccessGenError('There is nothing there to climb. Lower the starting height, or move it along.')
        if p['flip']:
            self.X = -self.X

    def roof(self, x, z, low, most):
        """How high the object is at a local x and z, kept between two heights."""
        if self.plan is None:
            return low
        p = self.P(x, 0, z)
        c = ((np.array([p @ self.plan.A, p @ self.plan.B]) - self.plan.lo) / self.plan.cell).astype(int)
        if (c < 1).any() or (c >= np.array(self.plan.shape) - 1).any():
            return low
        pad = max(int(4 * self.k / self.plan.cell), 1)
        got = self.plan.high[max(c[0] - pad, 0):c[0] + pad + 1, max(c[1] - pad, 0):c[1] + pad + 1].max()
        return float(np.clip(got - self.O[1], low, most)) if np.isfinite(got) else low

    # ── shared pieces ────────────────────────────────────────────────────────

    def deck(self, i0, i1, o0, o1, kind, holes=(), part='decks', key=(0,), keep=False):
        """Fill a four-sided area, its top at these corners. Boards run from 0 to 1,
        side by side from i to o. holes are (along 0-1, along, across 0-1, across)."""
        k, h, kit, p = self.k, self.h, self.kit, self.p
        i0, i1, o0, o1 = (np.asarray(q, float) for q in (i0, i1, o0, o1))
        wide = max(np.linalg.norm(o0 - i0), np.linalg.norm(o1 - i1))
        deep = max(np.linalg.norm(i1 - i0), np.linalg.norm(o1 - o0))
        if min(wide, deep) < 2 * k:
            return
        cut0, cut1 = np.cross(UP, o0 - i0), np.cross(UP, o1 - i1)
        lane = lambda f: (i0 + (o0 - i0) * f, i1 + (o1 - i1) * f)

        def run(f, wide_, thick, drop, name=part, section=None, bow=None, shift=0.0, twist=0.0):
            spans = [(0.0, 1.0)]
            for x0, x1, y0, y1 in holes:
                if y0 < f + wide_ / wide / 2 - 1e-6 and y1 > f - wide_ / wide / 2 + 1e-6:
                    spans = subtract(spans, [(x0, x1)])
            a, b = lane(f)
            side = unit(o0 - i0 + o1 - i1)
            for s, t in spans:
                q0, q1 = a + (b - a) * s, a + (b - a) * t
                c0, c1 = cut0 if s == 0 else None, cut1 if t == 1 else None
                if twist or shift:
                    c0 = c1 = None
                    along = unit(q1 - q0)
                    q0, q1 = q0 + along * shift + side * twist, q1 + along * shift - side * twist
                kit.beam(name, rect_section(thick, wide_) if section is None else section, q0 - UP * drop, q1 - UP * drop, cut_a=c0, cut_b=c1, bow=bow)

        if kind == 'planks':
            thick, gap = 3.8 * h, 0.7 * k
            n = max(int(round(wide / (22.5 * k))), 1)
            w = wide / n - gap
            for j in range(n):
                d = kit.dice(3, *key, j)
                r, s = d.random(4), d.uniform(-1, 1, 3)
                if not keep and r[0] < p['missing'] / 100:
                    self.lost += 1
                    continue
                bow = None
                if r[1] < p['wear'] * 0.8:
                    bow = -UP * min(0.02 * deep, 4 * k) * (0.3 + r[2]) * p['wear']
                tidy = p['messy'] if not holes else 0.0
                run((j + 0.5) / n, w * (1 - 0.1 * p['wear'] * r[3]), thick, thick / 2 + abs(s[2]) * 0.4 * k * tidy, bow=bow,
                    section=rect_section(thick, w, 0.35 * k if p['detail'] else 0),
                    shift=s[0] * 4 * k * tidy, twist=s[1] * 0.6 * k * tidy)
        elif kind == 'grating' and p['detail']:
            thick, bar = 3.2 * k, 0.5 * k
            gap = (9.0, 5.0)[p['detail'] - 1] * k
            n = max(int(wide / gap), 2)
            for f in np.linspace(bar / wide / 2, 1 - bar / wide / 2, n + 1):
                run(f, bar, thick, thick / 2)
            # rods across the top, and the two ends
            m = max(int(deep / (2.2 * gap)), 2)
            for j, g in enumerate(np.linspace(0, 1, m + 1)):
                a, b = i0 + (i1 - i0) * g, o0 + (o1 - o0) * g
                end = j in (0, m)
                along = unit(i1 - i0) * (bar / 2 if j == 0 else -bar / 2 if j == m else 0)
                spans = [(0.0, 1.0)]
                for x0, x1, y0, y1 in holes:
                    if x0 < g < x1:
                        spans = subtract(spans, [(y0, y1)])
                for s, t in spans:
                    kit.beam(part, rect_section(thick if end else 0.8 * k, bar), a + (b - a) * s + along - UP * (thick / 2 if end else 0.45 * k),
                             a + (b - a) * t + along - UP * (thick / 2 if end else 0.45 * k))
        else:
            thick = (3.5 if kind == 'panel' else 0.8) * h
            lanes = [0.0, 1.0] + [f for q in holes for f in q[2:]]
            if kind == 'panel' and wide > 70 * k:
                lanes.append(0.5)
            lanes = sorted({round(float(np.clip(f, 0, 1)), 5) for f in lanes})
            for f, g in zip(lanes, lanes[1:]):
                w = (g - f) * wide - (0.8 * k if kind == 'panel' else 0)
                run((f + g) / 2, w, thick, thick / 2, section=rect_section(thick, w, 0.8 * k if kind == 'panel' and p['detail'] else 0))
                if kind == 'panel' and p['detail'] and w > 12 * k and deep > 60 * k:
                    grip = rect_section(0.5 * k, 0.3 * w, 0.2 * k)
                    run((f + g) / 2, 0.3 * w, 0.5 * k, -0.2 * k, name='grips', section=grip)

    def thick(self, kind):
        return {'planks': 3.8 * self.h, 'grating': 3.2 * self.k, 'plate': 0.8 * self.h, 'panel': 3.5 * self.h}[kind]

    def guard(self, path, high=95.0, every=120.0, part='handrails', toe=False, posts=True, up_from=0.0):
        """A handrail along a walked line: rails, posts and whatever fills the gaps."""
        k, h, kit, style = self.k, self.h, self.kit, self.style
        path = np.asarray(path, float)
        path = path[np.concatenate([[True], np.linalg.norm(np.diff(path, axis=0), axis=1) > 0.5 * k])]
        if len(path) < 2:
            return
        high, mid = high * k, high * k * 0.52
        # nearly straight corners add nothing
        keep = [0] + [i for i in range(1, len(path) - 1)
                      if unit(path[i] - path[i - 1]) @ unit(path[i + 1] - path[i]) < 0.9995] + [len(path) - 1]
        path = path[keep]
        piped = style in ('building', 'refinery')
        long_ = np.linalg.norm(np.diff(path, axis=0), axis=1)
        if piped:
            r = 2.1 if style == 'refinery' else 2.4
            a = path + UP * high
            b = path + UP * mid
            if style == 'refinery' and min(long_[0], long_[-1]) > 35 * k:       # top and middle rail join round at the ends
                out0, out1 = unit((path[0] - path[1]) * [1, 0, 1] + 1e-9), unit((path[-1] - path[-2]) * [1, 0, 1] + 1e-9)
                a, b = (np.concatenate([[q[0] + out0 * 14 * k], q, [q[-1] + out1 * 14 * k]]) for q in (a, b))
                ring, _ = rounded(np.concatenate([a, b[::-1]]), 12 * k, self.bend, closed=True)
                kit.sweep(part, self.tube(r), ring, closed=True)
            else:
                for q in (a, b):
                    kit.sweep(part, self.tube(r), rounded(q, 10 * k, self.bend)[0])
            post = self.tube(r)
        else:
            top, middle, post = {
                'iron': (self.tube(2.3), self.tube(1.0), self.tube(1.7)),
                'timber': (self.box(4.5, 10, 0.5), self.box(9, 2.5, 0.3), self.box(8, 8, 0.5)),
                'scifi': (self.box(5, 7, 1.2), self.box(2.5, 2.5, 0.5), self.box(5, 4, 0.8))}[style]
            bend = (lambda q: rounded(q, 9 * k, self.bend)[0]) if style != 'timber' else (lambda q: q)
            kit.sweep(part, top, bend(path + UP * high), ups=UP)
            if style == 'timber':
                for f in (0.32, 0.64):
                    kit.sweep(part, middle, path + UP * high * f, ups=UP)
            elif style == 'iron':
                kit.sweep(part, middle, bend(path + UP * 8 * k), ups=UP)
                kit.sweep(part, middle, bend(path + UP * (high - 12 * k)), ups=UP)
            else:
                kit.sweep(part, middle, bend(path + UP * 8 * k), ups=UP)
        # posts at every corner and along each length
        at, infill = [], []
        for i, (a, b) in enumerate(zip(path[:-1], path[1:])):
            n = max(int(math.ceil(long_[i] / (every * k) - 0.15)), 1)
            f = np.linspace(0, 1, n + 1)
            q = a + (b - a) * f[:, None]
            at += list(q if i == len(path) - 2 else q[:-1])
            infill += [(q[j], q[j + 1]) for j in range(n)]
        if not posts:
            at = []
        tidy = []
        for q in at:                                       # corners close together share one
            if all(np.linalg.norm((q - r_) * [1, 0.2, 1]) > 14 * k for r_ in tidy):
                tidy.append(q)
        for q in tidy:
            kit.beam(part, post, q - UP * up_from, q + UP * (high - (0 if piped else 2 * h)), up=self.Z)
        if style == 'iron' and tidy:
            kit.stamp(lambda q: _ball(q, part, 3.4 * h), np.array(tidy) + UP * (high + 3.5 * h), self.X, UP)
        for a, b in infill:
            d = b - a
            run = np.linalg.norm(d * [1, 0, 1])
            if style == 'iron' and run > 20 * k:           # balusters
                n = max(int(run / ((24, 13, 11)[self.p['detail']] * k)), 1)
                f = np.arange(1, n) / n
                if len(f):
                    foot = a + d * f[:, None] + UP * 8 * k
                    tall = high - 20 * k
                    kit.stamp(lambda q: q.beam(part, round_section(0.8 * h, max(self.sides - 4, 4)), (0, 0, 0), (0, tall, 0)), foot, self.X, UP)
            elif style == 'scifi' and run > 30 * k:        # panels, with a light under the rail
                flat = unit(d * [1, 0, 1])
                in_ = d * 6 * k / run
                kit.beam('panels', rect_section(0.52 * high, 1.0 * h, 0.2 * k), a + in_ + UP * 0.48 * high, b - in_ + UP * 0.48 * high, cut_a=flat, cut_b=flat)
                if self.p['lights']:
                    kit.beam('lights', rect_section(1.0 * k, 2.4 * h), a + in_ + UP * (high - 3.1 * h), b - in_ + UP * (high - 3.1 * h), cut_a=flat, cut_b=flat)
        if toe:
            for a, b in zip(path[:-1], path[1:]):
                if abs(b[1] - a[1]) < 1 * k:
                    kit.beam('toeboards', rect_section(14 * k, (3.0 if style in ('building', 'timber', 'iron') else 0.6) * h), a + UP * 7.5 * k, b + UP * 7.5 * k)

    def string(self, a, b, deep=None, cut_a=None, cut_b=None, out=None):
        """One side of a stair. out is the way its back faces."""
        style, h = self.style, self.h
        d = (deep or {'building': 18, 'refinery': 22, 'iron': 24, 'timber': 27, 'scifi': 24}[style]) * h
        if style == 'refinery' or style == 'building':
            sec = c_section(d, 6.5 * h, 0.8 * h)
        elif style == 'iron':
            sec = rect_section(d, 1.6 * h)
        elif style == 'timber':
            sec = rect_section(d, 4.5 * h, 0.4 * h if self.p['detail'] else 0)
        else:
            sec = rect_section(d, 6 * h, 1.4 * h if self.p['detail'] else 0)
        up = UP if abs(unit(b - a)[1]) < 0.95 else self.Z
        side = np.cross(up, unit(b - a))                   # the channel's open side points along this
        if out is not None and len(sec) == 8 and style in ('refinery', 'building') and side @ out < 0:
            sec = (sec * [-1, 1])[::-1]
        if out is not None and len(sec) == 8 and style in ('refinery', 'building'):
            sec = (sec * [-1, 1])[::-1]
        self.kit.beam('stringers', sec, a, b, up=up, cut_a=cut_a, cut_b=cut_b)
        if style == 'iron' and self.p['detail']:
            long_ = np.linalg.norm(b - a)
            n = max(int(long_ / (14 * self.k)), 2)
            y = unit(UP - (UP @ unit(b - a)) * unit(b - a))
            f = np.linspace(0.06, 0.94, n)[:, None]
            for s in (-1, 1):
                at = a + (b - a) * f + y * s * 0.36 * d + (out if out is not None else side) * 0.8 * h
                at = at[at[:, 1] > self.O[1] + 2 * h]      # the foot is cut off level with the ground
                if len(at):
                    self.kit.bolt('rivet', at, out if out is not None else side, b - a, 2.2 * h)

    def post(self, top, foot=None, base=True):
        """A leg under a landing."""
        k, h, style = self.k, self.h, self.style
        foot = top * [1, 0, 1] + UP * self.O[1] if foot is None else foot
        if top[1] - foot[1] < 5 * k:
            return
        sec = {'building': lambda: self.tube(2.6), 'refinery': lambda: i_section(12 * h, 12 * h, 0.7 * h, 1.0 * h),
               'iron': lambda: self.tube(5.0), 'timber': lambda: self.box(10, 10, 0.6), 'scifi': lambda: self.box(11, 11, 2.4)}[style]()
        self.kit.beam('posts', sec, foot + UP * (1.2 * k if base else 0), top, up=self.X)
        if base:
            w = 11 * h
            self.kit.beam('bases', rect_section(2 * w, 2 * w, 0.3 * k), foot, foot + UP * 1.2 * k, up=self.X)
            if style != 'timber' and self.p['couplers']:
                c = np.array([(x, z) for x in (-1, 1) for z in (-1, 1)]) * w * 0.74
                self.kit.bolt('rivet' if style == 'iron' else 'hex', foot + UP * 1.2 * k + self.X * c[:, :1] + self.Z * c[:, 1:], UP, self.X, 2.4 * h)
            if style == 'iron':                            # cast collars
                for y in (4 * k, top[1] - foot[1] - 6 * k):
                    self.kit.beam('posts', self.tube(7.0), foot + UP * y, foot + UP * (y + 4 * k), up=self.X)

    # ── ladders ──────────────────────────────────────────────────────────────

    def rung(self, at, half, across=None):
        """Rungs at these points, running along X (or across)."""
        h, k, style = self.h, self.k, self.style
        x = self.X if across is None else across

        def draw(q):
            if style == 'scifi':
                q.beam('rungs', rect_section(2.4 * h, 5 * h, 0.8 * h if self.p['detail'] else 0), (-half, 0, 0), (half, 0, 0))
                if self.p['detail']:
                    q.beam('grips', rect_section(0.5 * k, 3 * h), (-half * 0.8, 1.35 * h, 0), (half * 0.8, 1.35 * h, 0))
            elif style == 'timber':
                q.beam('rungs', round_section(1.9 * h, self.sides), (-half, 0, 0), (half, 0, 0))
            else:
                q.beam('rungs', round_section((1.5 if style == 'building' else 1.25) * h, max(self.sides - 2, 5)), (-half, 0, 0), (half, 0, 0))
        self.kit.stamp(draw, at, x, UP)
        self.rungs += len(np.asarray(at).reshape(-1, 3))

    def rail_section(self):
        return {'building': lambda: self.box(7, 2.6, 0.4), 'refinery': lambda: self.box(6.5, 1.3, 0.2), 'iron': lambda: self.box(5.5, 1.5),
                'timber': lambda: self.box(9, 4.2, 0.5), 'scifi': lambda: self.box(8, 5, 1.2)}[self.style]()

    def ladder(self):
        p, k, h, kit = self.p, self.k, self.h, self.kit
        half = p['ladderWidth'] * k / 2
        self.stand(half + 3 * k, 0)
        what = p['ladder']
        if what == 'ship':
            return self.ship(half)
        if what == 'lean' or (self.reach or 0) > 25 * k:
            return self.lean(half)
        gap, top = p['ladderGap'] * k, self.tall
        over = p['over'] and (self.plan is not None or self.points is not None)
        rise = 105 * k if over else 0
        sec = self.rail_section()
        for s in (-1, 1):
            x = s * (half + 1.2 * h)
            line = [self.P(x, 0, gap), self.P(x, top + rise, gap)]
            if over:                                       # up over the edge and down onto the roof
                line += [self.P(x, top + rise, -42 * k), self.P(x, self.roof(x, -42 * k, top, top + 70 * k), -42 * k)]
            kit.sweep('rails', sec, rounded(line, 22 * k, self.bend)[0] if over else line, ups=self._outs(line, over))
        n = int((top + 1e-6) / (p['rungGap'] * k))
        n = max(n - (top - n * p['rungGap'] * k < 8 * k), 0) + 1
        self.rung([self.P(0, top - i * p['rungGap'] * k, gap) for i in range(n)], half + 1.2 * h)
        # brackets back to the wall
        for y in np.linspace(min(60 * k, top * 0.2), top - min(25 * k, top * 0.15), max(int(math.ceil(top / (230 * k))), 1) + 1):
            for s in (-1, 1):
                x = s * (half + 2.4 * h)
                back = self.plan.wall(self.P(x, y, gap), self.Z, gap + 70 * k) if self.plan is not None else None
                if back is None:
                    continue
                a, b = self.P(x, y, gap + 2 * k), self.P(x, y, gap - back)
                kit.beam('brackets', self.box(6, 1.0), a, b)
                kit.beam('brackets', self.box(13, 7, 0.3), b, b + self.Z * 1.0 * k)
                if p['couplers']:
                    kit.bolt('rivet' if self.style == 'iron' else 'hex', [b + self.Z * k + UP * q * k for q in (-4.6, 4.6)], self.Z, UP, 1.9 * h)
        caged = p['cage'] == 'always' or (p['cage'] == 'auto' and top > 300 * k and self.style in ('refinery', 'iron', 'scifi'))
        if caged and top + rise - p['cageFrom'] * k > 60 * k:
            self.cage(half, gap, p['cageFrom'] * k, top + (100 * k if over else 0))
        self.glow([[self.P(s * (half + 3.8 * h), 10 * k, gap), self.P(s * (half + 3.8 * h), top - 4 * k, gap)] for s in (-1, 1)], self.X)

    def _outs(self, line, over):
        """Which way a ladder rail's wide face goes, point by point round the top."""
        if not over:
            return self.Z
        pts = rounded(line, 22 * self.k, self.bend)[0]
        t = np.gradient(pts, axis=0)
        return np.cross(self.X, unit(t))

    def glow(self, lines, out):
        if self.style == 'scifi' and self.p['lights']:
            for a, b in lines:
                side = np.sign((np.asarray(a) - self.O) @ out) or 1
                self.kit.beam('lights', rect_section(0.6 * self.k, 1.6 * self.h), a, b, up=out * side)

    def cage(self, half, gap, y0, y1):
        k, h, kit = self.k, self.h, self.kit
        r = max(36 * k, half + 8 * k)
        mid = gap + 38 * k
        steps = (8, 14, 24)[self.p['detail']]
        bow = arc(np.zeros(3), self.X, self.Z, r, math.radians(-38), math.radians(218), steps)
        if self.style == 'scifi':
            bow = np.array([self.X * x * r + self.Z * z * r for x, z in ((1, -.6), (1, .55), (.55, 1), (-.55, 1), (-1, .55), (-1, -.6))])
        ends = [self.X * s * (half + 2.6 * h) + self.Z * (gap - mid) for s in (1, -1)]
        line = np.concatenate([[ends[0]], bow, [ends[1]]])
        line = rounded(line, 7 * k, self.bend)[0] if self.style != 'scifi' else rounded(line, 10 * k, max(self.bend // 2, 1))[0]
        wide, thick = (5.5, 1.0) if self.style != 'scifi' else (6, 2.5)
        ys = np.linspace(y0, y1, max(int(math.ceil((y1 - y0) / (110 * k))), 1) + 1)
        outs = np.full(line.shape, UP)
        for y in ys:
            kit.sweep('cage', self.box(wide, thick), line + self.P(0, y, mid), ups=outs)
        if self.style == 'scifi':
            at = [(0.97, .3), (.78, .78), (0, 1), (-.78, .78), (-0.97, .3)]
        else:
            at = [(math.cos(a), math.sin(a)) for a in np.radians(np.linspace(-12, 192, 7))]
        for x, z in at:
            n = unit(self.X * x + self.Z * z)
            q = (self.X * x + self.Z * z) * (r - thick * h)
            kit.beam('cage', self.box(thick, 4.0), self.P(0, y0 - 3 * k, mid) + q, self.P(0, y1 + 3 * k, mid) + q, up=n)
            if self.p['couplers'] and self.p['detail']:
                kit.bolt('rivet', [self.P(0, y, mid) + q + n * 1.5 * thick * h for y in ys], n, UP, 1.6 * h)

    def lean(self, half):
        p, k, h, kit = self.p, self.k, self.h, self.kit
        rail = 5 * h
        run = self.reach if self.reach is not None else self.tall / math.tan(math.radians(min(max(p['pitch'], 50), 82)))
        if self.reach is not None:
            self.O = self.O - self.Z * self.reach
        foot, top = self.P(0, 0, run + rail), self.P(0, self.tall, rail)
        d = unit(top - foot)
        far = (90 if p['over'] and (self.plan is not None or self.points is not None) else 12) * k
        long_ = np.linalg.norm(top - foot)
        out = unit(self.Z - (self.Z @ d) * d)
        for s in (-1, 1):
            x = self.X * s * (half + 1.3 * h)
            flare = self.X * s * (5 * k if self.style in ('timber', 'iron') else 0)      # old ones are wider at the foot
            kit.beam('rails', self.rail_section(), foot + x + flare, top + x + d * far, up=out, cut_a=UP)
            if self.style in ('building', 'refinery', 'scifi'):
                kit.beam('bases', self.box(4, 4.5, 0.6), foot + x, foot + x + d * 7 * k, up=out, cut_a=UP)
        gap = p['rungGap'] * k
        n = int((long_ + far - 15 * k) / gap)
        self.rung([foot + d * gap * (i + 1) for i in range(n)], half + (1.3 + (2.5 if self.style in ('timber', 'iron') else 0)) * h)
        self.glow([[foot + self.X * s * (half + 3.9 * h) + d * 12 * k, top + self.X * s * (half + 3.9 * h)] for s in (-1, 1)], self.X)

    def ship(self, half):
        """A steep stair straight up to the wall."""
        p, k, h, kit = self.p, self.k, self.h, self.kit
        run = self.reach if self.reach is not None else self.tall / math.tan(math.radians(min(max(p['pitch'], 45), 80)))
        if self.reach is not None:
            self.O = self.O - self.Z * self.reach
        n = max(int(round(self.tall / (max(p['rungGap'], 15) * 0.8 * k))), 2)
        r, g = self.tall / n, run / n
        foot, top = self.P(0, 0, run + 4 * k), self.P(0, self.tall, 4 * k)
        for s in (-1, 1):
            x = self.X * s * (half + 2 * h)
            self.string(foot + x, top + x, deep=17, cut_a=UP, cut_b=self.Z, out=self.X * s)
            q = [foot + x + UP * r, top + x]
            if p['over'] and (self.plan is not None or self.points is not None):
                end = s * (half + 2 * h)
                q.append(top + x - self.Z * 45 * k + UP * (self.roof(end, -41 * k, self.tall, self.tall + 60 * k) - self.tall))
            if p['rails'] != 'none':
                self.guard(q, high=80, every=170)
        deep = max(min(g * 1.5, 24 * k), 13 * k)
        at = [foot + UP * r * i - self.Z * g * i for i in range(1, n)]
        self.treads(at, half, deep)
        self.steps += n

    # ── stairs ───────────────────────────────────────────────────────────────

    def treads(self, at, half, deep, into=None, across=None, drop=0.0):
        """Identical treads, centred on these points. into is the way you walk."""
        k = self.k
        into = -self.Z if into is None else into
        across = self.X if across is None else across
        kind = self.p['deck']
        at = np.asarray(at, float).reshape(-1, 3)
        if not len(at):
            return

        def draw(q, i=0):                                  # x across, z along the walk
            was, self.kit = self.kit, q
            self.deck((-half, 0, -deep / 2), (half, 0, -deep / 2), (-half, 0, deep / 2), (half, 0, deep / 2), kind, part='treads', key=(7, i), keep=True)
            if kind in ('grating', 'plate'):               # the front edge, folded down
                q.beam('treads', rect_section(4 * k, 0.6 * k), (-half, -2 * k, -deep / 2), (half, -2 * k, -deep / 2))
            if self.style == 'scifi' and self.p['lights']:
                q.beam('lights', rect_section(1.0 * k, 0.5 * k), (-half * 0.92, -2 * k, -deep / 2 - 0.2 * k), (half * 0.92, -2 * k, -deep / 2 - 0.2 * k))
            self.kit = was
        z = into
        x = np.cross(UP, z)
        if kind == 'planks' and self.p['wear'] + self.p['messy'] > 0:
            for i, q in enumerate(at):
                self.kit.stamp(lambda t, i=i: draw(t, i), q, x, UP)
        else:
            self.kit.stamp(draw, at, x, UP)

    def flight(self, left, right, go, n, r, g, into_wall=True):
        """Steps from these two bottom corners. Returns where the two top corners are."""
        k, h = self.k, self.h
        run = g * (n - 1)
        side = unit(left - right)
        half = np.linalg.norm(left - right) / 2
        deep = min(g + 2.5 * k, g * 1.25)
        mid = (left + right) / 2
        self.treads([mid + UP * r * i + go * (g * (i - 1) + g / 2) for i in range(1, n)], half - 0.3 * h, deep, go)
        slope = math.atan2(r, g)
        d = {'building': 18, 'refinery': 22, 'iron': 24, 'timber': 27, 'scifi': 24}[self.style] * h
        # middle of the side: its top edge just above the front of the treads
        down = d / 2 / math.cos(slope) - 2.0 * k
        back = (r - down) / r * g                          # how far before the first step it meets the ground
        for q, s in ((left, side), (right, -side)):
            foot = q + s * 3 * h - go * back
            top = q + s * 3 * h + go * run + UP * (r * n - down)
            if go @ (q - foot) < 0:
                pass
            self.string(foot, top, cut_a=UP, cut_b=go, out=s)
        if self.p['closed']:
            for i in range(1, n + 1):
                q = mid + go * (g * (i - 1) + 0.6 * k) + UP * r * (i - 0.5)
                self.kit.beam('risers', rect_section(r - self.thick(self.p['deck']) - 0.5 * k, 1.0 * h), q - side * half, q + side * half)
        self.steps += n
        up = go * run + UP * r * n
        return left + up, right + up

    def landing(self, corners, feet, key, skirt=True, boards=None):
        """A platform on these four corners (in order round), standing on legs at feet."""
        c = [np.asarray(q, float) for q in corners]
        k, h, kind = self.k, self.h, self.p['deck']
        self.deck(c[0], c[1], c[3], c[2], kind, key=(8, key), keep=True)
        t = self.thick(kind)
        deep = {'building': 12, 'refinery': 16, 'iron': 18, 'timber': 18, 'scifi': 14}[self.style] * h
        mid = sum(c) / 4
        for i in range(4):
            a, b = c[i], c[(i + 1) % 4]
            out = unit(np.cross(b - a, UP))
            out = out if out @ ((a + b) / 2 - mid) > 0 else -out
            in_ = out * 3.3 * h
            e = unit(b - a) * (0 if i % 2 else 6.5 * h)
            self.string(a - in_ + e * 0 - UP * (t + deep / 2) + unit(b - a) * (6.6 * h if i % 2 else 0), b - in_ - UP * (t + deep / 2) - unit(b - a) * (6.6 * h if i % 2 else 0),
                        deep=deep / h, out=out)
        for q in feet:
            q = np.asarray(q, float)
            self.post(q - UP * (t + (deep if self.style != 'iron' else deep)))

    def stair(self):
        p, k, h, kit = self.p, self.k, self.h, self.kit
        shape = p['stairs']
        W, gap = p['stairWidth'] * k, (p['stairGap'] + 6) * k
        self.stand(W / 2, 0)
        if shape == 'spiral':
            return self.spiral()
        H = self.tall
        n = max(int(round(H / (max(p['riser'], 8) * k))), 2)
        r, g = H / n, p['going'] * k
        most = max(int(p['flight']), 3)
        m = max(int(math.ceil(n / most)), 1)
        if shape != 'straight':
            m = max(m, 2)
        if self.points is not None:
            shape, gap = 'straight', 0.0
            room = self.reach - (m - 1) * W
            if room < (n - m) * 12 * k:
                m, room = 1, self.reach
            g = max(room / max(n - m, 1), 2 * k)
            self.X, self.Z = -self.Z, self.X               # straight from one to the other
        m = min(m, max(n // 2, 1))
        each = [n // m + (1 if i < n % m else 0) for i in range(m)]
        lane = 12 * h + 4 * k                              # between two flights side by side
        # walked out flat first, then moved to where it belongs
        left = np.array([0.0, 0.0])
        go = np.array([1.0, 0.0]) if shape != 'corner' else np.array([0.0, -1.0])
        turn = lambda q: np.array([-q[1], q[0]])           # towards +z when going +x: away from the wall
        right = left - turn(go) * W
        wall_last = True
        if shape == 'switch' and m % 2 == 0:
            go = -go                                       # so the last flight ends beside the wall
            right = left - turn(go) * W
        y, flights, landings, lpath, rpath, broken = 0.0, [], [], [[]], [[]], False
        for i, c in enumerate(each):
            run = g * (c - 1)
            flights.append((left, right, go, c, y))
            lpath[-1] += [(left, y + r), (left + go * run, y + r * c)]
            rpath[-1] += [(right, y + r), (right + go * run, y + r * c)]
            y += r * c
            left, right = left + go * run, right + go * run
            if i == m - 1:
                break
            if shape == 'straight' or (shape == 'corner' and i > 0):
                D = W
                landings.append(([left, left + go * D, right + go * D, right], y, [0, 1, 2, 3] if i == -1 else [1, 2, 0, 3]))
                left, right = left + go * D, right + go * D
                lpath[-1].append((left - go * g, y))
                rpath[-1].append((right - go * g, y))
            elif shape == 'switch':
                s = turn(go)                               # the way it turns: to the left
                far = left + s * (W + lane)
                landings.append(([right, right + go * W, far + go * W, far], y, [0, 1, 2, 3]))
                lpath[-1] += [(left + go * g, y), (left + go * g + s * lane, y)]
                rpath[-1] += [(right + go * W, y), (far + go * W, y), (far + go * g, y)]
                left, right, go = left + s * lane, far, -go
            else:                                          # up to the wall, then along it
                s = turn(go)
                landings.append(([right, right + go * W, left + go * W, left], y, [0, 1, 2, 3]))
                lpath.append([])
                rpath[-1] += [(right + go * W, y), (left + go * (W) - s * g, y)]
                left, right, go = left, left + go * W, s
        wall = self.plan is not None
        T = p['topDeck'] * k
        ends = ([], [])
        if T > 10 * k:
            # the top landing, open to the wall or straight ahead
            s = turn(go)
            q0, q1 = left, right
            wide = None
            landings.append(([q1, q1 + go * T, q0 + go * T, q0], y, [0, 1, 2, 3]))
            inner_left = shape != 'corner' and go[0] < 0 or False
            # which side is the wall on? it's the one with the smaller z
            near_left = q0[1] < q1[1]
            far_, near = (right, left) if near_left else (left, right)
            fp = rpath if near_left else lpath
            if wall:
                fp[-1] += [(far_ + go * T, y), (near + go * T, y)]
            else:
                fp[-1] += [(far_ + go * T, y)]
                (lpath if near_left else rpath)[-1] += [(near + go * T, y)]
        pts = np.array([q for f in flights for q in (f[0], f[1])] + [q for c, _, _ in landings for q in c])
        shift = np.array([-(pts[:, 0].min() + pts[:, 0].max()) / 2, gap - pts[:, 1].min()])
        if self.points is not None:
            shift = np.array([0.0, 0.0]) + [0, W / 2 - 0.0]
            shift = -(flights[0][0] + flights[0][1]) / 2
        if p['topDeck'] * k > 10 * k and wall and shape != 'switch':
            pass
        at = lambda q, y: self.P(q[0] + shift[0], y, q[1] + shift[1])
        way = lambda q: self.X * q[0] + self.Z * q[1]
        for a, b, d, c, y0 in flights:
            self.flight(at(a, y0), at(b, y0), way(d), c, r, g)
        for i, (c, y0, _) in enumerate(landings):
            q = [at(x, y0) for x in c]
            mid = sum(q) / 4
            # legs just inside the corners, and never through a flight below
            feet = [x + (mid - x) / max(np.linalg.norm(mid - x), 1e-9) * 9 * h for x in q]
            feet = [x for x in feet if not self.crosses(x, flights, at, way, r, g, y0, W)]
            self.landing(q, feet, i)
        if p['rails'] != 'none':
            for side, paths in enumerate((lpath, rpath)):
                for path in paths:
                    # a wall-side rail can be left off, where the wall does the job
                    if len(path) < 2:
                        continue
                    if p['rails'] == 'one' and (wall or shape in ('switch',)):
                        bits, now = [], []
                        for (q0, y0), (q1, y1) in zip(path[:-1], path[1:]):
                            near = max(q0[1], q1[1]) + shift[1] < gap + 5 * k
                            if near:
                                bits.append(now)
                                now = []
                            else:
                                now = now or [(q0, y0)]
                                now.append((q1, y1))
                        paths_ = [b for b in bits + [now] if len(b) > 1]
                        back = max(19 * k - gap, 0) if wall else 0     # rounded ends stop short of the wall
                        for b in paths_:
                            for i, j in ((0, 1), (-1, -2)):
                                (q0, y0), q1 = b[i], b[j][0]
                                if back and abs(q0[1] + shift[1] - gap) < 1 * k and q1[1] > q0[1] + 2 * back:
                                    b[i] = (q0 + unit(q1 - q0) * back, y0)
                    else:
                        paths_ = [path]
                    for q in paths_:
                        # the rail stands on the side pieces, just outside the treads
                        self.guard(self._widen([at(a, y0) for a, y0 in q], side, 3 * h), every=115, toe=False, up_from=8 * k if self.style != 'timber' else 14 * k)

    def _widen(self, path, side, by):
        """Move a walked edge outwards, onto the stringer."""
        q = np.array(path)
        out = q.copy()
        flat = q * [1, 0, 1]
        for i in range(len(q)):
            push = np.zeros(3)
            for a, b in ((i - 1, i), (i, i + 1)):
                if a < 0 or b >= len(q):
                    continue
                d = flat[b] - flat[a]
                if np.linalg.norm(d) < 1e-6 * self.k:
                    continue
                n = np.cross(unit(d), UP)
                n = n * self._hand(side)
                if not np.linalg.norm(push) or push @ n < 0.9:
                    push = push + n
            out[i] = q[i] + push * by
        return out

    def _hand(self, side):
        # +1 or -1: X, up and Z may be a mirror image when flipped
        mirrored = np.cross(self.X, UP) @ self.Z < 0
        return (1 if side else -1) * (-1 if mirrored else 1)

    def crosses(self, q, flights, at, way, r, g, top, W):
        """Would a leg at q come down through a flight?"""
        for a, b, d, c, y0 in flights:
            if y0 + r * c > top + self.k * 5:
                continue
            o, go, side = at(a, 0), way(d), way(unit(b - a))
            u, v = (q - o) @ go, (q - o) @ side
            if -20 * self.k < u < g * (c - 1) - 2 * self.k and -12 * self.k < v < W + 12 * self.k:
                return True
        return False

    def spiral(self):
        p, k, h, kit = self.p, self.k, self.h, self.kit
        H = self.tall
        col = {'building': 5, 'refinery': 7, 'iron': 6, 'timber': 8, 'scifi': 10}[self.style] * h
        R = p['stairWidth'] * k + col
        n = max(int(round(H / (max(p['riser'], 8) * k))), 3)
        r = H / n
        step = p['going'] * k / (0.66 * R)
        step = max(step, 2 * math.pi * r / (205 * k))      # never less than head height between turns
        step = min(step, math.radians(40))
        gap = p['stairGap'] * k if self.plan is not None else 0.0
        mid = self.P(0, 0, R + 4 * h + gap)
        if self.points is not None:
            mid = self.P(0, 0, 0)
        X, Z = self.X, self.Z
        # it ends square to the wall: the last step's far edge lies along +X
        last = 0.0
        way = lambda a: X * math.cos(a) + Z * math.sin(a)
        ang = lambda i: last + (n - i) * step              # back edge of step i
        self.kit.beam('posts', round_section(col, self.sides * 2) if self.style != 'scifi' else rect_section(2 * col, 2 * col, 0.6 * col), mid, mid + UP * (H + 100 * k), up=X)
        kit.beam('bases', round_section(col * 2.4, self.sides * 2), mid, mid + UP * 1.5 * k, up=X)
        if self.style == 'iron':
            kit.stamp(lambda q: _ball(q, 'posts', col * 1.35), mid + UP * (H + 100 * k + col), X, UP)
        kind = p['deck']
        thick = {'planks': 4.5 * h, 'panel': 4 * h}.get(kind, 0.9 * h)
        lap = min(2.5 * k / (0.66 * R), 0.15 * step)
        m = (2, 3, 6)[p['detail']]

        sign = 1 if np.cross(X, UP) @ Z > 0 else -1        # which way round the angle goes

        def draw(q):                                       # local: x is the middle of the tread
            a = np.linspace(-step / 2 - lap, step / 2, m + 1)
            outer = np.column_stack([np.cos(a), sign * np.sin(a)]) * R
            inner = np.column_stack([np.cos(a[[-1, 0]]), sign * np.sin(a[[-1, 0]])]) * col * 1.15
            ring = np.concatenate([outer, inner])
            q.plate('treads', (0, -thick / 2, 0), (1, 0, 0), (0, 0, 1), ring, thick)
            q.beams += 1
            if kind in ('grating', 'plate'):
                for s in (0, -1):
                    c, e = ring[0 if s == 0 else m], ring[-1 if s == 0 else m + 1]
                    q.beam('treads', rect_section(4 * k, 0.6 * k), (c[0], -thick - 2 * k, c[1]), (e[0], -thick - 2 * k, e[1]))
            q.beam('posts', round_section(col * 1.25, self.sides * 2), (0, -min(r * 0.9, 12 * k), 0), (0, 0, 0), up=(1, 0, 0))
            if self.style == 'scifi' and p['lights']:
                c, e = ring[0] * 0.95, ring[-1] * 1.6
                q.beam('lights', rect_section(1.0 * k, 0.5 * k), (c[0], -thick / 2, c[1]), (e[0], -thick / 2, e[1]))
        at, xs = [], []
        for i in range(1, n):
            a = ang(i) - step / 2
            at.append(mid + UP * r * i)
            xs.append(way(a))
        kit.stamp(draw, at, xs, UP)
        self.steps += n
        # top platform: a square from the column to the wall
        c = [mid + X * 0, mid + X * R, mid + X * R - Z * (R + (gap + 4 * h if self.plan is not None else 0)), mid - Z * (R + (gap + 4 * h if self.plan is not None else 0))]
        c = [q + UP * H for q in c]
        self.deck(c[0] - Z * 0, c[1], c[3], c[2], kind, key=(9,), keep=True)
        t = self.thick(kind)
        for a, b, o in ((c[0], c[1], Z), (c[1], c[2], X), (c[3], c[0], -X)):
            self.string(a - o * 3.2 * h - UP * (t + 6 * h), b - o * 3.2 * h - UP * (t + 6 * h), deep=12, out=o)
        self.post(c[2] - X * 8 * h + Z * 14 * h - UP * (t + 12 * h))     # its base plate clear of the wall
        if p['rails'] != 'none':
            fine = max(int(math.ceil(step / math.radians((20, 11, 6)[p['detail']]))), 1)
            a = np.linspace(ang(1) , last, (n - 1) * fine + 1)
            y = r + (ang(1) - a) / step * r
            rim = np.array([mid + way(q) * (R - 2 * h) + UP * min(v, H) for q, v in zip(a, y)])
            self.helix(rim, n, step, r, mid, way, R, ang)
            self.guard([c[1] - X * 3 * h, c[2] - X * 3 * h], every=110)
            self.guard([c[0] - X * 0 - Z * col, c[3]], every=110)

    def helix(self, rim, n, step, r, mid, way, R, ang):
        """The curved handrail, its posts, and the outside edge."""
        k, h, kit, style = self.k, self.h, self.kit, self.style
        high = 95 * k
        piped = style in ('building', 'refinery')
        sec = self.tube(2.1) if piped or style == 'iron' else self.box(5, 7, 1.2) if style == 'scifi' else self.box(5, 7, 0.6)
        kit.sweep('handrails', sec, rim + UP * high, ups=UP if not piped else None)
        if piped:
            kit.sweep('handrails', self.tube(1.7), rim + UP * high * 0.55)
        each = {'iron': (1, 2, 3)[self.p['detail']], 'timber': 1}.get(style, 1)
        at = [mid + way(ang(i) - step * (j + 0.5) / each) * (R - 2 * h) + UP * r * i for i in range(1, n) for j in range(each)]
        rise = [high + r * (j + 0.5) / each for i in range(1, n) for j in range(each)]
        thin = {'iron': 0.9, 'building': 1.7, 'refinery': 1.7, 'timber': 2.2, 'scifi': 1.8}[style]
        for q, t in zip(at, rise):
            kit.beam('handrails', self.tube(thin), q - UP * 1 * k, q + UP * (t - 1 * k))
        if style == 'scifi' and self.p['lights']:
            kit.sweep('lights', rect_section(0.8 * k, 2.4 * h), rim + UP * (high - 3.0 * h), ups=UP)

    # ── running it ───────────────────────────────────────────────────────────

    def run(self):
        kind = self.p['kind']
        if kind == 'scaffold':
            if self.plan is None:
                raise AccessGenError('Select the object to put scaffolding round.')
            import accessGen_scaffold
            accessGen_scaffold.Scaffold(self).run()
        else:
            if self.p['wear'] > 0:                         # made new first, to see where it could be knocked
                import accessGen_wear
                new = _Build(dict(self.p, wear=0.0, uvMode='tile'), None, self.picked, self.points)
                new.plan = self.plan
                new = new.run()[0]
                spots = np.concatenate([new[q].verts for q in ('handrails', 'rails', 'cage', 'stringers', 'rungs', 'treads') if q in new])
                pick = self.kit.dice(64).integers(0, len(spots), 4 + int(np.ptp(spots, axis=0).sum() / (110 * self.k)))
                self.kit.wear = accessGen_wear.Wear(self, spots[pick], 0.8)
            {'ladder': self.ladder, 'stairs': self.stair}[kind]()
        self.count()
        parts = self.kit.finish(self.p['uvMode'])
        if self.kit.wear is not None:
            self.kit.wear.bend(parts)
        info = dict(kind=kind, rungs=self.rungs, steps=self.steps, levels=self.levels, bays=self.bays, lost=self.lost,
                    height=round(self.tall / self.k, 2), pieces=self.kit.beams, fixings=self.kit.bolts, faces=sum(m.faces for m in parts.values()))
        return parts, info


def build(params, surface=None, picked=None, points=None):
    """Make it. Returns ({part: Mesh}, info)."""
    return _Build(params, surface, picked, points).run()
