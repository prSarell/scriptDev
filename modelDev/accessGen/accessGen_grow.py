"""accessGen_grow -- decades of additions to a scaffold or access structure.

The tidy structure is laid out first. This then adds what people bolt on over the
years: platforms at odd heights, caged ladders, pipes threading through, odd
braces, lamps and a hoist. Everything is planned before anything is drawn, in a
strip that follows the outside face: s along it, o out from it, and y up. Each
addition keeps the space it takes, so nothing runs through anything else, and
says where the guard rails have to open to reach it.
"""
import math

import numpy as np

from modelKit_beams import UP, c_section, i_section, l_section, rect_section, round_section, rounded
from panelGen_surface import cross2, unit


class Strip(object):
    """The outside face of one run of bays, unrolled."""

    def __init__(self, chain, closed):
        self.bays, pts = [], [chain[0].a.o]
        s = 0.0
        for i, b in enumerate(chain):
            step = np.linalg.norm(b.a.o - pts[-1])         # between a corner and the next side
            if step > 1e-6:
                s += step
                pts.append(b.a.o)
            long_ = np.linalg.norm(b.b.o - b.a.o)
            self.bays.append((s, s + long_, b, i))
            s += long_
            pts.append(b.b.o)
        self.p = np.array(pts)
        seg = np.diff(self.p, axis=0)
        self.long = np.linalg.norm(seg, axis=1)
        keep = self.long > 1e-6
        self.p = np.concatenate([self.p[:1], self.p[1:][keep]])
        self.long, seg = self.long[keep], seg[keep]
        self.at = np.concatenate([[0], np.cumsum(self.long)])
        self.d = seg / self.long[:, None]
        self.n = np.column_stack([self.d[:, 1], -self.d[:, 0]])
        if self.n[0] @ chain[0].n < 0:
            self.n = -self.n
        self.miter = []
        for i in range(len(self.p)):
            a = self.n[i - 1] if i else (self.n[-1] if closed else self.n[0])
            c = self.n[i] if i < len(self.n) else (self.n[0] if closed else self.n[-1])
            self.miter.append((a + c) / max(1 + a @ c, 0.3))
        self.miter = np.array(self.miter)
        self.size = self.at[-1]

    def seg(self, s):
        return int(np.clip(np.searchsorted(self.at, s, side='right') - 1, 0, len(self.d) - 1))

    def flat(self, s, o, i=None):
        """Square to the side that s is on (or to side i)."""
        i = self.seg(s) if i is None else i
        return self.p[i] + self.d[i] * (s - self.at[i]) + self.n[i] * o

    def wrap(self, s, o):
        """Following the turns between sides, for pipes. Only a turn itself is moved off square."""
        at = np.abs(self.at - s)
        if at.min() > 1e-6:
            return self.flat(s, o)
        i = int(at.argmin())
        return self.p[i] + self.miter[i] * o

    def straight(self, s0, s1):
        i, j = self.seg(s0 + 1e-6), self.seg(s1 - 1e-6)
        return all(self.d[q] @ self.d[i] > 0.9999 for q in range(i, j + 1))

    def off(self, q):
        """How far a point in the plan is from this face."""
        a, c = self.p[:-1], self.p[1:]
        t = np.clip(((q - a) * (c - a)).sum(1) / self.long ** 2, 0, 1)
        return float(np.linalg.norm(a + (c - a) * t[:, None] - q, axis=1).min())

    def bay(self, s):
        return next((b for b in self.bays if b[0] <= s <= b[1]), None)


class Growth(object):

    def __init__(self, scaffold):
        s = self.s = scaffold
        self.j, self.p, self.k, self.h, self.kit, self.plan = s.j, s.p, s.k, s.h, s.kit, s.plan
        self.g = self.p['grown']
        self.pods, self.climbs, self.pipes, self.struts, self.lamps, self.hoists = [], [], [], [], [], []
        self.taken = {}
        self.piped = self.p['piped']

    # ── changes to the tidy part ─────────────────────────────────────────────

    def heights(self):
        """Some stretches were built up, and some never finished."""
        for c, (chain, closed) in enumerate(self.s.chains):
            i = 0
            while i < len(chain):
                d = self.kit.dice(40, c, i)
                span = int(d.integers(1, 5))
                step = 0
                if d.random() < 0.6 * self.g:
                    step = int(d.choice([-2, -1, 1, 2, 3] if self.g > 0.8 else [-1, 1, 1, 2] if self.g > 0.5 else [-1, 1]))
                for b in chain[i:i + span]:
                    if not b.corner:
                        b.m = max(b.m + step, 1)
                i += span

    def openings(self):
        """Levels that were never floored, away from corners and the way up."""
        for c, (chain, closed) in enumerate(self.s.chains):
            for i, b in enumerate(chain):
                near = [chain[q % len(chain)] for q in (i - 1, i, i + 1) if closed or 0 <= q < len(chain)]
                if any(q.corner or q.way_up for q in near):
                    continue
                for lev in range(1, b.m):
                    if self.kit.dice(41, c, i, lev).random() < 0.1 * self.g + 0.22 * self.g ** 3:
                        self.s.open.add((id(b), lev))

    # ── keeping track of space ───────────────────────────────────────────────

    def clear(self, c, s0, s1, o0, o1, y0, y1):
        """Is this block outside the face free of the object, other sides and other additions?"""
        strip, plan = self.strips[c], self.plan
        if s0 < 0 or s1 > strip.size or y0 < self.s.base - 1e-6:
            return False
        for a in self.taken.setdefault(c, []):
            if s0 < a[1] and s1 > a[0] and o0 < a[3] and o1 > a[2] and y0 < a[5] and y1 > a[4]:
                return False
        if o1 > 0:
            step = 35 * self.k
            side = strip.seg((s0 + s1) / 2) if strip.straight(s0, s1) else None
            for s in np.linspace(s0, s1, max(int((s1 - s0) / step), 1) + 1):
                for o in np.linspace(max(o0, 0), o1, max(int((o1 - max(o0, 0)) / step), 1) + 1):
                    q = strip.flat(s, o, side) if side is not None else strip.wrap(s, o)
                    if strip.off(q) < 0.995 * o - 1e-6:      # nearer another side: round an inside corner
                        return False
                    if any(other is not strip and other.off(q) < max(self.s.W * 0.5, 0.995 * o) for other in self.strips):
                        return False
                    i = ((q - plan.lo) / plan.cell).astype(int)
                    if ((i >= 0) & (i < plan.shape)).all() and plan.high[i[0], i[1]] > y0 - 5 * self.k:
                        return False
        return True

    def room(self, c, mine, s0, s1, o0, o1, y0, y1):
        """Is this clear of every addition but the one it belongs to? Keeps it if so."""
        for a in self.taken.get(c, []):
            if a not in mine and s0 < a[1] and s1 > a[0] and o0 < a[3] and o1 > a[2] and y0 < a[5] and y1 > a[4]:
                return False
        self.take(c, s0, s1, o0, o1, y0, y1)
        return True

    def take(self, c, *box):
        self.taken.setdefault(c, []).append(box)

    def world(self, c, s, o, y, i=None):
        return self.s.w(self.strips[c].flat(s, o, i), y)

    def bent(self, c, s, o, y):
        return self.s.w(self.strips[c].wrap(s, o), y)

    def floor(self, bay, lev):
        return self.s.has(bay[2], lev)

    def posts(self, c, s, room):
        """Is s at least this far from every upright?"""
        return all(abs(s - q) > room for b in self.strips[c].bays for q in b[:2])

    def braced(self, bay):
        return self.s.braced(bay[2], bay[3])

    # ── planning ─────────────────────────────────────────────────────────────

    def plan_all(self):
        s, k = self.s, self.k
        self.strips = [Strip(chain, closed) for chain, closed in s.chains]
        self.out = s.look['post'] + (s.look['over'] if s.look['side'] else 0) + 2 * k
        for c, strip in enumerate(self.strips):
            for a, b, bay, _ in strip.bays:                # the stairs are already outside
                if bay.way_up and s.up_kind == 'stairs':
                    self.take(c, a - 30 * k, b + 75 * k, 0, 125 * k, -np.inf, np.inf)
        area = [q.size * np.mean([b[2].m for b in q.bays]) * s.lift for q in self.strips]
        g, unit_ = self.g * (0.6 + 1.0 * self.g), 1e4 * k * k                     # a square metre
        for c, size in enumerate(area):
            m2 = size / unit_
            for what, each, most in ((self.pod, 12, 70), (self.climb, 70, 14), (self.pipe, 7 if self.piped else 0, 90),
                                     (self.strut, 16, 60), (self.lamp, 45, 20), (self.hoist, 700, 3)):
                if not each:
                    continue
                want = min(int(math.ceil(g * m2 / each - 0.35)), most)
                got = 0
                for i in range(want * 30):
                    if got >= want:
                        break
                    got += bool(what(c, self.kit.dice(42, c, each, i), got))

    def pod(self, c, d, n):
        """A platform on the outside, at whatever height somebody needed."""
        s, k, strip = self.s, self.k, self.strips[c]
        one = strip.bays[int(d.integers(0, len(strip.bays)))]
        a, b, bay, _ = one
        if bay.corner or bay.way_up or b - a < 90 * k or self.braced(one):
            return False
        lev = int(d.integers(1, bay.m + 1))
        if not self.floor(one, lev):
            return False
        top = s.top_of(lev)
        deep = d.uniform(85, 190 + 90 * max(self.g - 0.65, 0) / 0.35) * k
        shift = float(d.choice([0, 0, 1, 1, -1])) * d.uniform(45, 105) * k
        y = top + shift
        hang = y - s.base > 1.2 * s.lift and deep < 140 * k and d.random() < 0.55
        s0, s1 = a, b
        if not hang:                                       # on its own legs it can be any width
            s0 = a + d.uniform(0, 0.3) * (b - a)
            s1 = b + d.uniform(-0.3, 0.5) * (b - a)
            if not strip.straight(s0, min(s1, strip.size)):
                s1 = b
        o0, o1 = s.look['post'] + 3 * k, s.look['post'] + 3 * k + deep
        o0 = max(o0, self.out if s.look['side'] else 0)
        low = y - 0.75 * deep if hang else s.base
        decks = [y]
        if not hang and y - s.base > 420 * k and d.random() < 0.6:
            decks.append(y - d.uniform(195, 250) * k)
        tall = not hang and y - s.base > 150 * k and d.random() < (1.0 if len(decks) > 1 else 0.45)
        side = 0.0
        if tall:                                           # a ladder up one end, from the ground
            side = 98 * k if y - s.base > 300 * k else 30 * k
        box = (s0 - 8 * k, s1 + 8 * k + side, 0, o1 + 8 * k, low, y + 215 * k)
        if not self.clear(c, *box):
            return False
        self.take(c, *box)
        mid = np.clip((max(s0, a) + min(s1, b)) / 2 + d.uniform(-0.25, 0.25) * (b - a), max(s0, a) + 45 * k, min(s1, b) - 45 * k)
        if abs(shift) < 1e-6:
            s.gaps.setdefault(lev, []).append((strip.flat(mid, 0), min(38 * k, 0.3 * (b - a))))
        else:
            s.gaps.setdefault(lev, []).append((strip.flat(mid, 0), 32 * k))
        kind = ['grating', 'grating', 'plate'][int(d.integers(0, 3))] if s.style in ('refinery', 'building', 'iron') else self.p['deck']
        self.pods.append(dict(c=c, s0=s0, s1=s1, o0=o0, o1=o1, y=y, top=top, shift=shift, hang=hang, decks=decks, tall=tall, mid=mid,
                              deck=kind, kit=d.random() if deep > 115 * k else 1.0, roll=d.random(6), n=len(self.pods)))
        return True

    def climb(self, c, d, n):
        """A caged ladder straight up the outside."""
        s, k, strip = self.s, self.k, self.strips[c]
        one = strip.bays[int(d.integers(0, len(strip.bays)))]
        a, b, bay, _ = one
        if bay.corner or bay.way_up or self.braced(one) or b - a < 110 * k:
            return False
        lev = bay.m if d.random() < 0.7 else int(d.integers(1, bay.m + 1))
        if not self.floor(one, lev):
            return False
        at = a + (b - a) * d.uniform(0.35, 0.65)
        box = (at - 45 * k, at + 45 * k, 0, self.out + 105 * k, s.base, s.top_of(lev) + 215 * k)
        if not self.clear(c, *box):
            return False
        self.take(c, *box)
        s.gaps.setdefault(lev, []).append((strip.flat(at, 0), 32 * k))
        self.climbs.append((c, at, lev))
        return True

    def pipe(self, c, d, n):
        """A few pipes side by side: up, along, up again, then into the object or out of the top."""
        s, k, strip = self.s, self.k, self.strips[c]
        small = 0.6 if s.lift < 160 * k else 1.0
        sizes = [float(d.choice([5, 6, 8, 11, 14, 19])) * k * small for _ in range(int(d.integers(1, 5)))]
        pitch = max(sizes) * 1.0 + 9 * k
        wide = pitch * (len(sizes) - 1)
        r = max(sizes) / 2
        o = self.out + r + float(d.choice([6, 6, 24, 44, 64] + ([90, 120, 150] if self.g > 0.75 else []))) * k
        way = 1 if d.random() < 0.5 else -1
        inside = d.random() < 0.45
        s0 = d.uniform(25 * k, max(strip.size - 25 * k, 26 * k))
        s1 = s0 + way * d.uniform(80, 900) * k
        if not 20 * k < s1 < strip.size - 20 * k - wide or not 20 * k < s0 < strip.size - 20 * k - wide:
            return False
        home = strip.bay(s1 + wide / 2)
        if home is None or home[2].corner:
            return False
        bay = home[2]
        lev = int(d.integers(1, bay.m + 1))
        roll = d.random()
        into = s.top_of(lev) - (42 * k + r)
        goal = 'into' if roll < 0.62 and not bay.way_up and not self.braced(home) else 'vent' if roll < 0.82 else 'down'
        top = {'into': into, 'vent': s.top_of(bay.m) + d.uniform(120, 230) * k, 'down': None}[goal]
        roof = top if top is not None else s.top_of(bay.m)
        low = s.base
        if inside:                                         # out of the object, under one of the levels
            first = strip.bay(s0 + wide / 2)
            if first is None or first[2].corner or first[2].way_up or self.braced(first):
                return False
            low = s.top_of(int(d.integers(1, first[2].m + 1))) - (42 * k + r)
            if roof - low < 60 * k + 2 * wide + 6 * r:
                return False
        y1 = low + d.uniform(0.15, 0.9) * (roof - low)
        if inside and y1 - wide < low + 3 * r + 10 * k:
            return False
        if goal != 'down' and y1 + wide + 3 * r > roof - 30 * k:
            return False
        if y1 - wide < s.base + 25 * k:
            return False
        made, boxes, big, rolls = [], [], r, d.random(8)
        for i, size in enumerate(sizes):
            q0, q1, y = s0 + i * pitch, s1 + i * pitch, y1 - way * i * pitch
            rad = size / 2
            path = [(q0, o, s.base), (q0, o, y), (q1, o, y)]
            if inside:
                far = self.reach(c, q0, low, rad)
                if far is None:
                    return False
                path = [(q0, -far, low), (q0, o, low)] + path[1:]
            if goal == 'into':
                far = self.reach(c, q1, top, rad)
                if far is None:
                    return False
                path += [(q1, o, top), (q1, -far, top)]
            elif goal == 'vent':
                path += [(q1, o, top - i * 22 * k)]
            else:
                path += [(q1, o, s.base)]
            pad = rad + 3 * k
            for a, b in zip(path[:-1], path[1:]):
                lo, hi = np.minimum(a, b), np.maximum(a, b)
                boxes.append((lo[0] - pad, hi[0] + pad, lo[1] - pad if lo[1] < 0 else o - pad, hi[1] + pad, max(lo[2] - pad, s.base), hi[2] + pad))
            if goal == 'vent':                             # the bend over at the top
                boxes.append((q1 - pad, q1 + pad, o - pad, o + 3.4 * size + pad, path[-1][2] - 3.0 * size - pad, path[-1][2] + pad))
            valve = None
            if not inside and rolls[i] < 0.4 and y - s.base > 160 * k:
                at, w = s.base + min((110 + i * 25) * k, 0.6 * (y - s.base)), max(1.5 * rad, 7 * k) + 2 * k
                valve = (at, max(4.2 * rad, big + 5 * k))
                boxes.append((q0 - w, q0 + w, o - pad, o + valve[1] + 0.2 * rad + 3 * k, at - w, at + w))
            made.append((path, size, goal, valve))
        if not all(self.clear(c, *b) for b in boxes):
            return False
        for b in boxes:
            self.take(c, *b)
        tint = int(d.choice([0, 0, 0, 0, 1, 2]))
        self.pipes.append((c, made, tint, rolls, boxes))
        return True

    def reach(self, c, at, y, rad):
        """How far in from the face the object is, if a pipe can get through the structure to it."""
        s, strip = self.s, self.strips[c]
        room = rad + s.look['post'] + 9 * self.k
        bay, here, d = strip.bay(at), strip.flat(at, 0), strip.d[strip.seg(at)]
        if not self.posts(c, at, room) or bay is None or any(abs((q - here) @ d) < room for q in (bay[2].a.i, bay[2].b.i)):
            return None                                    # the inside posts are closer together round a curve
        return self.plan.wall(s.w(strip.flat(at, 0), y), self.plan.way(strip.n[strip.seg(at)]), s.W + s.gap + 160 * self.k)

    def strut(self, c, d, n):
        """A brace somebody thought it needed."""
        s, k, strip = self.s, self.k, self.strips[c]
        i = int(d.integers(0, len(strip.bays)))
        a, b, bay, _ = strip.bays[i]
        if bay.corner or bay.way_up or b - a < 80 * k:
            return False
        lev = int(d.integers(0, bay.m))
        tall = 2 if lev + 2 <= bay.m and d.random() < 0.5 else 1
        box = (a + 1 * k, b - 1 * k, s.look['post'], s.look['post'] + 6 * k, s.base + lev * s.lift, s.base + (lev + tall) * s.lift)
        if self.braced(strip.bays[i]) or not self.clear(c, *box):
            return False
        self.take(c, *box)
        y0, y1 = s.base + lev * s.lift + 14 * k, s.base + (lev + tall) * s.lift - 14 * k
        self.struts.append((c, (a, b) if d.random() < 0.5 else (b, a), y0, y1))
        return True

    def lamp(self, c, d, n):
        s, k, strip = self.s, self.k, self.strips[c]
        a, b, bay, _ = strip.bays[int(d.integers(0, len(strip.bays)))]
        q = a if d.random() < 0.5 else b
        if bay.corner or not 5 * k < q < strip.size - 5 * k:
            return False
        y = s.top_of(bay.m) + 60 * k
        box = (q - 22 * k, q + 22 * k, 0, self.out + 62 * k, y, y + 190 * k)
        if not self.clear(c, *box):
            return False
        self.take(c, *box)
        self.lamps.append((c, q, y, d.uniform(95, 160) * k))
        return True

    def hoist(self, c, d, n):
        s, k, strip = self.s, self.k, self.strips[c]
        a, b, bay, _ = strip.bays[int(d.integers(0, len(strip.bays)))]
        if bay.corner or bay.way_up or bay.m < 2:
            return False
        y, drop = s.top_of(bay.m) + 235 * k, d.uniform(60, 220) * k
        mid = (a + b) / 2
        if not self.clear(c, mid - 25 * k, mid + 25 * k, 0, 130 * k, y - drop - 40 * k, y + 40 * k):
            return False
        self.take(c, a, b, 0, 130 * k, y - drop - 40 * k, y + 40 * k)
        self.hoists.append((c, a, b, y, drop))
        return True

    # ── drawing ──────────────────────────────────────────────────────────────

    def draw(self):
        for p in self.pods:
            self.draw_pod(p)
            self.j.count()
        for c, at, lev in self.climbs:
            strip, i = self.strips[c], self.strips[c].seg(at)
            X, Z = self.plan.way(strip.d[i]), self.plan.way(strip.n[i])
            self.ladder(self.world(c, at, self.out, self.s.base), X, Z, self.s.top_of(lev) - self.s.base, True)
            for q in range(1, lev + 1):                    # held to the rails along each level
                for e in (-1, 1):
                    y = self.s.rail_y(q) - 6 * self.k
                    self.kit.beam('brackets', rect_section(5 * self.h, 1.0 * self.h), self.world(c, at + e * 22 * self.k, 0, y), self.world(c, at + e * 22 * self.k, self.out + 14 * self.k, y))
        for q in self.pipes:
            self.draw_pipes(*q)
        for q in self.struts:
            self.draw_strut(*q)
        for q in self.lamps:
            self.draw_lamp(*q)
        for q in self.hoists:
            self.draw_hoist(*q)

    def ladder(self, at, X, Z, tall, over, start=0.0):
        """Upright ladder at a spot, climbed from its Z side."""
        j, k, h = self.j, self.k, self.h
        was = j.O, j.X, j.Z
        j.O, j.X, j.Z = at, X, Z
        half, gap = 20 * k, 14 * k
        for e in (-1, 1):
            self.kit.beam('rails', j.rail_section(), j.P(e * (half + 1.2 * h), start, gap), j.P(e * (half + 1.2 * h), tall + (105 * k if over else 0), gap), up=Z)
        m = max(int(round((tall - start) / (30 * k))), 1)
        step = (tall - start) / m
        j.rung([j.P(0, tall - i * step, gap) for i in range(m)], half + 1.2 * h)
        if tall - start > 300 * k:
            j.cage(half, gap, start + 225 * k, tall + (100 * k if over else 0))
        j.O, j.X, j.Z = was

    def steel(self, deep=14):
        """What an addition's frame is made from. Never quite the same as the rest."""
        h = self.h
        if self.s.style == 'timber':
            return rect_section(deep * h, 5 * h, 0.4 * h)
        if self.s.style == 'scifi':
            return rect_section(deep * h, 7 * h, 1.4 * h)
        return c_section(deep * h, 6.5 * h, 0.8 * h)

    def draw_pod(self, p):
        s, j, k, h, kit = self.s, self.j, self.k, self.h, self.kit
        c, s0, s1, o0, o1, roll = p['c'], p['s0'], p['s1'], p['o0'], p['o1'], p['roll']
        i = self.strips[c].seg((s0 + s1) / 2)
        at = lambda q, o, y: self.world(c, q, o, y, i)
        d, n = self.plan.way(self.strips[c].d[i]), self.plan.way(self.strips[c].n[i])
        t = j.thick(p['deck'])
        was = j.O, j.X, j.Z
        j.X, j.Z = d, n
        ladder = s1 + 4 * k
        lo, hi = o0 + 8 * k + 20 * k, o1 - 8 * k - 20 * k
        lad = (lo + hi) / 2                                # where the ladder up the end comes
        for f, y in enumerate(p['decks']):
            j.deck(at(s0, o0, y), at(s1, o0, y), at(s0, o1, y), at(s1, o1, y), p['deck'], key=(43, p['n'], f), keep=True)
            under = y - t - 7 * h
            for q in np.linspace(s0 + 3.5 * h, s1 - 3.5 * h, max(int(math.ceil((s1 - s0) / (110 * k))), 1) + 1):
                kit.beam('additions', self.steel(), at(q, 0 if f == 0 else o0, under), at(q, o1 - 7 * h, under))
            kit.beam('additions', self.steel(), at(s0, o1 - 3.4 * h, under), at(s1, o1 - 3.4 * h, under))
            if f or s.look['side']:
                kit.beam('additions', self.steel(), at(s0, o0 + 3.4 * h, under), at(s1, o0 + 3.4 * h, under))
            # rails round it, open where the ladders are
            e, inn = 3 * k, o0 + 18 * k
            far = [at(s1 - e, o1 - e, y), at(s1 - e, inn, y)]
            if p['tall']:
                line = [at(s0 + e, inn, y), at(s0 + e, o1 - e, y), at(s1 - e, o1 - e, y)]
                j.guard(line, every=125, toe=True)
                for a, b in ((inn, lad - 34 * k), (lad + 34 * k, o1 - e)):
                    if b - a > 30 * k:
                        j.guard([at(s1 - e, a, y), at(s1 - e, b, y)], every=125)
            else:
                j.guard([at(s0 + e, inn, y), at(s0 + e, o1 - e, y)] + far, every=125, toe=True)
            if f == 0 and abs(p['shift']) > 1 or f:        # and along the inside, where it doesn't meet the deck
                gap = 34 * k if f == 0 else -1
                for a, b in ((s0 + 20 * k, p['mid'] - gap - 16 * k), (p['mid'] + gap + 16 * k, s1 - 20 * k)) if f == 0 else ((s0 + 20 * k, s1 - 20 * k),):
                    if b - a > 36 * k:
                        j.guard([at(a, o0 + 3 * k, y), at(b, o0 + 3 * k, y)], every=125)
        y = p['y']
        if p['hang']:                                      # held up from the posts behind
            for q in (s0 + 3.5 * h, s1 - 3.5 * h):
                kit.beam('additions', l_section(7 * h, 7 * h, 0.8 * h), at(q, s.look['post'], y - t - 14 * h - 0.62 * (o1 - o0)), at(q, o1 - 12 * k, y - t - 13 * h), up=d)
        else:
            legs = [(q, o) for q in (s0 + 8 * h, s1 - 8 * h) for o in (o1 - 8 * h,)]
            if s.look['side'] or abs(p['shift']) > 1:
                legs += [(q, o0 + 8 * h) for q in (s0 + 8 * h, s1 - 8 * h)]
            foot = y - t - 14 * h
            sec = {'timber': rect_section(12 * h, 12 * h, 0.5 * h), 'scifi': rect_section(11 * h, 11 * h, 2.4 * h)}.get(s.style, i_section(12 * h, 12 * h, 0.8 * h, 1.1 * h))
            for q, o in legs:
                kit.beam('additions', sec, at(q, o, s.base + 1.2 * k), at(q, o, foot), up=d)
                kit.beam('bases', rect_section(26 * h, 26 * h, 0.3 * k), at(q, o, s.base), at(q, o, s.base + 1.2 * k), up=d)
            tall = foot - s.base
            if tall > 170 * k:                             # tied back, and braced across the front
                levels = [self.s.rail_y(v) - 9 * h for v in range(1, 60) if self.s.rail_y(v) < foot - 60 * k]
                for q in (s0 + 8 * h, s1 - 8 * h):         # held to the rails along each level
                    for v in levels:
                        kit.beam('additions', self.steel(10), at(q, 0, v), at(q, o1 - 8 * h, v))
                ys = [s.base + 15 * k] + levels + [foot - 8 * k]
                if len(ys) > 2 and ys[-1] - ys[-2] < 80 * k:
                    ys.pop(-2)
                flip = roll[0] < 0.5
                for a, b in zip(ys, ys[1:]):
                    q = (s0 + 8 * h, s1 - 8 * h) if flip else (s1 - 8 * h, s0 + 8 * h)
                    kit.beam('additions', l_section(6 * h, 6 * h, 0.8 * h), at(q[0], o1 - 1.4 * h, a), at(q[1], o1 - 1.4 * h, b), up=n)
                    flip = not flip
        if p['tall']:
            self.ladder(at(ladder - 6 * k, lad, s.base), n, d, y - s.base, True)
        if p['shift'] > 1:                                 # up to it from the deck, or down to it
            self.ladder(at(p['mid'], o0 - 2 * k, p['top']), d, -n, p['shift'], True)
        elif p['shift'] < -1:
            self.ladder(at(p['mid'], o0 - 4 * k, y), d, n, -p['shift'], True)
        else:                                              # a plate over the join
            kit.beam('decks', rect_section(0.7 * k, 60 * k), at(p['mid'], -s.look['post'] - 5 * k, y + 0.36 * k), at(p['mid'], o0 + 5 * k, y + 0.36 * k))
        j.O, j.X, j.Z = was
        if p['kit'] < 0.6:
            self.gear(p, at, d, n)

    def gear(self, p, at, d, n):
        """Something that the platform was put there for."""
        k, kit, roll = self.k, self.kit, p['roll']
        room = p['s1'] - p['s0']
        q = p['s0'] + 45 * k if p['mid'] > (p['s0'] + p['s1']) / 2 else p['s1'] - 45 * k - (30 * k if p['tall'] else 0)
        if abs(q - p['mid']) < 70 * k or room < 130 * k:
            return
        y, o = p['y'], p['o1'] - 40 * k
        sides = self.j.sides + 4
        if roll[1] < 0.6:                                  # a drum
            r, tall = (20 + 8 * roll[2]) * k, (80 + 80 * roll[3]) * k
            for x, z in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                kit.beam('additions', rect_section(5 * k, 5 * k), at(q + x * r * 0.62, o + z * r * 0.62, y), at(q + x * r * 0.62, o + z * r * 0.62, y + 24 * k), up=d)
            for a, b, f in ((16, 20, 0.6), (20, 25, 0.88), (25, 25 + tall / k, 1.0), (25 + tall / k, 30 + tall / k, 0.88), (30 + tall / k, 34 + tall / k, 0.6)):
                kit.beam('vessels', round_section(r * f, sides), at(q, o, y + a * k), at(q, o, y + b * k), up=d)
            for f in (0.15, 0.85):
                kit.beam('vessels', round_section(r * 1.05, sides), at(q, o, y + 25 * k + tall * f), at(q, o, y + 28 * k + tall * f), up=d)
            kit.beam('flanges', round_section(3.5 * k, sides), at(q, o, y + 33 * k + tall), at(q, o, y + 48 * k + tall), up=d)
            kit.beam('flanges', round_section(7 * k, sides), at(q, o, y + 48 * k + tall), at(q, o, y + 50.5 * k + tall), up=d)
        else:                                              # a control cabinet
            w, deep, tall = (30 + 10 * roll[2]) * k, 16 * k, (95 + 60 * roll[3]) * k
            kit.beam('vessels', rect_section(2 * w, 2 * deep, 1 * k), at(q, o, y + 10 * k), at(q, o, y + 10 * k + tall), up=d)
            kit.beam('additions', rect_section(1.8 * w, 1.8 * deep), at(q, o, y), at(q, o, y + 10 * k), up=d)
            for e in (-1, 1):
                kit.beam('flanges', rect_section(0.9 * w, 1.2 * k, 0.4 * k), at(q + e * w / 2, o - deep - 0.6 * k, y + 14 * k), at(q + e * w / 2, o - deep - 0.6 * k, y + 6 * k + tall), up=d)

    def draw_pipes(self, c, made, tint, roll, mine):
        s, k, kit, strip = self.s, self.k, self.kit, self.strips[c]
        part = ('pipes', 'pipesB', 'pipesC')[tint]
        sides = (8, 12, 18)[self.p['detail']]
        steps = (2, 4, 7)[self.p['detail']]
        for i, (path, size, goal, valve) in enumerate(made):
            r = size / 2
            pts = []
            for a, b in zip(path[:-1], path[1:]):          # take in the turns between sides
                pts.append(a)
                if abs(a[0] - b[0]) > 1e-6:
                    lo, hi = sorted((a[0], b[0]))
                    cut = [(q, a[1], a[2]) for q in strip.at if lo + 1e-3 * k < q < hi - 1e-3 * k]
                    pts += cut if b[0] > a[0] else cut[::-1]
            pts.append(path[-1])
            flat = np.array([strip.flat(q, o) if o < 0 else strip.wrap(q, o) for q, o, _ in pts])
            line = s.w(flat, np.array([q[2] for q in pts]))
            if goal == 'vent':                             # bent over at the top, to keep the rain out
                n = self.plan.way(strip.n[strip.seg(path[-1][0])])
                e = line[-1]
                line = np.concatenate([line, [e + n * 3.4 * size, e + n * 3.4 * size - UP * 3.0 * size]])
            kit.sweep(part, round_section(r, sides), rounded(line, 1.5 * size, steps)[0])
            # plates where it ends
            for a, b in [(line[0], line[1])] + ([(line[-1], line[-2])] if goal != 'vent' else []):
                e = unit(b - a)
                kit.beam('flanges', round_section(r * 1.75, sides), a - e * (0.5 * k if abs(e[1]) < 0.5 else 0), a + e * 1.6 * k, up=self.plan.way(strip.d[0]) if abs(e[1]) > 0.5 else UP)
            self.hold(c, path, r, mine)
            # joints along it, and the odd valve
            for q, (a, b) in enumerate(zip(line[:-1], line[1:])):
                long_ = np.linalg.norm(b - a)
                if long_ < 12 * size or long_ < 70 * k:
                    continue
                e = unit(b - a)
                out = self.plan.way(strip.n[strip.seg((path[0][0] + path[-1][0]) / 2)]) if abs(e[1]) > 0.5 else UP
                if abs(e @ out) > 0.9:
                    continue
                if q == 0 and valve:
                    self.valve(np.array([a[0], self.s.w(strip.p[0], valve[0])[1], a[2]]), e, self.plan.way(strip.n[strip.seg(path[0][0])]), r, valve[1])
                else:
                    self.flange(a + (b - a) * (0.35 + 0.3 * roll[(i + q) % 8]), e, out, r)

    def flange(self, at, e, up, r):
        k, sides = self.k, (8, 12, 18)[self.p['detail']]
        t = max(0.22 * r, 0.8 * k)
        for x in (-1, 1):
            self.kit.beam('flanges', round_section(1.65 * r, sides), at + e * x * 0.1 * t, at + e * x * t, up=up)

    def valve(self, at, e, up, r, reach):
        k, kit, sides = self.k, self.kit, (8, 12, 18)[self.p['detail']]
        for x in (-1, 1):
            self.flange(at + e * x * 2.6 * r, e, up, r)
        kit.beam('valves', round_section(1.4 * r, sides), at - e * 2.2 * r, at + e * 2.2 * r, up=up)
        kit.beam('valves', round_section(0.9 * r, sides), at, at + up * 2.6 * r, up=e)
        kit.beam('flanges', round_section(0.2 * r, 6), at + up * 2.6 * r, at + up * (reach + 0.2 * r), up=e)
        w = max(1.5 * r, 7 * k)
        a = np.linspace(0, 2 * math.pi, (10, 16, 28)[self.p['detail']] + 1)[:-1]
        side = np.cross(e, up)
        ring = at + up * reach + (np.cos(a)[:, None] * e + np.sin(a)[:, None] * side) * w
        kit.sweep('wheels', round_section(max(0.12 * w, 0.8 * k), 6), ring, closed=True)
        for v in (e, side):
            kit.beam('wheels', round_section(max(0.08 * w, 0.6 * k), 5), at + up * reach - v * w, at + up * reach + v * w, up=up)

    def hold(self, c, path, r, mine):
        """Arms out from the structure to each pipe."""
        s, k, h, kit, strip = self.s, self.k, self.h, self.kit, self.strips[c]
        arm = l_section(5 * h, 5 * h, 0.7 * h)
        o = max(q[1] for q in path)
        for a, b in zip(path[:-1], path[1:]):
            if a[1] < 0 or b[1] < 0:
                continue
            if abs(a[0] - b[0]) > 1e-6:                    # along: rests on an arm at each upright
                lo, hi = sorted((a[0], b[0]))
                for q0, q1, bay, _ in strip.bays:
                    if lo + 2.5 * r < q0 < hi - 2.5 * r and a[2] < s.top_of(bay.m) and self.room(
                            c, mine, q0 - 3 * h, q0 + 3 * h, 0, o + r + 2 * k, a[2] - r - 6 * h, a[2] - r):
                        kit.beam('additions', arm, self.bent(c, q0, 0, a[2] - r - 2.6 * h), self.bent(c, q0, o + r + 2 * k, a[2] - r - 2.6 * h))
            else:                                          # up: clipped to the rail along each level
                bay = strip.bay(a[0])
                lo, hi = sorted((a[2], b[2]))
                for lev in range(1, (bay[2].m if bay else 0) + 1):
                    y = s.rail_y(lev)
                    if lo + 2.5 * r < y < hi - 2.5 * r and self.room(c, mine, a[0] - 3 * h, a[0] + 3 * h, 0, o - 0.8 * r, y - 3 * h, y + 3 * h):
                        kit.beam('additions', arm, self.bent(c, a[0], 0, y), self.bent(c, a[0], o - 0.8 * r, y))
                        kit.beam('additions', round_section(r + 0.7 * k, 12), self.bent(c, a[0], o, y - 2 * k), self.bent(c, a[0], o, y + 2 * k), up=self.plan.way(strip.d[0]))

    def draw_strut(self, c, ends, y0, y1):
        s, h, k = self.s, self.h, self.k
        o = s.look['post'] + 1.0 * h
        n = self.plan.way(self.strips[c].n[self.strips[c].seg(sum(ends) / 2)])
        i = self.strips[c].seg(sum(ends) / 2)
        a, b = self.world(c, ends[0], o, y0, i), self.world(c, ends[1], o, y1, i)
        self.kit.beam('additions', l_section(6.5 * h, 6.5 * h, 0.8 * h), a, b, up=n)
        for q in (a, b):                                   # gusset plates
            self.kit.beam('additions', rect_section(17 * h, 0.8 * h), q - UP * 9 * h - n * 0.6 * h, q + UP * 9 * h - n * 0.6 * h, up=np.cross(UP, n))

    def draw_lamp(self, c, q, y, tall):
        k, kit = self.k, self.kit
        at = lambda o, z: self.world(c, q, o, z)
        o = self.s.look['post'] + 2.4 * k
        n = self.plan.way(self.strips[c].n[self.strips[c].seg(q)])
        line = np.array([at(o, y), at(o, y + tall), at(o + 42 * k, y + tall + 12 * k)])
        kit.sweep('additions', round_section(2.0 * k, 8), rounded(line, 16 * k, 4)[0])
        tip, e = line[-1], unit(n * 0.55 - UP)
        side = np.cross(UP, n)
        kit.beam('additions', rect_section(24 * k, 16 * k, 1.5 * k), tip - e * 3 * k, tip + e * 5 * k, up=side)
        kit.beam('lamps', rect_section(20 * k, 12 * k), tip + e * 5 * k, tip + e * 5.8 * k, up=side)

    def draw_hoist(self, c, a, b, y, drop):
        """A beam with a hook, for getting things up."""
        s, k, h, kit = self.s, self.k, self.h, self.kit
        mid = (a + b) / 2
        i = self.strips[c].seg(mid)
        at = lambda q, o, z: self.world(c, q, o, z, i)
        top = s.top_of(self.strips[c].bay(mid)[2].m)
        d = self.plan.way(self.strips[c].d[self.strips[c].seg(mid)])
        inn = -(s.W - 2 * s.look['post'])
        for o in (-s.look['post'] - 8 * k, inn + 8 * k):
            for q in (mid - 45 * k, mid + 45 * k):
                kit.beam('additions', rect_section(8 * h, 8 * h, 0.5 * h), at(q, o, top), at(q, o, y - 8 * h), up=d)
            kit.beam('additions', self.steel(12), at(mid - 50 * k, o, y - 14 * h), at(mid + 50 * k, o, y - 14 * h))
        kit.beam('hoist', i_section(16 * h, 9 * h, 0.8 * h, 1.2 * h), at(mid, inn, y), at(mid, 115 * k, y))
        kit.beam('hoist', rect_section(16 * k, 14 * k, 2 * k), at(mid, 82 * k, y - 24 * k), at(mid, 108 * k, y - 24 * k))
        kit.beam('flanges', round_section(0.9 * k, 6), at(mid, 95 * k, y - 32 * k), at(mid, 95 * k, y - drop), up=d)
        ring = np.linspace(-0.5 * math.pi * 0.9, math.pi * 1.15, 12)
        hook = np.array([at(mid, 95 * k + math.cos(t) * 5 * k, y - drop - 6 * k - math.sin(t) * 5 * k) for t in ring])
        kit.sweep('flanges', round_section(1.3 * k, 6), np.concatenate([[at(mid, 95 * k, y - drop + 1 * k)], hook]))
