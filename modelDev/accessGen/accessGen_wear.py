"""accessGen_wear -- years of use: nothing quite level, plumb or straight any more.

The whole structure settles and leans, each joint of a scaffold ends up a little out
of place, and odd spots get knocked. All of it moves every point near by the same
amount, so a rail, its post and the toeboard go together and stay joined. Lengths
between joints stay straight: it's their angles that are no longer perfect.
"""
import math

import numpy as np

from modelKit_beams import UP
from panelGen_surface import unit

BENT = ('braces', 'toeboards')                             # thin pieces that bow between their ends


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class Wear(object):

    def __init__(self, job, spots, chance, joints=None):
        """spots are places that could be knocked; chance is how many are, at full wear."""
        self.k, self.much, self.kit, plan = job.k, job.p['wear'], job.kit, job.plan
        k, kit = self.k, job.kit
        self.base = plan.base if plan is not None else min((q[1] for q in job.points), default=0.0) if job.points is not None else 0.0
        self.walls, self.plan = None, plan
        self.mid = np.array([0, self.base, 0.0])
        if plan is not None:
            self.A, self.B = plan.A, plan.B
            self.mid = plan.world(plan.flat.mean(0), plan.base)
            loops = plan.loops()
            self.walls = np.concatenate([np.stack([q, np.roll(q, -1, 0)], 1) for q in loops]) if loops else None
        # slow waves: each joint ends up somewhere slightly different
        d = kit.dice(60)
        way = unit(d.normal(size=(3, 6, 3)) * [1, 0.45, 1])
        long_ = np.concatenate([d.uniform(480, 800, (3, 3)), d.uniform(800, 1500, (3, 3))], 1) * k
        self.waves = way * (2 * math.pi / long_)[..., None]
        self.start = d.uniform(0, 2 * math.pi, (3, 6))
        self.joints = joints
        self.wavy = 1.0 if joints is None else 0.3
        self.lean = unit(d.normal(size=(2, 3)) * [1, 0, 1]) * (2 * math.pi / (d.uniform(2200, 4500, 2) * k))[:, None]
        self.lean_start = d.uniform(0, 2 * math.pi, 2)
        # knocks: more wear adds new ones and deepens the old
        spots = np.asarray(spots, float).reshape(-1, 3)
        d = kit.dice(61)
        n = len(spots)
        rank, size, push, dir_ = d.random(n), d.uniform(38, 105, n) * k, d.uniform(0.10, 0.24, n), unit(d.normal(size=(n, 3)) * [1, 0.35, 1] - [0, 0.25, 0])
        late = rank / max(chance, 1e-6)
        on = late < self.much
        self.at, self.size = spots[on], size[on]
        self.push = (dir_ * (size * push * np.clip((self.much - late) / 0.35, 0, 1))[:, None])[on]

    # ── while it's being drawn ───────────────────────────────────────────────

    def _cuts(self, part, a, b, long_):
        """Where along a length it needs extra points to be able to bend."""
        k = self.k
        if long_ < 40 * k:
            return []
        cut = []
        if self.joints is not None:
            cut = self.joints.cuts(part, a, b, long_)
        elif long_ > 300 * k:
            cut = list(np.linspace(0, 1, int(math.ceil(long_ / (125 * k))) + 1)[1:-1])
        if len(self.at):
            d = (b - a) / long_
            s = (self.at - a) @ d
            off = np.linalg.norm(self.at - a - s[:, None] * d, axis=1)
            for i in np.where((off < 0.85 * self.size) & (s > -self.size) & (s < long_ + self.size))[0]:
                half = math.sqrt(self.size[i] ** 2 - off[i] ** 2)
                n = (2, 3, 5)[self.kit.detail]
                cut += [q for q in (s[i] + half * np.arange(-n, n + 1) / n) / long_]
        out, least = [], 5 * k / long_                     # none on top of each other
        for q in sorted(cut):
            if least < q < 1 - least and (not out or q - out[-1] > least):
                out.append(float(q))
        return out

    def rings(self, part, a, b, f, bow):
        long_ = float(np.linalg.norm(b - a))
        if bow is None and part in BENT and long_ > 60 * self.k:
            d = self.kit.dice(62, *(int(abs(q) * 10 / self.k) % 99991 for q in np.concatenate([a, b])))
            r, v = d.random(2), d.uniform(-1, 1, 3)
            if r[0] < 0.75 * self.much:
                e = (b - a) / long_
                bow = unit(v - (v @ e) * e + 1e-9) * min(0.022 * long_, 5 * self.k) * (0.4 + 0.6 * r[1]) * self.much
                f = np.linspace(0, 1, (4, 6, 8)[self.kit.detail] + 1)
        cut = self._cuts(part, a, b, long_)
        if cut:
            near = [q for q in cut if np.abs(f - q).min() > 3 * self.k / long_]
            f = np.sort(np.concatenate([f, near]))
        return f, bow

    def split(self, part, p, ups, closed):
        out, side = [], []
        n = len(p)
        for i in range(n):
            out.append(p[i])
            if ups is not None:
                side.append(ups[i])
            if i == n - 1 and not closed:
                break
            j = (i + 1) % n
            for q in self._cuts(part, p[i], p[j], float(np.linalg.norm(p[j] - p[i]))):
                out.append(p[i] + (p[j] - p[i]) * q)
                if ups is not None:
                    side.append(ups[i] + (ups[j] - ups[i]) * q)
        return np.array(out), None if ups is None else np.array(side)

    # ── once it's finished ───────────────────────────────────────────────────

    def bend(self, parts):
        for m in parts.values():
            for i in range(0, len(m.verts), 20000):
                m.verts[i:i + 20000] += self.move(m.verts[i:i + 20000])

    def move(self, v):
        k = self.k
        q, up = v - self.mid, v[:, 1] - self.base
        go = np.sin(np.einsum('pi,cwi->pcw', q, self.waves) + self.start).sum(-1) * np.array([3.6, 3.0, 3.6]) * k * self.wavy
        if self.joints is not None:
            go += self.joints.move(v)
        lean = np.sin(q @ self.lean.T + self.lean_start) * (9 * k * np.clip(up / (900 * k), 0, 1.5))[:, None]
        go[:, [0, 2]] += lean
        go *= self.much
        for at, size, push in zip(self.at, self.size, self.push):
            d2 = ((v - at) ** 2).sum(1) / size ** 2
            hit = d2 < 1
            go[hit] += push * ((1 - d2[hit]) ** 2)[:, None]
        size = np.linalg.norm(go, axis=1)
        go *= (np.tanh(size / (32 * k)) * 32 * k / np.maximum(size, 1e-9))[:, None]
        go[:, 1] *= _ease(up / (70 * k))                   # feet stay on the ground
        if self.walls is not None:
            self._keep_off(v, go)
        return go

    def _keep_off(self, v, go):
        """What's against the object stays against it, and nothing is pushed into it."""
        k, plan = self.k, self.plan
        flat = np.stack([v @ self.A, v @ self.B], 1)
        least = np.full(len(v), np.inf)
        for a, b in self.walls:                            # every wall near by, so inside corners work too
            e = b - a
            to = flat - (a + e * np.clip((flat - a) @ e / max(e @ e, 1e-12), 0, 1)[:, None])
            far = np.linalg.norm(to, axis=1)
            least = np.minimum(least, far)
            i = np.where(far < 45 * k)[0]
            if not len(i):
                continue
            out = to[i] / np.maximum(far[i], 1e-9)[:, None]
            out[far[i] < 0.05 * k] = unit(np.array([e[1], -e[0]]))     # right on the wall: straight out from it
            out = out[:, :1] * self.A + out[:, 1:] * self.B
            was = (go[i] * out).sum(1)
            go[i] += out * (np.clip(was, -18 * k, 18 * k) * _ease(far[i] / (45 * k)) - was)[:, None]
        go[:, 1] *= _ease(least / (25 * k))                # level with the roof where it meets it
        over, high = self._roof(flat)                      # standing on the roof, not sunk into it
        if over.any():
            to = flat[over] + np.stack([go[over] @ self.A, go[over] @ self.B], 1)
            on, now = self._roof(to)
            rise = np.where(on, np.clip(now - high[over], 0, 12 * k), 0)
            go[over, 1] = np.maximum(go[over, 1], rise)

    def _roof(self, flat):
        """Which points are above the object, and how high it is there."""
        plan = self.plan
        c = ((flat - plan.lo) / plan.cell).astype(int)
        ok = ((c >= 0) & (c < plan.shape)).all(1)
        high = np.full(len(flat), -np.inf)
        high[ok] = plan.high[c[ok, 0], c[ok, 1]]
        on = np.isfinite(high)
        return on, np.where(on, high, 0.0)


class Joints(object):
    """Where the posts of a scaffold meet each level, and how far out of place each one is."""

    def __init__(self, s):
        self.s, k, plan = s, s.k, s.plan
        p, go, seg = [], [], []
        high = max(b.m for chain, _ in s.chains for b in chain) + 2
        for c, (chain, closed) in enumerate(s.chains):
            first = len(p)
            ends = [b.a.o for b in chain] + ([] if closed else [chain[-1].b.o])
            for i, q in enumerate(ends):
                p.append(q)
                go.append(s.kit.dice(65, c, i).uniform(-1, 1, (high + 1, 3)) * np.array([13, 12, 13]) * k)
            n = len(ends)
            seg += [(first + i, first + (i + 1) % n) for i in range(n if closed else n - 1)]
        self.p, self.go, self.seg, self.high = np.array(p), np.array(go), np.array(seg), high
        lead = []                                          # joints close together, as at corners, move as one
        for i, q in enumerate(self.p):
            same = next((j for j in lead if np.linalg.norm(self.p[j] - q) < 1.5 * s.W), None)
            if same is None:
                lead.append(i)
            else:
                self.go[i] = self.go[same]
        both = [q for chain, _ in s.chains for b in chain for q in (b.a.i, b.a.o, b.b.i, b.b.o)]
        self.all = np.array(both)
        self.A, self.B = plan.A, plan.B

    def cuts(self, part, a, b, long_):
        s, k = self.s, self.s.k
        out = []
        if abs(b[1] - a[1]) > 100 * k:                     # at each level it passes
            y = s.base + s.lift * np.arange(self.high + 1)
            out += list((y - a[1]) / (b[1] - a[1]))
        qa, qb = np.array([a @ self.A, a @ self.B]), np.array([b @ self.A, b @ self.B])
        flat = np.linalg.norm(qb - qa)
        if flat > 60 * k and abs(b[1] - a[1]) > 60 * k and part not in BENT:      # sloping, with things fixed along it
            out += list(np.arange(1, int(long_ / (45 * k)) + 1) * 45 * k / long_)
        if flat > 100 * k:                                 # at each post it passes
            d = (qb - qa) / flat
            to = self.all - qa
            near = np.abs(to[:, 0] * d[1] - to[:, 1] * d[0]) < s.W + 60 * k
            out += sorted(set(np.round((to[near] @ d) / flat, 4)))
        return out

    def move(self, v):
        s = self.s
        q = np.stack([v @ self.A, v @ self.B], 1)
        a, e = self.p[self.seg[:, 0]], self.p[self.seg[:, 1]] - self.p[self.seg[:, 0]]
        t = np.clip(((q[:, None] - a) * e).sum(-1) / np.maximum((e * e).sum(-1), 1e-12), 0, 1)
        far = np.linalg.norm(q[:, None] - (a + e * t[..., None]), axis=-1)
        i = far.argmin(1)
        t = t[np.arange(len(v)), i][:, None]
        up = np.clip((v[:, 1] - s.base) / s.lift, 0, self.high - 1e-6)
        lev = up.astype(int)
        f = (up - lev)[:, None]
        g0, g1 = self.go[self.seg[i, 0]], self.go[self.seg[i, 1]]
        row = np.arange(len(v))
        at = lambda g: g[row, lev] * (1 - f) + g[row, lev + 1] * f
        return at(g0) * (1 - t) + at(g1) * t


def along_levels(scaffold):
    """Places on the outside of a scaffold that could be knocked: one for each bay and level."""
    s, k = scaffold, scaffold.k
    out = []
    for c, (chain, _) in enumerate(s.chains):
        for i, b in enumerate(chain):
            for lev in range(b.m + 1):
                d = s.kit.dice(63, c, i, lev).random(3)
                q = b.a.o + (b.b.o - b.a.o) * d[0]
                if d[2] < 0.2:
                    q = b.a.i + (b.b.i - b.a.i) * d[0]
                out.append(s.w(q, s.top_of(lev) + (10 + 100 * d[1]) * k))
    return out
