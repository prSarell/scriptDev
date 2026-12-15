"""accessGen_scaffold -- scaffolding that follows an object's outline and height.

The outline is moved out by the gap, then divided into bays. A frame is a pair of
uprights, one near the wall and one away from it; a bay is what's between two
frames. Square corners get a bay of their own.
"""
import math

import numpy as np

from modelKit_beams import UP, rect_section, round_section, spread, subtract
from panelGen_surface import cross2, unit

# sizes: uprights, rails along, rails across, braces. side: how far rails sit off the uprights
LOOKS = {
    'building': dict(post=2.4, along=2.4, across=2.4, brace=2.4, side=1, over=14),
    'refinery': dict(post=2.6, along=2.1, across=2.1, brace=1.9, side=0, over=0),
    'iron': dict(post=5.2, along=4.2, across=3.4, brace=3.4, side=1, over=26),
    'timber': dict(post=5.0, along=2.4, across=2.4, brace=2.0, side=1, over=10),
    'scifi': dict(post=4.5, along=3.0, across=2.5, brace=2.2, side=0, over=0),
}


class _Frame(object):
    def __init__(self, inner, outer, along):
        self.i, self.o, self.d = inner, outer, along       # plan points, and the way the wall runs


class _Bay(object):
    def __init__(self, a, b, n, run, corner=False):
        self.a, self.b, self.n, self.run, self.corner = a, b, n, run, corner
        self.m, self.way_up = 1, False


class Scaffold(object):

    def __init__(self, job):
        self.j, self.p, self.k, self.h, self.kit, self.plan = job, job.p, job.k, job.h, job.kit, job.plan
        self.style = job.style
        self.look = {a: b * (self.h if a != 'side' else 1) for a, b in LOOKS[self.style].items()}
        self.W, self.gap = self.p['deckWidth'] * self.k, self.p['wallGap'] * self.k
        self.lift = self.p['lift'] * self.k
        self.base = self.plan.base + self.p['bottom'] * self.k
        self.t = job.thick(self.p['deck'])
        self.open, self.gaps, self.grow = set(), {}, None  # unfloored (bay, level)s, and gaps in the rails

    # ── setting it out ───────────────────────────────────────────────────────

    def set_out(self):
        tol = 22 * self.k
        edges = self.j.edges(close=self.gap + self.W + 12 * self.k, tol=tol)
        loops = self.j.loops
        use = {(e[0], e[1]): e for e in edges}
        self.chains, run = [], 0
        for n, loop in enumerate(loops):
            m = len(loop)
            d = np.array([unit(loop[(i + 1) % m] - loop[i]) for i in range(m)])
            out = np.stack([d[:, 1], -d[:, 0]], 1)
            push = np.array([self.plan.bulge(loop[i], loop[(i + 1) % m], tol) for i in range(m)]) + self.gap

            def corner(i, far):
                """Where the moved-out edges either side of corner i meet."""
                a, b = (i - 1) % m, i
                c = cross2(d[a], d[b])
                pa, pb = loop[i] + out[a] * (push[a] + far), loop[i] + out[b] * (push[b] + far)
                if abs(c) < 0.05:
                    return (pa + pb) / 2
                at = pa + d[a] * cross2(pb - pa, d[b]) / c
                off = at - loop[i]
                most = 2.5 * (max(push[a], push[b]) + far)
                return loop[i] + off * min(1, most / max(np.linalg.norm(off), 1e-9))

            inner, outer = np.array([corner(i, 0) for i in range(m)]), np.array([corner(i, self.W) for i in range(m)])
            turn = np.array([math.atan2(cross2(d[i - 1], d[i]), d[i - 1] @ d[i]) for i in range(m)])
            square = np.degrees(turn) > 50
            whole = [(n, i) in use and np.linalg.norm(use[n, i][3] - use[n, i][2]) > 0.97 * np.linalg.norm(loop[(i + 1) % m] - loop[i]) for i in range(m)]
            has = [(n, i) in use for i in range(m)]
            # whether the scaffold carries on round the corner at the start of each edge
            carry = [has[i] and has[i - 1] and self._near(use[n, i][2], loop[i]) and self._near(use[n, (i - 1) % m][3], loop[i]) for i in range(m)]
            first = next((i for i in range(m) if has[i] and not carry[i]), 0 if all(has) else None)
            if first is None:
                continue
            chain, closed = [], all(carry)
            for s in range(m):
                i = (first + s) % m
                if not has[i]:
                    chain = self._close(chain, False)
                    continue
                nxt = (i + 1) % m
                on = carry[nxt]
                start = (_Frame(inner[i], inner[i] + out[i] * self.W, d[i]) if square[i] else _Frame(inner[i], outer[i], d[i])) \
                    if carry[i] else self._free(use[n, i][2], d[i], out[i], push[i], inner[i], carry[i], -1)
                end = (_Frame(inner[nxt], inner[nxt] + out[i] * self.W, d[i]) if square[nxt] else _Frame(inner[nxt], outer[nxt], d[i])) \
                    if on else self._free(use[n, i][3], d[i], out[i], push[i], inner[nxt], on, 1)
                if carry[i] and chain and not square[i]:
                    start = chain[-1].b                    # the very same frame
                run += 1
                chain += self._bays(start, end, d[i], out[i], run)
                if on and square[nxt]:
                    e2 = _Frame(inner[nxt] + out[nxt] * self.W, outer[nxt], d[i])
                    chain.append(_Bay(chain[-1].b, e2, out[i], run, corner=True))
                if not on:
                    chain = self._close(chain, False)
            self._close(chain, closed)
        if not self.chains:
            raise self.error('There is no room for scaffolding there.')

    def error(self, text):
        import accessGen_core
        return accessGen_core.AccessGenError(text)

    def _near(self, a, b):
        return np.linalg.norm(a - b) < 40 * self.k

    def _free(self, at, d, out, push, corner, on, sign):
        q = at + out * push
        return _Frame(q, q + out * self.W, d)

    def _close(self, chain, closed):
        if chain:
            self.chains.append((chain, closed))
        return []

    def _bays(self, start, end, d, n, run):
        """Divide a straight stretch evenly."""
        o = start.i
        s0, s1 = max((q - o) @ d for q in (start.i, start.o)), min((q - o) @ d for q in (end.i, end.o))
        long_ = (end.i - o) @ d
        count = max(int(round(long_ / (self.p['bay'] * self.k))), 1)
        if count > 400:
            raise self.error('That needs hundreds of bays. Make them longer, or check Scale.')
        frames = [start]
        if s1 - s0 > 0.5 * self.p['bay'] * self.k:
            for f in np.linspace(min(s0, 0) if s0 < 1e-6 else s0, s1, count + 1)[1:-1]:
                q = o + d * f
                frames.append(_Frame(q, q + n * self.W, d))
        frames.append(end)
        return [_Bay(a, b, n, run) for a, b in zip(frames, frames[1:])]

    def levels(self):
        """How many lifts each bay needs to reach the top of what's behind it."""
        p, k = self.p, self.k
        most = 1
        for chain, closed in self.chains:
            for b in chain:
                if b.corner:
                    continue
                mid = (b.a.i + b.b.i) / 2
                half = np.linalg.norm(b.b.i - b.a.i) / 2
                top = self.plan.height(mid, unit(b.b.i - b.a.i), b.n, max(half - 10 * k, 5 * k), self.gap + 130 * k) if p['fit'] else None
                tall = (self.plan.top if top is None else top) - self.base if p['fit'] else p['height'] * k
                if p['fit'] and not p['follow']:
                    tall = self.plan.top - self.base
                b.m = int(p['levels']) or max(int(math.ceil((tall - 130 * k) / self.lift - 0.05)), 1)
        if self.grow and not int(p['levels']):
            self.grow.heights()
        for chain, closed in self.chains:
            most = max([most] + [b.m for b in chain if not b.corner])
            for i, b in enumerate(chain):                  # a corner matches the lower side
                if b.corner:
                    near = [chain[i - 1].m] + ([chain[(i + 1) % len(chain)].m] if closed or i + 1 < len(chain) else [])
                    b.m = min(near)
        if most * self.lift > 400 * self.lift:
            raise self.error('That is hundreds of levels. Make each one taller, or check Scale.')
        self.j.levels = most
        self.j.tall = most * self.lift

    # ── drawing ──────────────────────────────────────────────────────────────

    def w(self, q, y):
        return self.plan.world(np.asarray(q, float), y)

    def bar(self, part, r, a, b, up=UP):
        """One member, in whatever the style makes them from."""
        s, kit = self.style, self.kit
        if s == 'timber':
            deep = {'standards': r, 'braces': 2.6 * r}.get(part, 3.0 * r)
            sec = rect_section(2 * deep, 2 * r, 0.4 * self.h if self.p['detail'] else 0)
        elif s == 'scifi':
            deep = {'standards': r, 'braces': 1.2 * r}.get(part, 1.7 * r)
            sec = rect_section(2 * deep, 2 * r, 0.5 * r if self.p['detail'] else 0)
        else:
            sec = round_section(r, self.j.sides)
        bow = None
        if s == 'iron' and part in ('ledgers', 'transoms', 'braces', 'standards'):     # poles are never quite straight
            d = self.kit.dice(21, int(np.abs(a).sum() * 10 / self.k) % 99991, int(np.abs(b).sum() * 10 / self.k) % 99991)
            v = d.uniform(-1, 1, 3)
            e = unit(b - a)
            bow = (v - (v @ e) * e) * min(0.006 * np.linalg.norm(b - a), 3 * self.k)
        return kit.beam(part, sec, a, b, up=up, bow=bow)

    def run(self):
        self.set_out()
        if self.p['grown'] > 0:
            import accessGen_grow
            self.grow = accessGen_grow.Growth(self)
        self.levels()
        self.pick_way_up()
        if self.grow:
            self.grow.openings()
            self.grow.plan_all()
        if self.p['wear'] > 0:
            import accessGen_wear
            self.kit.wear = accessGen_wear.Wear(self.j, accessGen_wear.along_levels(self), 0.45, accessGen_wear.Joints(self))
        self.uprights()
        self.joints = []
        for chain, closed in self.chains:
            for i, b in enumerate(chain):
                nxt = chain[(i + 1) % len(chain)] if closed or i + 1 < len(chain) else None
                prv = chain[i - 1] if closed or i else None
                self.bay(b, i, prv, nxt)
                self.j.count()
            self.along(chain)
            if self.p['guards']:
                self.rails(chain, closed)
        self.clamps()
        if self.p['ties']:
            self.ties()
        if self.grow:
            self.grow.draw()
        self.j.bays = sum(len(c) for c, _ in self.chains)

    def pick_way_up(self):
        """Which bay the ladders or stairs go in: the nearest good one to Position."""
        self.up = None
        if self.p['access'] == 'none':
            return
        bays = [b for c, _ in self.chains for b in c]
        long_ = np.array([np.linalg.norm(b.b.o - b.a.o) if not b.corner else 0 for b in bays])
        high = max(b.m for b, q in zip(bays, long_) if q or len(bays) == 1)
        good = [i for i, b in enumerate(bays) if long_[i] >= min(170 * self.k, long_.max() - 1e-6) and b.m == high and not b.corner]
        if not good:
            return
        want = self.p['position'] / 100 * (len(bays) - 1)
        self.up = bays[min(good, key=lambda i: abs(i - want))]
        self.up.way_up = True

    def top_of(self, m):
        return self.base + m * self.lift

    def uprights(self):
        """Every upright once, as high as the tallest bay it belongs to."""
        self.posts = {}
        for chain, _ in self.chains:
            for b in chain:
                for f in (b.a, b.b):
                    for q, inner in ((f.i, True), (f.o, False)):
                        key = tuple(np.round(q / (2 * self.k)).astype(int))
                        key = next((c for c in [(key[0] + i, key[1] + j) for i in (0, -1, 1) for j in (0, -1, 1)] if c in self.posts), key)
                        was = self.posts.setdefault(key, [q, 0, f.d, True])
                        was[1] = max(was[1], b.m)
                        was[3] = was[3] and inner
        if len(self.posts) > 4000:
            raise self.error('That needs thousands of uprights. Make the bays longer, or check Scale.')
        r, k, h = self.look['post'], self.k, self.h
        self.rail_high = 100 * k
        at, dirs = [], []
        for n, (q, m, d, inner) in enumerate(self.posts.values()):
            top = self.top_of(m) + ((0 if inner else self.rail_high) + (8 if self.style != 'iron' else 30) * k if self.p['guards'] or not inner else 10 * k)
            lean = np.zeros(2)
            if self.p['messy']:
                lean = self.kit.dice(22, n).uniform(-1, 1, 2) * self.p['messy'] * 1.5 * k
            self.bar('standards', r, self.w(q, self.base + 1.5 * k), self.w(q + lean, top), up=self.plan.way(d))
            at.append(self.w(q, self.base))
            dirs.append(self.plan.way(d))
            if self.style == 'scifi':
                self.kit.beam('couplers', rect_section(2.5 * r, 2.5 * r, 0.5 * r), self.w(q, top), self.w(q, top + 3 * k), up=self.plan.way(d))
                if self.p['lights'] and not inner:
                    n_ = np.cross(UP, self.plan.way(d))
                    n_ = n_ * (1 if n_ @ self.plan.way([d[1], -d[0]]) > 0 else -1)
                    self.kit.beam('lights', rect_section(0.8 * k, 0.5 * r), self.w(q, self.base + 30 * k) + n_ * (r + 0.1 * k), self.w(q, top - 10 * k) + n_ * (r + 0.1 * k), up=n_)

        sole = min(26 * h, max(self.gap, 14 * h))          # boards stop short of the wall at inside corners

        def foot(kit):
            if self.style in ('building', 'timber', 'iron'):
                kit.beam('decks', rect_section(22 * h, 4 * k, 0.3 * k), (-sole, 0, 0), (sole, 0, 0), up=(0, 0, 1))
            if self.style in ('building', 'refinery', 'scifi'):
                w = {'building': 15, 'refinery': 18, 'scifi': 24}[self.style] * h
                kit.beam('bases', rect_section(w, w, 0.1 * w if self.style == 'scifi' else 0), (0, 2 * k if self.style == 'building' else 0, 0), (0, 3 * k, 0), up=(1, 0, 0))
                kit.beam('bases', round_section(1.5 * r if self.style != 'scifi' else 1.8 * r, self.j.sides), (0, 3 * k, 0), (0, 12 * k, 0), up=(1, 0, 0))
        self.foot = lambda at, dirs: self.kit.stamp(foot, np.array(at) + UP * (2 * k if self.style in ('building', 'timber', 'iron') else 0), dirs, UP)
        self.foot(at, dirs)

    def along(self, chain):
        """Rails along the walls: one long piece for each straight stretch at each level."""
        look, k = self.look, self.k
        r, side = look['along'], look['side'] * (look['post'] + look['along'])
        runs = {}
        for b in chain:
            runs.setdefault(b.run, []).append(b)
        for run, bays in runs.items():
            n = bays[0].n
            for out in (False, True):
                use = bays if out else [b for b in bays if not b.corner]
                for lev in range(0, max(b.m for b in use) + 1 if use else 0):
                    now = []
                    for b in use + [None]:
                        if b is not None and b.m >= lev:
                            now.append(b)
                            continue
                        if now:
                            a, c = (now[0].a.o, now[-1].b.o) if out else (now[0].a.i, now[-1].b.i)
                            if np.linalg.norm(c - a) > 10 * k:
                                off = n * side * (-1 if out else 1)
                                ext = unit(c - a) * look['over']
                                y = self.rail_y(lev)
                                # past the ends where there's something to hold on to
                                e0, e1 = ext, ext
                                if not out:
                                    e0 = e1 = unit(c - a) * min(look['over'], self.gap * 0.5)
                                self.bar('ledgers', r, self.w(a + off - e0, y), self.w(c + off + e1, y))
                        now = []

    def rail_y(self, lev):
        if lev == 0:
            return self.base + 22 * self.k
        deep = {'timber': 3.0, 'scifi': 1.7}.get(self.style, 1.0)
        return self.top_of(lev) - self.t - (2 * self.look['across'] * deep if self.look['side'] else 0) - self.look['along'] * deep

    def bay(self, b, index, prv, nxt):
        p, k, look, j = self.p, self.k, self.look, self.j
        A, B, O0, O1 = b.a.i, b.b.i, b.a.o, b.b.o
        d, n = unit(O1 - O0), b.n
        deep = {'timber': 3.0, 'scifi': 1.7}.get(self.style, 1.0)
        side = look['side'] * (look['post'] + look['across'])
        long_ = np.linalg.norm(O1 - O0)
        key = (b.run, index)
        for lev in range(0, b.m + 1):
            top = self.top_of(lev)
            # across, at this frame and between
            y = (top - self.t - look['across'] * deep) if lev else self.rail_y(0) + look['side'] * 2 * look['along'] * deep
            ends = [(A, O0, side)] if prv is None or prv.m < lev or not prv.corner else []
            if not ends and prv is not None:
                ends = [(A, O0, side)]
            if nxt is None or nxt.m < lev:
                ends.append((B, O1, -side))
            for q0, q1, off in ends:
                e = unit(q1 - q0) * look['over']
                e0 = unit(q1 - q0) * min(look['over'], self.gap * 0.6)
                self.bar('transoms', look['across'], self.w(q0 + d * off - e0, y), self.w(q1 + d * off + e, y))
                if lev:
                    self.joints += [(q0, d, n, y), (q1, d, n, y)]
            if lev and not b.corner and look['side']:
                m = max(int(math.ceil(long_ / (125 * k))), 1)
                for f in np.arange(1, m) / m:
                    a, c = A + (B - A) * f, O0 + (O1 - O0) * f
                    e = unit(c - a) * look['over'] * 0.5
                    self.bar('transoms', look['across'], self.w(a - e * 0.5, y), self.w(c + e, y))
            if not lev:
                continue
            if self.has(b, lev):
                holes = self.ladder_hole(b, lev, long_) if b.way_up and self.up_kind == 'ladder' else []
                # clear of the uprights either side
                i_, o_ = (n * (look['post'] + 1.5 * k), -n * (look['post'] + 1.5 * k))
                q = [A + i_, B + i_, O0 + o_, O1 + o_]
                if b.corner:                               # boards run on from the side before
                    q = [A + i_, B + i_, O0 + o_, O1 + o_]
                    q[1], q[3] = q[1] - d * (look['post'] + 1 * k), q[3] - d * (look['post'] + 1 * k)
                if not look['side']:
                    trim = d * 0.5 * k
                    q = [q[0] + trim, q[1] - trim, q[2] + trim, q[3] - trim]
                j.deck(*[self.w(x, top) for x in q], p['deck'], holes=holes, key=(24, b.run, index, lev))
            if p['guards'] and self.has(b, lev):
                self.guards(b, lev, prv, nxt, key)
        self.braces(b, index, d, n, long_)
        if b.way_up:
            self.ladders(b, long_) if self.up_kind == 'ladder' else self.stairs(b, d, long_)
        if p['netting']:
            self.net(b, n, d, key)
            if b.corner:
                self.net(b, d, -n, key + (1,), end=True)

    def guards(self, b, lev, prv, nxt, key):
        sides = []
        stair = b.way_up and self.up_kind == 'stairs'
        if not stair:
            sides.append((b.a.o, b.b.o, b.n))
        d = unit(b.b.o - b.a.o)
        if b.corner:
            sides.append((b.b.i, b.b.o, d))                # the far side looks out too
        else:
            if nxt is None or nxt.m < lev or (id(nxt), lev) in self.open:
                sides.append((b.b.i, b.b.o, d))
        if prv is None or prv.m < lev or (id(prv), lev) in self.open:
            sides.append((b.a.i, b.a.o, -d))
        if b.corner and nxt is None:
            pass
        top, k, look, style = self.top_of(lev), self.k, self.look, self.style
        for s, (q0, q1, out) in enumerate(sides):
            if b.corner and s == 1:                        # run on from the corner, opening onto the next side
                q0, q1 = b.b.i, b.b.o
            off = -out * look['side'] * (look['post'] + look['along'])
            if out is not b.n and not (b.corner and s == 1 and nxt is not None and self.guarded(nxt, lev)):
                for high in (50, 100):                     # the ends; rails along the sides run right through
                    self.rail(q0 + off, q1 + off, top + high * k, high == 50)
            if style == 'scifi':
                a, c = self.w(q0 + off, top), self.w(q1 + off, top)
                g = unit(c - a) * (look['post'] + 3 * k)
                self.kit.beam('panels', rect_section(48 * k, 1 * self.h, 0.2 * k), a + g + UP * 50 * k, c - g + UP * 50 * k)
                if self.p['lights']:
                    self.kit.beam('lights', rect_section(0.8 * k, 2 * self.h), a + g + UP * (100 * k - 2.8 * self.h), c - g + UP * (100 * k - 2.8 * self.h))
            thick = 0.5 if style in ('refinery', 'scifi') else 3.2
            in_ = -out * (look['post'] + thick * self.h / 2 + 0.2 * k)
            for u, v in self.split(q0 + in_, q1 + in_, lev) if out is b.n else ((q0 + in_, q1 + in_),):
                self.kit.beam('toeboards', rect_section(15 * k, thick * self.h, 0.3 * k if thick > 1 and self.p['detail'] else 0),
                              self.w(u, top + 7.7 * k), self.w(v, top + 7.7 * k))

    def has(self, b, lev):
        """Is there a floor here?"""
        return (b.m >= lev if self.p['decked'] == 'all' else b.m == lev) and (id(b), lev) not in self.open

    def split(self, a, c, lev):
        """A line along the outside, less any gaps for getting on to something."""
        d, long_ = unit(c - a), np.linalg.norm(c - a)
        spans = [(0.0, long_)]
        for q, half in self.gaps.get(lev, ()):
            if abs(cross2(d, q - a)) < 40 * self.k:
                at = (q - a) @ d
                spans = subtract(spans, [(at - half, at + half)])
        return [(a + d * s, a + d * t) for s, t in spans if t - s > 8 * self.k]

    def guarded(self, b, lev):
        return self.has(b, lev) and not (b.way_up and self.up_kind == 'stairs')

    def rail(self, q0, q1, y, middle=False):
        style, h = self.style, self.h
        if style == 'scifi':
            if middle:                                     # panels do that job
                return
            sec = rect_section(5 * h, 6 * h, 1 * h)
        elif style == 'timber':
            sec = rect_section(10 * h, 2.8 * h, 0.3 * h)
        else:
            sec = round_section(3.0 * h if style == 'iron' else self.look['along'], self.j.sides)
        self.kit.beam('guards', sec, self.w(q0, y), self.w(q1, y))

    def rails(self, chain, closed):
        """Guard rails along the outside, one piece for as far as they go."""
        k, look = self.k, self.look
        runs = {}
        for i, b in enumerate(chain):
            runs.setdefault(b.run, []).append((i, b))
        for run, bays in runs.items():
            n = bays[0][1].n
            off = -n * look['side'] * (look['post'] + look['along'])
            first = bays[0][0]
            prv = chain[first - 1] if first or closed else None
            for lev in range(1, max(b.m for _, b in bays) + 1):
                for r, high in enumerate((50, 100)):
                    now = []
                    for i, b in bays + [(0, None)]:
                        if b is not None and self.guarded(b, lev):
                            if self.kit.dice(25, run, i, lev, r).random() >= self.p['missing'] / 250:
                                now.append((i, b))
                                continue
                            self.j.lost += 1
                        if now:
                            a, c = now[0][1].a.o, now[-1][1].b.o
                            if now[0][0] == first and prv is not None and prv.corner and prv.m >= lev and self.guarded(prv, lev):
                                a = prv.b.o                # take in the corner
                            e = unit(c - a) * look['over'] * 0.8
                            for u, v in self.split(a + off - e, c + off + e, lev):
                                self.rail(u, v, self.top_of(lev) + high * k, high == 50)
                        now = []

    def braced(self, b, index):
        p, long_ = self.p, np.linalg.norm(b.b.o - b.a.o)
        return not (p['brace'] == 'none' or b.corner or long_ < 90 * self.k or (p['brace'] == 'some' and index % 3) or (b.way_up and self.up_kind == 'stairs'))

    def braces(self, b, index, d, n, long_):
        p, k, look = self.p, self.k, self.look
        if not self.braced(b, index):
            return
        off = n * ((look['post'] + look['brace']) * look['side'])
        for lev in range(b.m):
            y0, y1 = self.base + lev * self.lift + (12 * k if lev == 0 else 4 * k), self.top_of(lev + 1) - 6 * k
            e = d * 5 * k * (1 if look['side'] else 2)
            a, c = (b.a.o + off + e, b.b.o + off - e)
            if (lev + index) % 2:
                a, c = c, a
            self.bar('braces', look['brace'], self.w(a, y0), self.w(c, y1), up=self.plan.way(n))
            if self.style == 'scifi':
                self.bar('braces', look['brace'] * 0.9, self.w(c, y0), self.w(a, y1), up=self.plan.way(n))

    def clamps(self):
        """Whatever holds it together, at every joint."""
        if not self.p['couplers'] or not self.joints:
            return
        look, h, k, style = self.look, self.h, self.k, self.style
        seen, at, xs = set(), [], []
        for q, d, n, y in self.joints:
            key = tuple(np.round(np.append(q, y) / (3 * k)).astype(int))
            if key not in seen:
                seen.add(key)
                at.append(self.w(q, y))
                xs.append(self.plan.way(d))
        r, small = look['post'], self.p['detail'] == 0

        def draw(kit):
            if style == 'building':
                kit.beam('couplers', rect_section(2 * r + 1.6 * h, 2 * r + 1.6 * h, 1.2 * h), (0, -4 * h, 0), (0, 4 * h, 0), up=(0, 0, 1))
                kit.beam('couplers', rect_section(7.5 * h, 6.4 * h, 1.2 * h), (0.6 * r, 0, 0), (2 * r + look['across'] + 0.9 * h, 0, 0))
                if not small:
                    kit.beam('couplers', round_section(0.8 * h, 6), (-r - 2.6 * h, 2 * h, 0), (-r, 2 * h, 0))
            elif style == 'refinery':                      # the disc these systems lock onto
                kit.beam('couplers', round_section(6.2 * h, 8), (0, -0.5 * h, 0), (0, 0.5 * h, 0), up=(0, 0, 1))
                kit.beam('couplers', round_section(r * 1.25, self.j.sides), (0, -7 * h, 0), (0, 4 * h, 0), up=(0, 0, 1))
            elif style == 'iron':                          # rope, wound round both
                turns = 2 if small else 4
                far = look['across'] + r
                for s in (-1, 1):
                    for t in range(turns):
                        a = np.linspace(0, 2 * math.pi, (6, 10, 14)[self.p['detail']] + 1)[:-1]
                        y = (t - (turns - 1) / 2) * 1.5 * h
                        wide, tall = far / 2 + r * 1.0, r + 1.1 * h
                        # a slanted loop round the upright and the pole beside it
                        ring = np.column_stack([far / 2 + np.cos(a) * wide * 1.15, y + np.cos(a) * s * look['across'] * 1.15, np.sin(a) * tall * 1.12])
                        kit.sweep('lashings', round_section(0.85 * h, 5), ring, closed=True)
            elif style == 'timber':
                for s in (-1, 1):
                    kit.bolt('hex', (r + 2 * look['across'], s * 3.5 * h, 0), (1, 0, 0), UP, 2.6 * h)
            else:
                kit.beam('couplers', rect_section(2.7 * r, 2.7 * r, 0.6 * r), (0, -1.6 * r, 0), (0, 1.6 * r, 0), up=(0, 0, 1))
        self.kit.stamp(draw, at, xs, UP)

    def ties(self):
        """Every so often, hold on to the building."""
        k, h = self.k, self.h
        for chain, closed in self.chains:
            for i, b in enumerate(chain):
                if i % 2 or b.corner:
                    continue
                n = self.plan.way(b.n)
                for lev in range(1, b.m + 1, 2):
                    q = self.w(b.a.i + unit(b.b.i - b.a.i) * self.look['post'] * 2, self.top_of(lev) - 34 * k)
                    far = self.plan.wall(q, n, self.gap + 90 * k)
                    if far is None or far < 4 * k:
                        continue
                    self.kit.beam('ties', round_section(1.7 * h, self.j.sides) if self.style != 'timber' else rect_section(8 * h, 4 * h), q + n * 12 * k, q - n * far)
                    self.kit.beam('ties', rect_section(12 * h, 12 * h, 0.5 * h), q - n * far, q - n * (far - 0.8 * k))

    # ── getting up it ────────────────────────────────────────────────────────

    @property
    def up_kind(self):
        if self.p['access'] == 'stairs' and self.up is not None and np.linalg.norm(self.up.b.o - self.up.a.o) > 175 * self.k:
            return 'stairs'
        return 'ladder'

    LEAN = math.tan(math.radians(76))

    def ladder_line(self, lev, long_):
        """Where a ladder stands and lands along its bay. Each one faces the other way."""
        go = self.lift / self.LEAN
        a = min(0.16 * long_, 45 * self.k)
        return (a, a + go) if lev % 2 == 0 else (long_ - a, long_ - a - go)

    def ladder_hole(self, b, lev, long_):
        """The gap in the boards where a ladder comes up through this level."""
        if long_ < self.lift / self.LEAN + 70 * self.k:
            return []
        x0, x1 = self.ladder_line(lev - 1, long_)
        s = 1 if x1 > x0 else -1
        a, c = sorted((x1 - s * 52 * self.k, x1 + s * 12 * self.k))
        room = self.W - 2 * (self.look['post'] + 1.5 * self.k)
        wide = min(58 * self.k, 0.62 * room)
        return [(max(a / long_, 0), min(c / long_, 1), 1 - wide / room, 1.0)]

    def ladders(self, b, long_):
        k, h, j = self.k, self.h, self.j
        if not self.ladder_hole(b, 1, long_):
            return
        d, n = unit(b.b.o - b.a.o), b.n
        half = min(19 * k, 0.24 * self.W)
        mid = b.a.o - n * (self.look['post'] + 1.5 * k + min(29 * k, 0.31 * self.W))
        for lev in range(b.m):
            x0, x1 = self.ladder_line(lev, long_)
            y0 = self.base + lev * self.lift
            foot, top = self.w(mid + d * x0, y0), self.w(mid + d * x1, y0 + self.lift)
            e = unit(top - foot)
            long2 = np.linalg.norm(top - foot) + 85 * k
            across = self.plan.way(n)
            out = unit(np.cross(across, e))
            for s in (-1, 1):
                self.kit.beam('rails', j.rail_section(), foot + across * s * half, foot + across * s * half + e * long2, up=out, cut_a=UP)
            m = int((long2 - 10 * k) / (28 * k))
            was, j.Z = j.Z, out
            j.rung([foot + e * 28 * k * (i + 1) for i in range(m)], half, across=across)
            j.Z = was

    def stairs(self, b, d, long_):
        """A flight up the outside at every level, in a bay of its own."""
        k, h, j, p = self.k, self.h, self.j, self.p
        W, n, look = 70 * k, b.n, self.look
        side = look['post'] + 4 * k + 6 * h
        o = b.a.o + n * side
        count = max(int(round(self.lift / (21 * k))), 3)
        r = self.lift / count
        g = min((long_ - 34 * k) / (count - 1), 27 * k)
        x0 = long_ - 6 * k - g * (count - 1)
        was = j.X, j.Z, j.O
        j.X, j.Z = self.plan.way(d), self.plan.way(n)
        far = side + W + 6 * h + 3 * k + look['post']
        go = self.plan.way(d)
        for lev in range(b.m):
            y = self.base + lev * self.lift
            left, right = self.w(o + d * x0, y), self.w(o + n * W + d * x0, y)
            j.flight(left, right, go, count, r, g)
            out = self.w(o + n * (W + 3 * h) + d * x0, y)
            line = [out + UP * r, out + go * g * (count - 1) + UP * self.lift]
            j.guard(line, high=90, every=110, up_from=6 * k)
            inner = out - self.plan.way(n) * (W + 6 * h)
            j.guard([inner + UP * r, inner + go * g * (count - 1) * 0.82 + UP * (r + (self.lift - r) * 0.82)], high=90, every=110, up_from=6 * k)
            # a small landing to step across, back to the boards
            top = y + self.lift
            c0, c1 = b.a.o + d * (x0 + g * (count - 1)), b.b.o
            in_ = look['post'] + 1.5 * k
            reach = long_ - x0 - g * (count - 1)
            end = c0 + d * max(reach + 34 * k, 60 * k)
            q = [c0 - n * in_ + n * 0, end - n * in_, c0 + n * (far - look['post'] - 1 * k), end + n * (far - look['post'] - 1 * k)]
            q[0], q[1] = c0 + n * (look['post'] + 1 * k), end + n * (look['post'] + 1 * k)
            j.deck(*[self.w(x, top) for x in q], p['deck'], key=(26, lev), keep=True)
            edge = look['post'] * 0 + 1 * k
            j.guard([self.w(q[2] - n * 3 * k + d * edge, top), self.w(q[3] - n * 3 * k - d * 3 * k, top), self.w(q[1] + n * 3 * k - d * 3 * k, top)], high=95, every=110)
        # its own uprights, tied back to the scaffold
        end = long_ - x0 - g * (count - 1)
        xs = (0.0, x0 + g * (count - 1), x0 + g * (count - 1) + max(end + 34 * k, 60 * k) - 4 * k)
        for i, x in enumerate(xs):
            q = b.a.o + d * x + n * far
            self.bar('standards', look['post'], self.w(q, self.base + 1.5 * k), self.w(q, self.top_of(b.m) + (90 * k if i else 0)), up=self.plan.way(d))
            self.foot([self.w(q, self.base)], self.plan.way(d))
            for lev in range(1, b.m + 1):
                deep = {'timber': 3.0, 'scifi': 1.7}.get(self.style, 1.0)
                y = self.top_of(lev) - self.t - look['across'] * deep - (0 if i else 0)
                if i:
                    back = b.a.o + d * x + (n * look['post'] if x <= long_ else n * 0)
                    self.bar('transoms', look['across'], self.w(back, y), self.w(q + n * look['over'] * 0.6, y))
        for lev in range(1, b.m + 1):
            y = self.top_of(lev) - self.t - look['along'] * 4
            self.bar('ledgers', look['along'], self.w(b.a.o + d * -2 * k + n * (far + look['side'] * (look['post'] + look['along'])), y),
                     self.w(b.a.o + d * (xs[2] + 2 * k) + n * (far + look['side'] * (look['post'] + look['along'])), y))
        j.X, j.Z, j.O = was

    def net(self, b, n, d, key, end=False):
        """Sheeting tied to the outside, a little slack between its ties."""
        k = self.k
        a, c = (b.b.o, b.b.i) if end else (b.a.o, b.b.o)
        off = n * (self.look['post'] * 2 + 4 * k + (self.look['over'] if self.look['side'] else 0))
        if b.way_up and self.up_kind == 'stairs':
            return
        a, c = a + off, c + off
        if b.corner:                                       # meet the sheet round the corner
            e = unit(c - a) * np.linalg.norm(off)
            a, c = (a - e, c) if end else (a, c + e)
        long_ = np.linalg.norm(c - a)
        if long_ < 5 * k:
            return
        top = self.top_of(b.m) + 100 * k
        nx, ny = max(int(long_ / ((60, 30, 16)[self.p['detail']] * k)), 2), max(int((top - self.base) / ((60, 33, 18)[self.p['detail']] * k)), 3)
        x, y = np.meshgrid(np.linspace(0, 1, nx + 1), np.linspace(0, 1, ny + 1))
        dice = self.kit.dice(27, *[int(q) for q in key])
        wave = np.sin(x * math.pi) ** 0.5 * np.abs(np.sin((y * (top - self.base) / self.lift) * math.pi)) ** 0.5
        ripple = sum(np.sin(x * f * math.pi + s) * np.sin(y * g * math.pi + t) for f, g, s, t in zip(
            dice.uniform(2, 6, 3), dice.uniform(3, 12, 3), dice.uniform(0, 6, 3), dice.uniform(0, 6, 3))) / 3
        deep = wave * (3 + ripple * 2.5) * k * (0.6 + 1.5 * self.p['messy'])
        pts = a + (c - a) * x[..., None] - n * deep[..., None]
        v = self.w(pts.reshape(-1, 2), (self.base + 20 * k + y * (top - self.base - 20 * k)).reshape(-1))
        i, jj = np.meshgrid(np.arange(nx), np.arange(ny))
        s = (jj * (nx + 1) + i).reshape(-1, 1)
        quad = s + np.array([0, 1, nx + 2, nx + 1])
        q = v[quad[0]]
        if np.cross(q[1] - q[0], q[3] - q[0]) @ self.plan.way(n) < 0:
            quad = quad[:, ::-1]
        from panelGen_core import _Bucket
        uv = np.stack([x * long_, y * (top - self.base)], -1).reshape(-1, 2) / (100 * k)
        self.kit.parts.setdefault('netting', _Bucket()).add(v, uv, np.full(len(quad), 4), quad.reshape(-1))
