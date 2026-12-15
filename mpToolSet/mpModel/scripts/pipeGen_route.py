"""pipeGen_route -- the surfaces pipes run over, and finding ways across them.

A Domain is a stretch of surface laid out flat in u and v (cm). Walls that meet
at upright corners are joined into one, so a pipe can carry on round a building.
"""
import heapq
import math

import numpy as np

from modelKit_beams import UP
from panelGen_surface import cross2, unit


def closest(p, tri):
    """Nearest spot on some triangles: (distance, which, weights)."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    n = np.cross(b - a, c - a)
    nn = np.maximum((n * n).sum(1), 1e-18)
    w1 = (np.cross(p - a, c - a) * n).sum(1) / nn
    w2 = (np.cross(b - a, p - a) * n).sum(1) / nn
    w = np.stack([1 - w1 - w2, w1, w2], 1)
    out = w.min(1) < 0
    if out.any():
        best, dist = np.zeros((out.sum(), 3)), np.full(out.sum(), np.inf)
        for i, j in ((0, 1), (1, 2), (2, 0)):
            s, e = tri[out, i], tri[out, j]
            t = np.clip(((p - s) * (e - s)).sum(1) / np.maximum(((e - s) ** 2).sum(1), 1e-18), 0, 1)
            far = np.linalg.norm(s + (e - s) * t[:, None] - p, axis=1)
            near = far < dist
            q = np.zeros((len(t), 3))
            q[:, i], q[:, j] = 1 - t, t
            best[near], dist[near] = q[near], far[near]
        w[out] = best
    d = np.linalg.norm((tri * w[:, :, None]).sum(1) - p, axis=1)
    k = int(np.argmin(d))
    return float(d[k]), k, w[k]


class Domain(object):

    def __init__(self, patches, closed=False):
        self.patches, self.closed = patches, closed
        self.chain = len(patches) > 1
        self.off, self.drop = [], []
        u = 0.0
        for p in patches:
            self.off.append(u - p.lo[0])
            self.drop.append(p.lift([[p.lo[0], p.lo[1], 0]])[0][1] - p.lo[1] if self.chain else 0.0)
            u += p.size[0]
        self.lo = np.array([0.0, min(p.lo[1] + d for p, d in zip(patches, self.drop))])
        self.hi = np.array([u, max(p.hi[1] + d for p, d in zip(patches, self.drop))])
        self.size = self.hi - self.lo
        self.ends = np.cumsum([p.size[0] for p in patches])
        self.folds = []                                    # (u, half the turn: positive for an outside corner, normal)
        for a, b, u in zip(patches, patches[1:], self.ends):
            e = self._along(a)
            turn = math.atan2(b.mean @ e, a.mean @ b.mean)
            self.folds.append((float(u), turn / 2, unit(a.mean + b.mean)))
        n = sum(p.mean * p.area for p in patches)
        self.mean = unit(patches[0].mean if self.chain else n)
        self.wall = abs(self.mean[1]) < 0.5
        self.bends = any(not p.flat for p in patches)
        self.area = sum(p.area for p in patches)

    @staticmethod
    def _along(p):
        q = p.lift([[p.lo[0], (p.lo[1] + p.hi[1]) / 2, 0], [p.hi[0], (p.lo[1] + p.hi[1]) / 2, 0]])
        return unit(q[1] - q[0])

    def _which(self, u):
        return np.clip(np.searchsorted(self.ends, u - 1e-9), 0, len(self.patches) - 1)

    def lift(self, uvh):
        """(points, normals) for an array of (u, v, height)."""
        uvh = np.asarray(uvh, float).reshape(-1, 3)
        out, nor = np.empty_like(uvh), np.empty_like(uvh)
        which = self._which(uvh[:, 0])
        for k in np.unique(which):
            on = which == k
            q = uvh[on] - [self.off[k], self.drop[k], 0]
            out[on], nor[on] = self.patches[k].lift(q, normals=True)
        return out, nor

    def inside(self, uv):
        ok = np.zeros(len(uv), bool)
        which = self._which(uv[:, 0])
        for k in np.unique(which):
            p = self.patches[k]
            on = np.flatnonzero(which == k)
            q = uv[on] - [self.off[k], self.drop[k]]
            good = ((q >= p.lo - 1e-9) & (q <= p.hi + 1e-9)).all(1)
            _, best = p._locate(q)
            ok[on] = good & (best > -1e-6)
        return ok

    def squeeze(self, uv):
        """Real size over laid-out size at each spot, whichever way is smaller."""
        e, out = 0.004 * self.size.max(), []
        for d in (np.array([e, 0]), np.array([0, e])):
            a, b = np.clip(uv - d, self.lo, self.hi), np.clip(uv + d, self.lo, self.hi)
            p, q = (self.lift(np.column_stack([x, np.zeros(len(x))]))[0] for x in (a, b))
            out.append(np.linalg.norm(q - p, axis=1) / np.maximum(np.linalg.norm(b - a, axis=1), 1e-9))
        return np.minimum(*out)

    def find(self, p):
        """(how far off the surface, u, v) for a point near it."""
        best = None
        for k, patch in enumerate(self.patches):
            d, t, w = closest(p, patch.pos)
            if best is None or d < best[0] - 1e-9:
                uv = (patch.uv[t] * w[:, None]).sum(0)
                best = d, uv[0] + self.off[k], uv[1] + self.drop[k]
        return best

    def frame(self, uv, h, d):
        """Where a spot on a run is, which way it's going there, and the way out."""
        uv, d = np.asarray(uv, float).reshape(-1, 2), np.broadcast_to(np.asarray(d, float), (len(np.asarray(uv).reshape(-1, 2)), 2))
        h = np.broadcast_to(np.asarray(h, float), (len(uv),))
        e = 0.002 * self.size.max()
        p, n = self.lift(np.column_stack([uv, h]))
        a, _ = self.lift(np.column_stack([uv - d * e, h]))
        b, _ = self.lift(np.column_stack([uv + d * e, h]))
        t = unit(b - a)
        n = unit(n - (n * t).sum(1)[:, None] * t)
        return p, t, n

    def trace(self, uv, h, fine, fold):
        """A flat path to a bent one: (points, normals, corner radius at each).
        fold(half turn) gives the radius to go round a corner at."""
        uv = np.asarray(uv, float)
        rows, marks = [uv[0]], [None]
        step = self.patches[0].step(fine) if self.bends else None
        for a, b in zip(uv[:-1], uv[1:]):
            cut = sorted([((u - a[0]) / (b[0] - a[0]), i) for i, (u, _, _) in enumerate(self.folds)
                          if min(a[0], b[0]) + 1e-6 < u < max(a[0], b[0]) - 1e-6]) if abs(b[0] - a[0]) > 1e-9 else []
            if self.bends:
                n = max(int(math.ceil((np.abs(b - a) / step).max())), 1)
                n = min(n, 400)
                for f in np.arange(1, n) / n:
                    rows.append(a + (b - a) * f)
                    marks.append(None)
            for f, i in cut:
                rows.append(a + (b - a) * f)
                marks.append(i)
            rows.append(b)
            marks.append(None)
        rows = np.array(rows)
        p, n = self.lift(np.column_stack([rows, np.full(len(rows), h)]))
        r = np.zeros(len(rows))
        for k, i in enumerate(marks):
            if i is None:
                continue
            u, half, nor = self.folds[i]
            patch = self.patches[i]
            q = patch.lift([[u - self.off[i], rows[k, 1] - self.drop[i], h]])[0]
            p[k] = q + self._along(patch) * h * math.tan(half)
            n[k], r[k] = nor, fold(abs(half)) if half > 0 else fold(None)
        return p, n, r


def domains(patches, k):
    """Join walls that meet at upright corners; everything else stands alone."""
    flat = [p for p in patches if p.flat and abs(p.mean[1]) < 0.05]
    rest = [p for p in patches if not any(p is q for q in flat)]
    left, right = {}, {}
    for i, p in enumerate(flat):
        lo, hi = p.lift([[p.lo[0], p.lo[1], 0], [p.hi[0], p.lo[1], 0]])
        y0, y1 = p.lift([[p.lo[0], p.lo[1], 0], [p.lo[0], p.hi[1], 0]])[:, 1]
        left[i], right[i] = (lo, min(y0, y1), max(y0, y1)), (hi, min(y0, y1), max(y0, y1))
    follow = {}
    for i in right:
        for j in left:
            if i == j or j in follow.values():
                continue
            a, b = right[i], left[j]
            gap = np.linalg.norm((a[0] - b[0]) * [1, 0, 1])
            same = min(a[2], b[2]) - max(a[1], b[1])
            if gap < 0.02 * k + 1e-4 * max(flat[i].size.max(), 1e-9) and same > 0.3 * min(a[2] - a[1], b[2] - b[1]) and \
                    flat[i].mean @ flat[j].mean > -0.9:
                follow[i] = j
                break
    out, done = [], set()
    starts = [i for i in range(len(flat)) if i not in follow.values()]
    # a closed ring begins just before its front wall, which puts the gap between ends round the back
    front = sorted(range(len(flat)), key=lambda i: -(flat[i].mean @ [0.1, 0, 1]) * flat[i].size[0])
    before = {j: i for i, j in follow.items()}
    for i in starts + [before.get(i, i) for i in front] + front:
        if i in done:
            continue
        row = []
        while i is not None and i not in done:
            row.append(i)
            done.add(i)
            i = follow.get(i)
        out.append(Domain([flat[q] for q in row], closed=i is not None and i == row[0]))
    return out + [Domain([p]) for p in rest]


class Router(object):
    """Keeps track of what's taken on one domain, and finds clear ways across it."""

    def __init__(self, dom, cell, edge, layers, holes=(), pinch=0.0):
        self.dom = dom
        self.c = max(cell, dom.size.max() / 500)
        self.pad = 2
        self.n = (np.ceil(dom.size / self.c).astype(int)).clip(1, None)
        u, v = np.meshgrid((np.arange(self.n[0]) + 0.5) * self.c, (np.arange(self.n[1]) + 0.5) * self.c, indexing='ij')
        uv = np.column_stack([u.ravel(), v.ravel()]).clip(0, dom.size) + dom.lo
        ok = dom.inside(uv)
        if dom.bends and pinch:                            # near a ball's poles, side by side turns into on top of
            wide = dom.squeeze(uv) > pinch
            if (ok & wide).sum() > 0.2 * ok.sum():
                ok &= wide
        ok = ok.reshape(self.n)
        self.free = np.zeros(self.n + 2 * self.pad, bool)
        self.free[self.pad:-self.pad, self.pad:-self.pad] = ok
        for lo, hi in holes:                               # doors and windows
            a, b = self._cell(lo), self._cell(hi) + 1
            self.free[max(a[0], 0):max(b[0], 0), max(a[1], 0):max(b[1], 0)] = False
        self.edge = edge
        near = ~self.free
        r = int(round(edge / self.c))
        if r:
            from modelKit_plan import _grow
            near = _grow(_grow(near, r, 0), r, 1)
        self.near = near
        self.taken = [np.zeros_like(near) for _ in range(layers)]
        self.sums = [None] * layers
        self.only = [None] * layers                        # the same, ignoring the margin
        for i in range(layers):
            self._sum(i)

    def _cell(self, q):
        return (np.floor((np.asarray(q, float) - self.dom.lo) / self.c)).astype(int) + self.pad

    def _sum(self, i):
        s = lambda m: np.pad(np.cumsum(np.cumsum(m, 0, dtype=int), 1), ((1, 0), (1, 0)))
        self.sums[i], self.only[i] = s(self.near | self.taken[i]), s(self.taken[i])

    def clear(self, a, b, half, layer, margin=True):
        """Is the strip from a to b, half wide either side, free?"""
        a, b = np.asarray(a, float), np.asarray(b, float)
        lo, hi = self._cell(np.minimum(a, b) - half + 1e-6), self._cell(np.maximum(a, b) + half - 1e-6) + 1
        top = np.array(self.near.shape)
        if margin and ((lo < 0).any() or (hi > top).any()):
            return False
        lo, hi = lo.clip(0, top), hi.clip(0, top)
        s = (self.sums if margin else self.only)[layer]
        return s[hi[0], hi[1]] - s[lo[0], hi[1]] - s[hi[0], lo[1]] + s[lo[0], lo[1]] == 0

    def take(self, a, b, half, layers):
        lo, hi = self._cell(np.minimum(a, b) - half + 1e-6).clip(0, None), self._cell(np.maximum(a, b) + half - 1e-6) + 1
        for i in layers:
            self.taken[i][lo[0]:max(hi[0], 0), lo[1]:max(hi[1], 0)] = True
            self._sum(i)

    def way(self, rng, axis, half, leg, reach, wander, layer, calm):
        """A path across, mostly along one axis, as corner points. None if there's no room.
        leg is the least distance between turns; nothing turns within calm of a corner."""
        dom = self.dom
        lines = []
        for k in (0, 1):
            room = dom.size[k] - 2 * (half + self.edge)
            if room < 0:
                return None
            m = min(int(room // leg), 160)
            spare = room - m * leg
            lines.append(dom.lo[k] + half + self.edge + spare * (rng.random() if wander or m else 0.5) + np.arange(m + 1) * leg)
        us, vs = lines
        nu, nv = len(us), len(vs)
        if len(lines[axis]) < 2:
            return None
        still = np.array([any(abs(u - f[0]) < calm(f[1]) for f in dom.folds) for u in us])
        okay = np.array([[self.clear((u, v), (u, v), half, layer) for v in vs] for u in us])
        if axis == 0:
            okay_end = okay & ~still[:, None]
        else:
            okay = okay & ~still[:, None]
            okay_end = okay
        if not okay_end.any():
            return None
        rough = 1 + wander * 4 * rng.random((nu, nv))
        span = lines[axis]
        need = reach * (span[-1] - span[0])
        open_ = {}

        def link(i, j, x, y):
            key = (i, j, x, y) if (i, j) < (x, y) else (x, y, i, j)
            if key not in open_:
                open_[key] = self.clear((us[i], vs[j]), (us[x], vs[y]), half, layer)
            return open_[key]

        tries = np.argwhere(okay_end)
        along = span[tries[:, axis]]
        tries = tries[along <= span[0] + max(span[-1] - span[0] - need, 0) * (rng.random() * 0.999 + 1e-3) + 0.5 * leg]
        if not len(tries):
            return None
        rng.shuffle(tries)
        for s in tries[:6].tolist():
            first = (0.0, s[0], s[1], axis)
            heap, dist, came = [first], {(s[0], s[1], axis): 0.0}, {}
            want = int(rng.integers(0, len(lines[1 - axis])))
            best = None
            while heap:
                d, i, j, way = heapq.heappop(heap)
                if d > dist.get((i, j, way), np.inf) + 1e-9:
                    continue
                go = span[(i, j)[axis]] - span[s[axis]]
                if go >= need - 0.5 * leg and okay_end[i, j] and go > 0 and way == axis:
                    score = d + abs((i, j)[1 - axis] - want) * leg * 7 * min(2 * wander, 1)
                    if best is None or score < best[0]:
                        best = score, (i, j, way)
                    if not wander:
                        break
                for way2, di, dj in ((0, 1, 0), (0, -1, 0), (1, 0, 1), (1, 0, -1)):
                    x, y = i + di, j + dj
                    if not (0 <= x < nu and 0 <= y < nv) or not okay[x, y]:
                        continue
                    if (di, dj)[axis] < 0:                 # never back the way it came
                        continue
                    if way2 != way and still[i]:
                        continue
                    if way2 == 1 and still[i]:
                        continue
                    if not link(i, j, x, y):
                        continue
                    back = came.get((i, j, way))
                    if back and (back[0], back[1]) == (x, y):
                        continue
                    nd = d + leg * rough[x, y] * (1 if way2 == axis else 1.2) + (leg * (2.5 - 2.2 * wander) if way2 != way else 0)
                    if nd < dist.get((x, y, way2), np.inf) - 1e-9:
                        dist[x, y, way2] = nd
                        came[x, y, way2] = (i, j, way)
                        heapq.heappush(heap, (nd, x, y, way2))
            if best:
                path, at = [], best[1]
                while at is not None:
                    path.append((us[at[0]], vs[at[1]]))
                    at = came.get(at)
                path = np.array(path[::-1])
                keep = [0] + [q for q in range(1, len(path) - 1)
                              if abs(cross2(path[q] - path[q - 1], path[q + 1] - path[q])) > 1e-6] + [len(path) - 1]
                return path[keep]
        return None
