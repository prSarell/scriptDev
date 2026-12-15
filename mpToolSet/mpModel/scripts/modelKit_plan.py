"""modelKit_plan -- an object seen from above: its outline and how high it is.

Used to stand things beside an object. Plain numpy, no Maya. Points in the plan
are (a, b), measured along the object's own two level directions, A and B.
"""
import math

import numpy as np

from modelKit_beams import UP, ray
from panelGen_surface import PanelGenError, cross2, unit


class Plan(object):

    def __init__(self, surface, k, cells=420):
        self.k = k
        self.tri = surface.verts[surface.tris]
        pts = self.tri.reshape(-1, 3)
        if not len(pts):
            raise PanelGenError('There are no faces there to work with.')
        self.base, self.top = float(pts[:, 1].min()), float(pts[:, 1].max())
        self.A = self._square(surface)
        self.B = np.cross(self.A, UP)
        self.flat = np.stack([pts @ self.A, pts @ self.B], 1)
        size = max(float(np.ptp(self.flat, axis=0).max()), 1e-6)
        self.cell = size / cells
        self.lo = self.flat.min(0) - 2 * self.cell
        self.shape = tuple((np.ceil((self.flat.max(0) - self.lo) / self.cell) + 3).astype(int))
        self.high = np.full(self.shape, -np.inf)
        self._draw(np.concatenate([self.flat, pts[:, 1:2]], 1).reshape(-1, 3, 3))

    def _square(self, surface):
        """The way most of its walls (or edges) run, so a square building reads as square."""
        n, w = surface.normal, surface.area * (1 - np.abs(surface.normal[:, 1]))
        if w.sum() < 0.02 * surface.area.sum():
            v = surface.verts[surface.tris]
            e = (np.roll(v, -1, 1) - v).reshape(-1, 3)
            n, w = e, np.linalg.norm(e[:, [0, 2]], axis=1)
        a = np.arctan2(n[:, 2], n[:, 0])
        turn = math.atan2((w * np.sin(4 * a)).sum(), (w * np.cos(4 * a)).sum()) / 4
        return np.array([math.cos(turn), 0, math.sin(turn)])

    def _draw(self, tri):
        """Colour in every cell the object covers, with its height."""
        step = np.linalg.norm(np.roll(tri[:, :, :2], -1, 1) - tri[:, :, :2], axis=2).max(1)
        n = np.ceil(step / (0.6 * self.cell)).astype(int).clip(1, None)
        for size in np.unique(n):
            group = tri[n == size]
            i, j = np.meshgrid(np.arange(size + 1), np.arange(size + 1), indexing='ij')
            ok = i + j <= size
            u, v = i[ok] / size, j[ok] / size
            bary = np.stack([1 - u - v, u, v], 1)
            some = max(int(3e6 // len(bary)), 1)
            for at in range(0, len(group), some):
                p = np.einsum('sc,tcx->tsx', bary, group[at:at + some]).reshape(-1, 3)
                c = ((p[:, :2] - self.lo) / self.cell).astype(int)
                np.maximum.at(self.high, (c[:, 0], c[:, 1]), p[:, 2])

    def world(self, q, y=0.0):
        q = np.asarray(q, float)
        return q[..., :1] * self.A + q[..., 1:2] * self.B + UP * np.asarray(y, float)[..., None]

    def way(self, d):
        """A direction in the plan, as one in the scene."""
        return self.A * d[0] + self.B * d[1]

    def height(self, p, d, n, half, depth):
        """The highest the object gets just inside its outline at p, or None.
        d runs along the outline and n points out of it."""
        u = np.linspace(-half, half, max(int(2 * half / self.cell), 2) + 1)
        v = np.linspace(-1.5 * self.cell, depth, max(int(depth / self.cell), 2) + 3)
        q = p + u[:, None, None] * d - v[None, :, None] * n
        c = ((q.reshape(-1, 2) - self.lo) / self.cell).astype(int)
        c = c[((c >= 0) & (c < self.shape)).all(1)]
        got = self.high[c[:, 0], c[:, 1]]
        return float(got.max()) if len(got) and np.isfinite(got.max()) else None

    def wall(self, at, out, far):
        """How far it is from a point back to the object, or None."""
        t, _ = ray(np.asarray(at, float), -np.asarray(out, float), self.tri)
        return float(t[0]) if len(t) and t[0] < far else None

    def loops(self, close=0.0, tol=0.0):
        """Outlines, anticlockwise, biggest first. close fills gaps narrower than twice that;
        tol is how far straight lines may cut the corner on curves."""
        r = int(math.ceil(close / self.cell))
        pad = r + 2
        m = np.pad(np.isfinite(self.high), pad)
        if r:
            for axis in (0, 1):
                m = _grow(m, r, axis)
            m = ~_grow(_grow(~m, r, 0), r, 1)
        lo = self.lo - pad * self.cell
        out = []
        for loop in _trace(m):
            p = _thin(loop.astype(float) * self.cell + lo, 1.7 * self.cell)
            if len(p) < 3:
                continue
            far = ((p[:, None] - self.flat[None]) ** 2).sum(-1) if len(self.flat) * len(p) < 3e6 else None
            for i in range(len(p)):                        # back onto the object's real corners
                d = far[i] if far is not None else ((self.flat - p[i]) ** 2).sum(1)
                j = int(np.argmin(d))
                if d[j] < (2.6 * self.cell) ** 2:
                    p[i] = self.flat[j]
            p = p[np.linalg.norm(p - np.roll(p, 1, 0), axis=1) > 1e-6 * self.cell]
            p = _thin(p, max(tol, 0.35 * self.cell))
            area = cross2(p, np.roll(p, -1, 0)).sum() / 2 if len(p) > 2 else 0.0
            if len(p) > 2 and area > 0:
                out.append((area, p))
        out.sort(key=lambda q: -q[0])
        return [p for area, p in out if area > 0.01 * out[0][0]]

    def bulge(self, a, b, tol):
        """How far the object sticks out past an outline edge it was simplified to."""
        d = unit(b - a)
        n = np.array([d[1], -d[0]])
        q = self.flat - a
        u, v = q @ d, q @ n
        v = v[(u > 0) & (u < np.linalg.norm(b - a)) & (v > 0) & (v < tol + 4 * self.cell)]
        return float(v.max()) if len(v) else 0.0


def _grow(m, r, axis):
    c = np.cumsum(m, axis=axis, dtype=int)
    n = m.shape[axis]
    hi, lo = np.minimum(np.arange(n) + r, n - 1), np.arange(n) - r - 1
    return c.take(hi, axis) - np.where((lo >= 0).reshape([-1 if i == axis else 1 for i in (0, 1)]), c.take(np.maximum(lo, 0), axis), 0) > 0


def _trace(m):
    """Walk round the outside of every blob of cells, anticlockwise."""
    step = {}
    for (da, db), (p, q) in (((0, -1), ((0, 0), (1, 0))), ((1, 0), ((1, 0), (1, 1))), ((0, 1), ((1, 1), (0, 1))), ((-1, 0), ((0, 1), (0, 0)))):
        edge = np.argwhere(m & ~np.roll(m, (-da, -db), (0, 1)))
        for c in edge.tolist():
            step.setdefault((c[0] + p[0], c[1] + p[1]), []).append((c[0] + q[0], c[1] + q[1]))
    out = []
    while step:
        start = at = next(iter(step))
        loop, d = [], (0, 0)
        while at in step:
            nxt = step[at]
            # where two blobs touch at a corner, keep to the same one
            k = max(range(len(nxt)), key=lambda j: d[0] * (nxt[j][1] - at[1]) - d[1] * (nxt[j][0] - at[0])) if len(nxt) > 1 else 0
            to = nxt.pop(k)
            if not nxt:
                del step[at]
            loop.append(at)
            d, at = (to[0] - at[0], to[1] - at[1]), to
            if at == start:
                break
        out.append(np.array(loop))
    return [p for p in out if cross2(p, np.roll(p, -1, 0)).sum() > 0]


def _thin(p, tol):
    """Fewest points that keep a closed outline within tol."""
    if len(p) < 4:
        return p
    i = int(np.argmax(((p - p.mean(0)) ** 2).sum(1)))
    p = np.roll(p, -i, 0)
    j = int(np.argmax(((p - p[0]) ** 2).sum(1)))
    q = np.concatenate([p, p[:1]])
    keep, stack = {0, j}, [(0, j), (j, len(p))]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        d = q[b] - q[a]
        long_ = np.linalg.norm(d)
        s = q[a + 1:b] - q[a]
        off = np.abs(cross2(d, s)) / long_ if long_ > 1e-12 else np.linalg.norm(s, axis=1)
        c = int(np.argmax(off))
        if off[c] > tol:
            keep.add(a + 1 + c)
            stack += [(a, a + 1 + c), (a + 1 + c, b)]
    return p[sorted(keep)]
