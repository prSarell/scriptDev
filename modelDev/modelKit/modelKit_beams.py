"""modelKit_beams -- beams, plates, lattices and bolts for the procedural tools.

Used by frameGen (and the ladder and scaffolding tools to come). No Maya in
here: a Kit collects pieces and hands back {part: Mesh}. Y is up, sizes in
scene units, and UVs come out at real size (1 UV = 1 metre).
"""
import math
import types

import numpy as np

import panelGen_core as panels
from panelGen_core import Mesh, join, pack_uvs
from panelGen_surface import cross2, unit

UP = np.array([0.0, 1.0, 0.0])


# ── sections: closed outlines, anticlockwise, y along the depth ──────────────

def i_section(depth, width, web, flange):
    w, d, t, f = width / 2, depth / 2, web / 2, depth / 2 - flange
    return np.array([(-w, -d), (w, -d), (w, -f), (t, -f), (t, f), (w, f), (w, d), (-w, d), (-w, f), (-t, f), (-t, -f), (-w, -f)])


def c_section(depth, width, thick):
    w, d, t = width / 2, depth / 2, thick
    return np.array([(-w, -d), (w, -d), (w, -d + t), (-w + t, -d + t), (-w + t, d - t), (w, d - t), (w, d), (-w, d)])


def l_section(depth, width, thick):
    """An angle, its corner at the origin, legs along +x and +y."""
    return np.array([(0, 0), (width, 0), (width, thick), (thick, thick), (thick, depth), (0, depth)], float)


def rect_section(depth, width, chamfer=0.0):
    w, d, c = width / 2, depth / 2, min(chamfer, 0.3 * min(depth, width))
    if c <= 0:
        return np.array([(-w, -d), (w, -d), (w, d), (-w, d)])
    return np.array([(-w + c, -d), (w - c, -d), (w, -d + c), (w, d - c), (w - c, d), (-w + c, d), (-w, d - c), (-w, -d + c)])


def round_section(radius, sides):
    a = (np.arange(sides) + 0.5) * 2 * math.pi / sides
    return np.column_stack([np.cos(a), np.sin(a)]) * radius


# ── the kit ──────────────────────────────────────────────────────────────────

class Kit(object):

    def __init__(self, scale=1.0, detail=1, seed=1):
        self.k, self.detail, self.seed = scale, detail, seed
        self.parts, self.spots = {}, {}
        self.beams = self.bolts = 0

    def dice(self, *key):
        """Dice of their own for one job, so using them never changes anything else."""
        return np.random.default_rng((self.seed,) + key)

    def beam(self, part, section, a, b, up=UP, cut_a=None, cut_b=None, bow=None):
        """A straight length of any section from a to b. up is which way its depth goes.

        cut_a and cut_b are the planes its ends are cut to, as a normal through that
        end: square if not given. bow bends it, by this much at the middle.
        """
        a, b, up = (np.asarray(x, float) for x in (a, b, up))
        length = float(np.linalg.norm(b - a))
        if length < 1e-6 * max(1.0, self.k):
            return False
        d = (b - a) / length
        y = up - (up @ d) * d
        if np.linalg.norm(y) < 1e-6:
            y = np.array([1.0, 0, 0]) - d[0] * d
            if np.linalg.norm(y) < 1e-3:
                y = np.array([0, 0, 1.0]) - d[2] * d
        y = unit(y)
        x = np.cross(y, d)
        m = len(section)
        flat = section[:, :1] * x + section[:, 1:] * y
        ends = []
        for at, cut in ((0.0, cut_a), (length, cut_b)):
            go = np.full(m, at)
            if cut is not None:
                n = np.asarray(cut, float)
                lean = d @ n
                if abs(lean) > 0.15:
                    go = at - (flat @ n) / lean
            ends.append(go)
        if (ends[1] - ends[0]).min() < 1e-3 * self.k:      # cuts cross: too short to be worth having
            return False
        n = 1 if bow is None else (4, 6, 10)[self.detail]
        f = np.linspace(0, 1, n + 1)
        along = ends[0][None] * (1 - f[:, None]) + ends[1][None] * f[:, None]
        v = a + flat[None] + along[..., None] * d
        if bow is not None:
            v = v + np.sin(f * math.pi)[:, None, None] * np.asarray(bow, float)
        side = np.linalg.norm(np.roll(section, -1, 0) - section, axis=1)
        round_ = np.concatenate([[0], np.cumsum(side)])
        tex = np.stack([np.broadcast_to(round_, (n + 1, m + 1)), np.concatenate([along, along[:, :1]], 1)], -1).reshape(-1, 2)
        i, j = np.arange(n)[:, None], np.arange(m)[None]
        q = lambda r, c: r * m + c % m
        g = lambda r, c: r * (m + 1) + c
        conn = np.stack(np.broadcast_arrays(q(i, j), q(i, j + 1), q(i + 1, j + 1), q(i + 1, j)), -1).reshape(-1)
        tc = np.stack(np.broadcast_arrays(g(i, j), g(i, j + 1), g(i + 1, j + 1), g(i + 1, j)), -1).reshape(-1)
        e = len(tex)
        wide = np.ptp(section, axis=0)
        mid = (section.max(0) + section.min(0)) / 2
        beside = round_[-1] + wide[0]
        foot = along[0].min() + wide[1]
        tex = np.concatenate([tex, (section - mid) * [-1, 1] + [beside, foot], (section - mid) + [beside, foot + 1.3 * wide[1]]])
        conn = np.concatenate([conn, np.arange(m)[::-1], n * m + np.arange(m)])
        tc = np.concatenate([tc, e + np.arange(m)[::-1], e + m + np.arange(m)])
        counts = np.concatenate([np.full(n * m, 4), [m, m]])
        self.parts.setdefault(part, panels._Bucket()).add(v.reshape(-1, 3), tex / (100.0 * self.k), counts, conn, tc)
        self.beams += 1
        return True

    def plate(self, part, at, x, y, outline, thick):
        """A flat plate of any outline (anticlockwise, in x and y) centred on at."""
        x, y = unit(np.asarray(x, float)), unit(np.asarray(y, float))
        n = np.cross(x, y)
        outline = np.asarray(outline, float)
        if cross2(outline, np.roll(outline, -1, 0)).sum() < 0:
            outline = outline[::-1]
        done = self.beam(part, outline, at - n * thick / 2, at + n * thick / 2, up=y)
        self.beams -= bool(done)
        return done

    def bolt(self, kind, at, normal, along, size):
        """Bolts or rivets at these points, standing along normal."""
        at = np.asarray(at, float).reshape(-1, 3)
        if not len(at) or kind == 'none':
            return
        shape = at.shape
        self.spots.setdefault(kind, []).append((
            at, np.broadcast_to(unit(np.asarray(normal, float)), shape), np.broadcast_to(np.asarray(along, float) + 1e-9, shape),
            np.full(len(at), size / 2)))
        self.bolts += len(at)

    def lattice(self, part, a, b, depth, width, up, angle, lace, cut_a=None, cut_b=None, bolt='rivet'):
        """A built-up iron beam: four angles laced together with flat bars."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        length = np.linalg.norm(b - a)
        d = (b - a) / max(length, 1e-9)
        y = unit(np.asarray(up, float) - (np.asarray(up, float) @ d) * d)
        x = np.cross(y, d)
        sec = l_section(angle, angle, angle * 0.14)
        ok = False
        for sx in (-1, 1):
            for sy in (-1, 1):
                # each angle's corner sits on an outside corner, its legs pointing in
                s = sec * [-sx, -sy] + [sx * width / 2, sy * depth / 2]
                s = s if sx * sy > 0 else s[::-1]
                ok |= self.beam(part, s, a, b, up, cut_a, cut_b)
        # zigzag bars on both faces
        clear = max(depth, width) * 0.6
        run = length - 2 * clear
        rise = depth - angle
        n = max(int(round(run / max(rise, 1e-6))), 1)
        if run > rise * 0.5 and self.detail:
            f = clear + np.arange(n + 1) * run / n
            thick = angle * 0.12
            flat = rect_section(thick, lace)
            for sx in (-1, 1):
                off = x * sx * (width / 2 + thick / 2)
                rows = [0] if self.detail < 2 else [0, 1]
                for r in rows:
                    sy = np.where((np.arange(n + 1) + r) % 2, 1, -1)
                    p = a + d * f[:, None] + y * (sy * rise / 2)[:, None] + off * (1 + 0.0 * r) + x * sx * thick * r
                    for q0, q1 in zip(p[:-1], p[1:]):
                        e = unit(q1 - q0) * lace * 0.4
                        self.beam(part, flat, q0 - e, q1 + e, up=x * sx)
                        self.beams -= 1
                    self.bolt(bolt, p + x * sx * thick / 2, x * sx, d, lace * 0.45)
        self.beams -= 3 if ok else 0
        return ok

    def finish(self, uv='spread', bolt_part='fixings'):
        """{part: Mesh} of everything so far."""
        out = {k: b.mesh() for k, b in self.parts.items() if b.p}
        job = types.SimpleNamespace(p=dict(detail=self.detail, scale=self.k))
        got = [panels._loose_fixings(kind, spots, job) for kind, spots in self.spots.items()]
        if got:
            out[bolt_part] = join(got)
        if uv == 'unique':
            out = {k: pack_uvs(m) for k, m in out.items()}
        elif uv == 'spread' and out:
            tex, at = pack_uvs(join(list(out.values())), fill=False).uvs, 0
            for m in out.values():
                m.uvs, at = tex[at:at + len(m.uvs)], at + len(m.uvs)
        return out


# ── small geometry helpers ───────────────────────────────────────────────────

def spread(a, b, gap, least=2):
    """Evenly spaced from a to b inclusive, no further apart than about gap."""
    n = max(int(math.ceil((b - a) / max(gap, 1e-6) - 0.2)), least - 1)
    return np.linspace(a, b, n + 1)


def subtract(spans, holes):
    """Cut holes out of some lengths along a line."""
    for h0, h1 in holes:
        out = []
        for a, b in spans:
            if h1 <= a or h0 >= b:
                out.append((a, b))
                continue
            if h0 > a:
                out.append((a, h0))
            if h1 < b:
                out.append((h1, b))
        spans = out
    return spans


def merge(spans, gap):
    """Join lengths that touch, or nearly."""
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def slice_tris(tri, normal, at):
    """Where a plane cuts some triangles. Returns (which triangle, (n, 2, 3) segments)."""
    h = tri @ normal - at
    h = np.where(np.abs(h) < 1e-9, 1e-9, h)
    hit = np.flatnonzero((h.max(1) > 0) & (h.min(1) < 0))
    out = np.empty((len(hit), 2, 3))
    for n, t in enumerate(hit):
        got = 0
        for i in range(3):
            j = (i + 1) % 3
            if h[t, i] * h[t, j] < 0 and got < 2:
                out[n, got] = tri[t, i] + (tri[t, j] - tri[t, i]) * h[t, i] / (h[t, i] - h[t, j])
                got += 1
    return hit, out


def ray(origin, direction, tri):
    """Distances along a ray to every triangle it hits, and which ones."""
    e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    p = np.cross(direction, e2)
    det = (e1 * p).sum(1)
    with np.errstate(divide='ignore', invalid='ignore'):
        s = origin - tri[:, 0]
        u = (s * p).sum(1) / det
        q = np.cross(s, e1)
        v = (q @ direction) / det
        t = (e2 * q).sum(1) / det
    ok = (np.abs(det) > 1e-12) & (u > -1e-6) & (v > -1e-6) & (u + v < 1 + 1e-6) & (t > 1e-6)
    k = np.flatnonzero(ok)
    k = k[np.argsort(t[k])]
    return t[k], k
