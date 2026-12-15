"""panelGen_surface -- turns any set of mesh faces into flat patches to lay panels on.

No Maya in here, only numpy. split() cuts the faces into patches at their
corners. Each Patch has a flat (u, v) layout in roughly cm, with v running up,
and lift() puts anything drawn on that layout back on the real surface.
"""
import math

import numpy as np

BIG = 1e18


class PanelGenError(Exception):
    """Something the user can fix. The message is shown in the window."""


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def cross2(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def components(n, a, b):
    """Label n things, joined by the pairs a-b. Labels are 0..k."""
    lab = np.arange(n)
    while len(a):
        m = np.minimum(lab[a], lab[b])
        new = lab.copy()
        np.minimum.at(new, lab[a], m)
        np.minimum.at(new, lab[b], m)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    return np.unique(lab, return_inverse=True)[1]


class Surface(object):
    """Faces as they came from the scene: Y up, cm."""

    def __init__(self, verts, tris, tri_face, counts, conn):
        self.verts = np.asarray(verts, float)
        self.tris = np.asarray(tris, int).reshape(-1, 3)
        self.tri_face = np.asarray(tri_face, int)
        self.counts, self.conn = np.asarray(counts, int), np.asarray(conn, int)
        v = self.verts[self.tris]
        cr = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
        self.area = np.linalg.norm(cr, axis=1) / 2
        keep = self.area > 1e-10 * max(self.area.max() if len(self.area) else 0, 1e-12)
        self.tris, self.tri_face, self.area = self.tris[keep], self.tri_face[keep], self.area[keep]
        self.normal = unit(cr[keep])

    def flipped(self):
        out = object.__new__(Surface)
        out.__dict__.update(self.__dict__)
        out.tris, out.normal = self.tris[:, ::-1], -self.normal
        starts = np.cumsum(self.counts) - self.counts
        out.conn = np.concatenate([self.conn[s:s + c][::-1] for s, c in zip(starts, self.counts)])
        return out


# ── patches ──────────────────────────────────────────────────────────────────

class Patch(object):
    """One smooth piece of surface and its flat layout.

    uv is (triangles, 3, 2), per corner, so a layout can wrap round on itself:
    period holds the distance in u and v after which it repeats (0 = doesn't).
    """

    def __init__(self, verts, tris, normal, uv, period=(0.0, 0.0), poles=(False, False), kind='flat'):
        self.kind, self.period, self.poles = kind, np.array(period, float), list(poles)
        self.tris = tris
        self.pos = verts[tris]
        self.uv = np.asarray(uv, float)
        area = cross2(self.uv[:, 1] - self.uv[:, 0], self.uv[:, 2] - self.uv[:, 0])
        self._ok = np.abs(area) > 1e-9 * np.abs(area).max()
        self.flat = kind == 'flat'
        self.vnormal = self._normals(verts, tris, normal)
        self.area = float(np.linalg.norm(np.cross(self.pos[:, 1] - self.pos[:, 0],
                                                  self.pos[:, 2] - self.pos[:, 0]), axis=1).sum() / 2)
        self.mean = unit((normal * np.abs(area)[:, None]).sum(0))
        self.lo, self.hi = self.uv.reshape(-1, 2).min(0), self.uv.reshape(-1, 2).max(0)
        for k in (0, 1):
            if self.period[k]:
                self.lo[k], self.hi[k] = 0.0, self.period[k]
        self.size = self.hi - self.lo
        self.up = 1.0 - abs(self.mean[1])         # 1 for a wall, 0 for floor or roof
        self.corners = []
        self._outline()
        self._bins()
        self._bend()

    def _normals(self, verts, tris, normal):
        if self.flat:
            m = unit(normal.mean(0))
            return np.broadcast_to(m, (len(tris), 3, 3)).copy()
        ids, inv = np.unique(tris, return_inverse=True)
        inv = inv.reshape(-1, 3)
        acc = np.zeros((len(ids), 3))
        area = np.linalg.norm(np.cross(self.pos[:, 1] - self.pos[:, 0], self.pos[:, 2] - self.pos[:, 0]), axis=1)
        for k in range(3):
            a = unit(self.pos[:, (k + 1) % 3] - self.pos[:, k])
            b = unit(self.pos[:, (k + 2) % 3] - self.pos[:, k])
            ang = np.arccos(np.clip((a * b).sum(1), -1, 1))
            # by area too, so big flat faces stay flat next to a small bevel
            np.add.at(acc, inv[:, k], normal * (ang * area)[:, None])
        return unit(acc)[inv]

    def _outline(self):
        """Edges with nothing on the other side: uv ends, vertex ids, triangle."""
        t = self.tris
        a, b = t.reshape(-1), t[:, [1, 2, 0]].reshape(-1)
        n = int(t.max()) + 1
        mine, other = a * n + b, b * n + a
        free = ~np.isin(mine, other)
        e = np.flatnonzero(free)
        tri, k = e // 3, e % 3
        self.edge_uv = np.stack([self.uv[tri, k], self.uv[tri, (k + 1) % 3]], 1)
        self.edge_ids = np.stack([a[e], b[e]], 1)
        self.edge_tri, self.edge_corner = tri, k

    def outline_pieces(self, shrink):
        """Outline as loose line pieces, moved in by shrink (cm, one per edge),
        with copies either side where the layout wraps."""
        uv, ids = self.edge_uv, self.edge_ids
        if len(uv):
            d = uv[:, 1] - uv[:, 0]
            length = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
            inward = np.stack([-d[:, 1], d[:, 0]], 1) / length[:, None]
            move = np.zeros((2,) + inward.shape)
            begin = {v: k for k, v in enumerate(ids[:, 0].tolist())}
            end = {v: k for k, v in enumerate(ids[:, 1].tolist())}
            for k, (x, y) in enumerate(ids.tolist()):
                for side, j in ((0, end.get(x, k)), (1, begin.get(y, k))):
                    det = cross2(inward[k], inward[j])
                    if abs(det) < 0.05:
                        move[side, k] = inward[k] * max(shrink[k], shrink[j])
                    else:            # where the two moved edges meet
                        move[side, k] = np.array([
                            shrink[k] * inward[j, 1] - shrink[j] * inward[k, 1],
                            shrink[j] * inward[k, 0] - shrink[k] * inward[j, 0]]) / det
            uv = np.stack([uv[:, 0] + move[0], uv[:, 1] + move[1]], 1)
        out = [uv.reshape(-1, 2, 2)]
        pu, pv = self.period
        if pv:
            # a layout that wraps in v needs its seam closed off
            for base in (0.0, pv):
                q = self.uv - [0, base]
                s = np.sign(q[:, :, 1] + 1e-9)
                for t in np.flatnonzero((s.min(1) < 0) & (s.max(1) > 0)):
                    us = []
                    for k in range(3):
                        p, r = q[t, k], q[t, (k + 1) % 3]
                        if s[t, k] != s[t, (k + 1) % 3]:
                            us.append(p[0] + (r[0] - p[0]) * p[1] / (p[1] - r[1]))
                    if len(us) == 2 and abs(us[0] - us[1]) > 1e-9:
                        for v in (0.0, pv):
                            out.append(np.array([[[us[0], v], [us[1], v]]]))
                if len(out) > 1:
                    break
            if len(out) == 1:                 # the seam runs along mesh edges
                q = self.uv[:, :, 1]
                for k in range(3):
                    on = (np.abs(q[:, k]) < 1e-6) & (np.abs(q[:, (k + 1) % 3]) < 1e-6)
                    for t in np.flatnonzero(on):
                        x, y = self.uv[t, k, 0], self.uv[t, (k + 1) % 3, 0]
                        out.append(np.array([[[x, 0.0], [y, 0.0]], [[x, pv], [y, pv]]]))
            out[0] = np.concatenate([out[0] + [0, j * pv] for j in (-1, 0, 1)]) if len(out[0]) else out[0]
        uv = np.concatenate(out)
        if pu and len(uv):
            uv = np.concatenate([uv + [j * pu, 0] for j in (-1, 0, 1)])
        return uv

    def meet(self, e, normal):
        """Edge e is a corner shared with a side facing along normal. Whatever goes
        below the surface there is cut back to the mitre between the two."""
        t, c = self.edge_tri[e], self.edge_corner[e]
        mine = self.vnormal[t, c]
        along = self.pos[t, (c + 1) % 3] - self.pos[t, c]
        if np.cross(mine, unit(along)) @ normal > 0:
            return                                         # an inside corner: they lean apart
        a, b = self.edge_uv[e]
        d = unit(b - a)
        lean = math.sqrt(max(1 - mine @ normal, 0) / max(1 + mine @ normal, 0.05))     # tan of half the turn
        for k, (p, q, f, g) in enumerate(self.corners):    # carry on a straight run
            if f @ d > 0.99999 and abs(g - lean) < 1e-3 and abs(cross2(d, a - p)) < 1e-5 * self.size.max():
                if np.linalg.norm(q - a) < 1e-6 * self.size.max():
                    self.corners[k] = (p, b, d, lean)
                    return
                if np.linalg.norm(p - b) < 1e-6 * self.size.max():
                    self.corners[k] = (a, q, d, lean)
                    return
        self.corners.append((a, b, d, lean))

    def _mitred(self, uvh):
        """Move anything below the surface in from the corners it would stick out of."""
        low = np.flatnonzero(uvh[:, 2] < -1e-9)
        if not self.corners or not len(low):
            return uvh
        uvh = uvh.copy()
        q, deep = uvh[low, :2], -uvh[low, 2]
        for _ in range(2):                                 # twice, for where three sides meet
            for a, b, d, lean in self.corners:
                need = np.minimum(deep * lean, 0.45 * self.size.min())
                for j in ((-1, 0, 1) if self.period[0] else (0,)):
                    x = q - (a + [j * self.period[0], 0])
                    s, away = x @ d, cross2(d, x)
                    on = (away < need) & (away > -need - 1e-6) & (s > -1e-6) & (s < np.linalg.norm(b - a) + 1e-6)
                    q[on] += (need - away)[on, None] * np.array([-d[1], d[0]])
        uvh[low, :2] = q
        return uvh

    # point lookup

    def _bins(self):
        uv = self.uv[self._ok]
        self._tri = np.flatnonzero(self._ok)
        if self.period.any():                 # copies, so a lookup near the seam lands
            js = [(i, j) for i in ((-1, 0, 1) if self.period[0] else (0,))
                  for j in ((-1, 0, 1) if self.period[1] else (0,))]
            uv = np.concatenate([uv + self.period * j for j in js])
            self._tri = np.tile(self._tri, len(js))
            near = ((uv.max(1) >= self.lo - 1e-6) & (uv.min(1) <= self.hi + 1e-6)).all(1)
            uv, self._tri = uv[near], self._tri[near]
        self._uv = uv
        a, b, c = uv[:, 0], uv[:, 1], uv[:, 2]
        self._det = cross2(b - a, c - a)
        n = len(uv)
        size = np.maximum(self.size, 1e-9)
        cells = min(max(n, 1), 40000)
        nx = int(np.clip(math.sqrt(cells * size[0] / size[1]), 1, 400))
        ny = int(np.clip(cells / nx, 1, 400))
        self._grid = np.array([nx, ny])
        self._cell = size / self._grid
        lo = np.clip(np.floor((uv.min(1) - self.lo) / self._cell - 1e-6), 0, self._grid - 1).astype(int)
        hi = np.clip(np.floor((uv.max(1) - self.lo) / self._cell + 1e-6), 0, self._grid - 1).astype(int)
        w = hi - lo + 1
        k = w.prod(1)
        tri = np.repeat(np.arange(n), k)
        step = np.arange(k.sum()) - np.repeat(np.cumsum(k) - k, k)
        cx = lo[tri, 0] + step % w[tri, 0]
        cy = lo[tri, 1] + step // w[tri, 0]
        cell = cy * nx + cx
        order = np.argsort(cell, kind='stable')
        self._list = tri[order]
        self._count = np.bincount(cell, minlength=nx * ny)
        self._start = np.cumsum(self._count) - self._count

    def _bary(self, t, q):
        a, b, c = self._uv[t, 0], self._uv[t, 1], self._uv[t, 2]
        w1 = cross2(q - a, c - a) / self._det[t]
        w2 = cross2(b - a, q - a) / self._det[t]
        return np.stack([1 - w1 - w2, w1, w2], 1)

    def _locate(self, q):
        cell = np.clip(np.floor((q - self.lo) / self._cell), 0, self._grid - 1).astype(int)
        cell = cell[:, 1] * self._grid[0] + cell[:, 0]
        best = np.full(len(q), -BIG)
        tri = np.zeros(len(q), int)
        live = np.flatnonzero(self._count[cell] > 0)
        k = 0
        while len(live):
            t = self._list[self._start[cell[live]] + k]
            m = self._bary(t, q[live]).min(1)
            better = m > best[live]
            best[live[better]], tri[live[better]] = m[better], t[better]
            k += 1
            live = live[(best[live] < -1e-9) & (self._count[cell[live]] > k)]
        return tri, best

    def _wrap(self, q):
        q = q.copy()
        for k in (0, 1):
            if self.period[k]:
                q[:, k] = np.mod(q[:, k], self.period[k])
        return q

    def lift(self, uvh, normals=False):
        """Points (u, v, height) to 3D."""
        uvh = self._mitred(np.asarray(uvh, float))
        out, nrm = np.empty_like(uvh), np.empty_like(uvh)
        for s in range(0, len(uvh), 200000):
            q = self._wrap(uvh[s:s + 200000, :2])
            tri, best = self._locate(q)
            extra = np.zeros((len(q), 2))
            off = np.flatnonzero(best < -1e-4)
            if len(off) and len(self._edges_all):
                near = self._nearest_edge(q[off])
                extra[off] = q[off] - near
                q[off] = near
                tri[off], _ = self._locate(near)
            w = np.clip(self._bary(tri, q), -0.02, 1.02)
            w /= w.sum(1, keepdims=True)
            t = self._tri[tri]
            p, n = self.pos[t], self.vnormal[t]
            flat = (p * w[:, :, None]).sum(1)
            if not self.flat:                 # round off the facets
                drop = ((flat[:, None] - p) * n).sum(2)
                flat = flat - 0.75 * ((drop * w)[:, :, None] * n).sum(1)
            nn = unit((n * w[:, :, None]).sum(1))
            if len(off):                      # past the edge: carry straight on
                pu, pv = self._slopes(t)
                flat += pu * extra[:, :1] + pv * extra[:, 1:]
            out[s:s + 200000] = flat + nn * uvh[s:s + 200000, 2:]
            nrm[s:s + 200000] = nn
        return (out, nrm) if normals else out

    def _slopes(self, t):
        a, b = self.uv[t, 1] - self.uv[t, 0], self.uv[t, 2] - self.uv[t, 0]
        p, r = self.pos[t, 1] - self.pos[t, 0], self.pos[t, 2] - self.pos[t, 0]
        det = cross2(a, b)[:, None]
        return (p * b[:, 1:] - r * a[:, 1:]) / det, (r * a[:, :1] - p * b[:, :1]) / det

    def _nearest_edge(self, q):
        e = self._edges_all
        a, d = e[:, 0], e[:, 1] - e[:, 0]
        dd = np.maximum((d * d).sum(1), 1e-18)
        out = np.empty_like(q)
        for s in range(0, len(q), 2000):
            x = q[s:s + 2000, None] - a[None]
            t = np.clip((x * d).sum(2) / dd, 0, 1)
            near = a + t[:, :, None] * d
            k = ((q[s:s + 2000, None] - near) ** 2).sum(2).argmin(1)
            out[s:s + 2000] = near[np.arange(len(k)), k]
        return out

    def _bend(self):
        """How fast the surface turns, in degrees per cm of u and of v."""
        self._edges_all = self.edge_uv
        if self.period[0] and len(self.edge_uv):
            self._edges_all = np.concatenate([self.edge_uv + [j * self.period[0], 0] for j in (-1, 0, 1)])
        self.turn = np.zeros(2)
        if self.flat:
            return
        good = self._ok
        a, b = self.uv[good, 1] - self.uv[good, 0], self.uv[good, 2] - self.uv[good, 0]
        n = self.vnormal[good]
        p, r = n[:, 1] - n[:, 0], n[:, 2] - n[:, 0]
        det = cross2(a, b)[:, None]
        du = np.linalg.norm((p * b[:, 1:] - r * a[:, 1:]) / det, axis=1)
        dv = np.linalg.norm((r * a[:, :1] - p * b[:, :1]) / det, axis=1)
        weight = np.abs(det[:, 0])
        for k, x in enumerate((du, dv)):
            order = np.argsort(x)
            c = np.cumsum(weight[order])
            self.turn[k] = math.degrees(x[order][min(np.searchsorted(c, c[-1] * 0.9), len(x) - 1)])

    def step(self, degrees):
        """Longest piece in u and v that still looks smoothly curved."""
        return np.where(self.turn * np.maximum(self.size, 1e-9) < 1.0, BIG,
                        degrees / np.maximum(self.turn, 1e-12))

    def scale_at(self, u, v):
        """Real cm per unit of u and of v, round one spot."""
        e = np.maximum(self.size, 1e-9) * 0.01
        q = np.array([[u - e[0], v, 0], [u + e[0], v, 0], [u, v - e[1], 0], [u, v + e[1], 0]])
        for k in (0, 1):
            if not self.period[k]:
                q[:, k] = np.clip(q[:, k], self.lo[k], self.hi[k])
        p = self.lift(q)
        return (max(np.linalg.norm(p[1] - p[0]) / max(q[1, 0] - q[0, 0], 1e-9), 1e-3),
                max(np.linalg.norm(p[3] - p[2]) / max(q[3, 1] - q[2, 1], 1e-9), 1e-3))

    def ruler(self, axis, at, n=97):
        """Real distance along the surface in u (axis 0) at v = at, or the other way.
        Returns (positions, distance to each)."""
        x = np.linspace(self.lo[axis], self.hi[axis], 2 if self.flat else n)
        q = np.zeros((len(x), 3))
        q[:, axis], q[:, 1 - axis] = x, at
        p = self.lift(q)
        return x, np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])

    def sunk(self):
        """How far the smoothed surface dips below / rises above the real facets."""
        if self.flat:
            return 0.0, 0.0
        uv = self._uv[:4000].mean(1)
        real = self.pos[self._tri[:4000]].mean(1)
        p, n = self.lift(np.column_stack([uv, np.zeros(len(uv))]), normals=True)
        d = ((p - real) * n).sum(1)
        return max(-d.min(), 0.0), max(d.max(), 0.0)


def rectangle(p00, p10, p11, p01):
    """A flat patch from four corners, going round, u along the first side."""
    v = np.array([p00, p10, p11, p01], float)
    u = unit(v[1] - v[0])
    n = unit(np.cross(u, v[3] - v[0]))
    w = np.cross(n, u)
    uv = np.stack([(v - v[0]) @ u, (v - v[0]) @ w], 1)
    tris = np.array([[0, 1, 2], [0, 2, 3]])
    return Patch(v, tris, np.stack([n, n]), uv[tris])


# ── flattening ───────────────────────────────────────────────────────────────

def _flat_axes(n, verts, tris):
    up = np.array([0.0, 1.0, 0.0])
    if abs(n[1]) < 0.95:
        v = unit(up - n * n[1])
        return np.cross(v, n), v
    # floor or roof: line up with its longest edge
    a, b = tris.reshape(-1), tris[:, [1, 2, 0]].reshape(-1)
    m = int(tris.max()) + 1
    free = ~np.isin(a * m + b, b * m + a)
    d = verts[b[free]] - verts[a[free]]
    if not len(d):
        d = np.array([[1.0, 0, 0]])
    d = d - (d @ n)[:, None] * n
    ang = np.degrees(np.arctan2(d @ np.cross(n, [1.0, 0, 0]), d @ np.array([1.0, 0, 0]))) % 180
    length = np.linalg.norm(d, axis=1)
    key = np.round(ang).astype(int) % 180
    best = np.bincount(key, length, minlength=180).argmax()
    pick = length * (np.abs((ang - best + 90) % 180 - 90) < 1.5)
    u = unit(d[pick.argmax()])
    if u[np.abs(u).argmax()] < 0:
        u = -u
    return u, np.cross(n, u)


def _projected(S, t, n, kind):
    u, v = _flat_axes(n, S.verts, S.tris[t])
    p = S.verts[S.tris[t]]
    uv = np.stack([p @ u, p @ v], -1)
    return Patch(S.verts, S.tris[t], S.normal[t], uv, kind=kind)


def _quad_grid(S, t):
    """Layout for faces that are a regular grid of quads: lofts, pipes, NURBS."""
    faces = np.unique(S.tri_face[t])
    if len(faces) < 2 or not (S.counts[faces] == 4).all():
        return None
    if np.isin(S.tri_face, faces).sum() != len(t):
        return None
    start = (np.cumsum(S.counts) - S.counts)[faces]
    quad = S.conn[start[:, None] + np.arange(4)]
    edges = {}
    for f, q in enumerate(quad.tolist()):
        for k in range(4):
            edges[(q[k], q[(k + 1) % 4])] = (f, k)
    if len(edges) != 4 * len(quad):
        return None
    Q = quad.tolist()
    step = ((1, 0), (0, 1), (-1, 0), (0, -1))     # direction of side 0 in each turn
    place = {0: (0, 0, 0)}                        # face: i, j, turn
    stack, periods = [0], set()
    while stack:
        f = stack.pop()
        i, j, r = place[f]
        for k in range(4):
            other = edges.get((Q[f][(k + 1) % 4], Q[f][k]))
            if not other:
                continue
            g, m = other
            side = (k + r) % 4                    # 0 bottom, 1 right, 2 top, 3 left
            di, dj = ((0, -1), (1, 0), (0, 1), (-1, 0))[side]
            new = (i + di, j + dj, (side + 2 - m) % 4)
            if g not in place:
                place[g] = new
                stack.append(g)
            elif place[g] != new:
                if place[g][2] != new[2]:
                    return None
                periods.add((abs(new[0] - place[g][0]), abs(new[1] - place[g][1])))
    if len(place) != len(Q):
        return None
    per = [0, 0]
    for p in periods:                              # overlaps are checked just below
        per = [math.gcd(per[0], p[0]), math.gcd(per[1], p[1])]
    P = np.array([place[f] for f in range(len(Q))])
    ij = P[:, :2] - P[:, :2].min(0)
    for k in (0, 1):
        if per[k]:
            ij[:, k] %= per[k]
    if len(np.unique(ij[:, 0] * (ij[:, 1].max() + 1) + ij[:, 1])) != len(ij):
        return None
    # corner c of a face turned r times sits at (dx, dy)
    cx, cy = np.array([0, 1, 1, 0]), np.array([0, 0, 1, 1])
    turn = (np.arange(4)[None] + P[:, 2:3]) % 4
    corner = np.stack([ij[:, :1] + cx[turn], ij[:, 1:] + cy[turn]], -1)
    pos = S.verts[quad]
    inverse = np.argsort(turn, axis=1)
    c = np.take_along_axis(pos, inverse[:, :, None], 1)
    du = (np.linalg.norm(c[:, 1] - c[:, 0], axis=1) + np.linalg.norm(c[:, 2] - c[:, 3], axis=1)) / 2
    dv = (np.linalg.norm(c[:, 3] - c[:, 0], axis=1) + np.linalg.norm(c[:, 2] - c[:, 1], axis=1)) / 2
    line = []
    for k, d in enumerate((du, dv)):
        n = ij[:, k].max() + 1
        w = np.bincount(ij[:, k], d, minlength=n) / np.maximum(np.bincount(ij[:, k], minlength=n), 1)
        line.append(np.concatenate([[0], np.cumsum(np.maximum(w, 1e-6))]))
    uvq = np.stack([line[0][corner[..., 0]], line[1][corner[..., 1]]], -1)
    period = [line[k][per[k]] if per[k] else 0.0 for k in (0, 1)]
    # which way is up: v should climb. Rings round a pipe are always u
    rise_u = np.abs((c[:, 1] - c[:, 0])[:, 1].sum()) / max(du.sum(), 1e-9)
    rise_v = np.abs((c[:, 3] - c[:, 0])[:, 1].sum()) / max(dv.sum(), 1e-9)
    swap = (bool(per[1]) and not per[0]) or (bool(per[0]) == bool(per[1]) and rise_u > rise_v + 0.05)
    climb = (c[:, 1] - c[:, 0])[:, 1].sum() if swap else (c[:, 3] - c[:, 0])[:, 1].sum()
    if swap:                                       # (u, v) -> (-v, u)
        uvq = np.stack([line[1][-1] - uvq[..., 1], uvq[..., 0]], -1)
        period = period[::-1]
    if climb < -1e-6:                              # half turn, so it climbs
        top = [line[1][-1], line[0][-1]] if swap else [line[0][-1], line[1][-1]]
        uvq = np.array(top) - uvq
    index = {f: k for k, f in enumerate(faces.tolist())}
    rows = np.array([index[f] for f in S.tri_face[t].tolist()])
    hit = quad[rows][:, None, :] == S.tris[t][:, :, None]
    if not hit.any(2).all():
        return None
    uv = np.take_along_axis(uvq[rows], hit.argmax(2)[:, :, None], 1)
    if cross2(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]).min() <= 0:
        return None
    return Patch(S.verts, S.tris[t], S.normal[t], uv, period, kind='grid')


def _round(S, t):
    """Layout for tanks, domes, cones and hulls: round an axis, and along it."""
    tris, w = S.tris[t], S.area[t]
    n, p = S.normal[t], S.verts[S.tris[t]]
    mid = p.mean(1)
    val, vec = np.linalg.eigh((n * w[:, None]).T @ n / w.sum())
    ids = np.unique(tris)
    pts = S.verts[ids]
    pv, pvec = np.linalg.eigh(np.cov((pts - pts.mean(0)).T))
    axes = [vec[:, 0]] if val[0] < 0.06 else []
    if pv[2] > 2.0 * pv[1]:
        axes.append(pvec[:, 2])
    axes += [np.eye(3)[1], np.eye(3)[0], np.eye(3)[2], vec[:, 0]]
    for a in axes:
        a = unit(a)
        if a[np.abs(a).argmax()] < 0:
            a = -a
        x = unit(np.cross(a, np.eye(3)[np.abs(a).argmin()]))
        y = np.cross(a, x)
        # the axis passes closest to every normal line
        q = np.stack([mid @ x, mid @ y], 1)
        m = np.stack([n @ x, n @ y], 1)
        size = np.linalg.norm(m, axis=1)
        good = size > 0.2
        if good.sum() < 3:
            continue
        m = m / np.maximum(size, 1e-9)[:, None]
        A = np.eye(2)[None] - m[:, :, None] * m[:, None, :]
        ww = (w * good)[:, None, None]
        try:
            c = np.linalg.solve((A * ww).sum(0), ((A @ q[:, :, None]) * ww).sum(0))[:, 0]
        except np.linalg.LinAlgError:
            continue
        r = np.stack([p @ x - c[0], p @ y - c[1]], -1)
        rad = np.linalg.norm(r, axis=2)
        R = float((rad.mean(1) * w).sum() / w.sum())
        if R < 1e-6:
            continue
        th = np.arctan2(r[..., 1], r[..., 0])
        pole = rad < R * 1e-3
        if pole.sum(1).max() > 1:
            continue
        ref = np.where(pole[:, 0], th[:, 1], th[:, 0])[:, None]
        th = ref + (th - ref + math.pi) % (2 * math.pi) - math.pi
        fill = (np.where(pole, 0, th).sum(1) / np.maximum((~pole).sum(1), 1))[:, None]
        th = np.where(pole, fill, th)
        h = p @ a
        flip = (n[:, 0] * 0 + (m * r.mean(1)).sum(1) * size * w).sum() < 0      # seen from inside
        sign = -1.0 if flip else 1.0
        # v follows the side profile, so rows keep their real height
        hv = S.verts[ids] @ a
        rv = np.hypot(S.verts[ids] @ x - c[0], S.verts[ids] @ y - c[1])
        order = np.argsort(hv)
        hs, rs = hv[order], rv[order]
        span = max(hs[-1] - hs[0], 1e-9)
        key = np.round((hs - hs[0]) / span * (400 if len(hs) > 2000 else 4000)).astype(int)
        lev, inv = np.unique(key, return_inverse=True)
        num = np.bincount(inv)
        hl, rl = np.bincount(inv, hs) / num, np.bincount(inv, rs) / num
        if len(hl) > 60 and num.mean() < 4:        # loose points: smooth the profile
            edges = np.linspace(0, len(hl), 41).astype(int)
            hl = np.array([hl[i:j].mean() for i, j in zip(edges[:-1], edges[1:])])
            rl = np.array([rl[i:j].mean() for i, j in zip(edges[:-1], edges[1:])])
        hl = np.concatenate([[hs[0] - 1e-9 * span], hl, [hs[-1] + 1e-9 * span]])
        rl = np.concatenate([[rl[0]], rl, [rl[-1]]])
        s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(hl), np.diff(rl)) + 1e-9 * span)])
        uv = np.stack([sign * th * R, np.interp(h, hl, s)], -1)
        area = cross2(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0])
        if (w * (area <= 1e-9)).sum() > 0.002 * w.sum():
            continue
        # a box with bevels isn't round, even though you can go round it
        out = unit(r.mean(1))
        lean = np.arccos(np.clip(np.abs((out * m).sum(1)), 0, 1))
        if (lean * w * good).sum() > math.radians(14) * (w * good).sum():
            continue
        # does it go all the way round, or is there somewhere to start?
        full = 2 * math.pi * R
        hit = np.zeros(720, bool)
        lo = np.floor(uv[..., 0].min(1) / full * 720).astype(int)
        hi = np.ceil(uv[..., 0].max(1) / full * 720).astype(int)
        for k in range(int((hi - lo).max()) + 1):
            on = lo + k < hi
            hit[(lo[on] + k) % 720] = True
        poles = [False, False]
        if hit.all():
            period = full
            for k, test in enumerate((hs[0], hs[-1])):
                poles[k] = bool((pole & (np.abs(h - test) < 1e-3 * span)).any())
        else:
            period = 0.0
            free = np.flatnonzero(~hit)
            cut = (free[len(free) // 2] + 0.5) / 720 * full
            shift = np.floor((uv[..., 0].mean(1) - cut) / full) * full
            uv[..., 0] -= shift[:, None]
        if period:
            uv[..., 0] -= np.floor(uv[..., 0].mean(1) / full)[:, None] * full
        return Patch(S.verts, tris, n, uv, (period, 0.0), poles, kind='round')
    return None


def _charts(S, t, pairs):
    """Cut a lumpy surface into pieces that each face roughly one way."""
    limit = math.cos(math.radians(48))
    n, w = S.normal[t], S.area[t]
    label = np.full(len(t), -1)
    near = [[] for _ in t]
    for a, b in pairs:
        near[a].append(b)
        near[b].append(a)
    heads = []
    # candidate directions, the square-on ones first
    for _ in range(400):
        free = np.flatnonzero(label < 0)
        if not len(free):
            break
        dirs = np.concatenate([np.eye(3), -np.eye(3)])
        score = ((n[free] @ dirs.T > 0.8) * w[free, None]).sum(0)
        if score.max() > 0.04 * w.sum():
            d = dirs[score.argmax()]
            seeds = free[(n[free] @ d).argsort()[::-1]]
        else:
            d = n[free[w[free].argmax()]]
            seeds = free[[w[free].argmax()]]
        k = len(heads)
        for _turn in range(2):
            got, stack = {int(seeds[0])}, [int(seeds[0])]
            while stack:
                for b in near[stack.pop()]:
                    if label[b] < 0 and b not in got and n[b] @ d > limit:
                        got.add(b)
                        stack.append(b)
            got = np.fromiter(got, int)
            d = unit((n[got] * w[got, None]).sum(0))
            seeds = got[[(n[got] @ d).argmax()]]
        label[got] = k
        heads.append(d)
    label[label < 0] = 0
    # crumbs join the neighbour that faces most nearly the same way
    for _ in range(6):
        size = np.bincount(label, w, minlength=len(heads))
        small = np.flatnonzero((size > 0) & (size < 0.02 * w.sum()))
        if not len(small) or (size > 0).sum() < 2:
            break
        for k in small:
            links = {int(label[b]) for a in np.flatnonzero(label == k) for b in near[a]} - {int(k)}
            links = [j for j in links if (n[label == k] @ heads[j]).min() > 0.25]
            if links:
                label[label == k] = max(links, key=lambda j: heads[j] @ heads[k])
    # straighten the joins: a face mostly surrounded by another piece goes over to it
    for _ in range(6):
        was = label.copy()
        for k in range(len(t)):
            around = [was[j] for j in near[k]]
            for other in set(around) - {was[k]}:
                if around.count(other) * 2 > len(around) and n[k] @ heads[other] > 0.5:
                    label[k] = other
        if (label == was).all():
            break
    out = []
    for k in np.unique(label):
        mine = np.flatnonzero(label == k)
        d = unit((n[mine] * w[mine, None]).sum(0))
        mine = mine[n[mine] @ d > 0.05]
        if len(mine):
            out.append(_projected(S, t[mine], d, 'chart'))
    return out


def split(S, corner=40.0):
    """Cut the surface at its corners and flatten every piece."""
    if not len(S.tris):
        raise PanelGenError('There is no surface there to panel.')
    t = S.tris
    a, b = t.reshape(-1), t[:, [1, 2, 0]].reshape(-1)
    key = np.minimum(a, b).astype(np.int64) * (len(S.verts) + 1) + np.maximum(a, b)
    owner = np.repeat(np.arange(len(t)), 3)
    order = np.argsort(key, kind='stable')
    k = key[order]
    first = np.flatnonzero(np.concatenate([[True], k[1:] != k[:-1]]))
    num = np.diff(np.concatenate([first, [len(k)]]))
    two = first[num == 2]
    e1, e2 = order[two], order[two + 1]
    x, y = owner[e1], owner[e2]
    smooth = (S.normal[x] * S.normal[y]).sum(1) > math.cos(math.radians(corner))
    smooth &= a[e1] != a[e2]                       # neighbours wound the same way
    smooth |= S.tri_face[x] == S.tri_face[y]
    x, y = x[smooth], y[smooth]
    label = components(len(t), x, y)
    count = label.max() + 1
    if count > 600:
        raise PanelGenError('That surface breaks into %d separate pieces. Select fewer faces, '
                            'or raise Corner angle.' % count)
    out = []
    which = label[x]
    for c in range(count):
        mine = np.flatnonzero(label == c)
        w, n = S.area[mine], S.normal[mine]
        mean = unit((n * w[:, None]).sum(0))
        bent = n @ mean < math.cos(math.radians(2.5))
        if (w * bent).sum() < 0.002 * w.sum():
            out.append(_projected(S, mine, mean, 'flat'))
            continue
        patch = _quad_grid(S, mine) or _round(S, mine)
        if patch:
            out.append(patch)
            continue
        back = np.full(len(t), -1)
        back[mine] = np.arange(len(mine))
        on = which == c
        out += _charts(S, mine, np.stack([back[x[on]], back[y[on]]], 1).tolist())
    return out


def turned(patch):
    """The same patch with its rows running the other way."""
    out = object.__new__(Patch)
    out.__dict__.update(patch.__dict__)
    turn = lambda uv: np.stack([uv[..., 1], -uv[..., 0] + patch.lo[0] + patch.hi[0]], -1)
    out.uv = turn(patch.uv)
    out.period = patch.period[::-1].copy()
    out.poles = [False, False]
    out.lo = np.array([patch.lo[1], patch.lo[0]])
    out.hi = np.array([patch.hi[1], patch.hi[0]])
    out.size = out.hi - out.lo
    out.edge_uv = turn(patch.edge_uv)
    out._bins()
    out._bend()
    out.side_poles = patch.poles
    return out
