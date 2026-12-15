"""panelGen_core -- lays panels, trims, fixings and windows on surface patches.

No Maya in here, only numpy. build(params, surface) gives {part: Mesh}.
Everything is drawn flat on a patch, in real cm round each panel's middle,
then panelGen_surface lifts it all on to the surface in one go.
"""
import functools
import math

import numpy as np

from panelGen_surface import BIG, PanelGenError, Surface, cross2, rectangle, split, turned, unit

MAX_PANELS = 12000
MAX_FIXINGS = 80000

STYLES = {
    'scifi':  dict(label='Sci-fi plating', width=140, height=90, thickness=4, gap=1.5, bevel=0.6, stagger=0.0,
                   vary=0.6, extras=0.5, overlap=0.0, endLap=0.0, fixing='hex', fixSize=2.0, fixSpacing=40,
                   trim=True, trimWidth=10, waveWidth=20, waveDepth=3, material='paint'),
    'plates': dict(label='Riveted steel plates', width=180, height=90, thickness=1.5, gap=0.3, bevel=0.25, stagger=0.5,
                   vary=0.0, extras=0.0, overlap=8.0, endLap=0.0, fixing='rivet', fixSize=2.6, fixSpacing=12,
                   trim=True, trimWidth=12, waveWidth=20, waveDepth=3, material='steel'),
    'container': dict(label='Shipping container', width=300, height=600, thickness=0.4, gap=0.0, bevel=0.0, stagger=0.0,
                      vary=0.0, extras=0.0, overlap=0.0, endLap=0.0, fixing='none', fixSize=2.0, fixSpacing=30,
                      trim=True, trimWidth=14, waveWidth=28, waveDepth=3.6, material='container'),
    'iron':   dict(label='Corrugated iron', width=76, height=240, thickness=0.15, gap=0.0, bevel=0.0, stagger=0.0,
                   vary=0.0, extras=0.0, overlap=11.0, endLap=15.0, fixing='screw', fixSize=2.2, fixSpacing=90,
                   trim=True, trimWidth=14, waveWidth=7.6, waveDepth=1.7, material='iron'),
    'flat':   dict(label='Flat panels', width=120, height=240, thickness=3, gap=1.0, bevel=0.3, stagger=0.0,
                   vary=0.0, extras=0.0, overlap=0.0, endLap=0.0, fixing='none', fixSize=2.5, fixSpacing=50,
                   trim=False, trimWidth=8, waveWidth=20, waveDepth=3, material='paint'),
    'none':   dict(label='No panels (windows only)', width=120, height=120, thickness=1, gap=0.0, bevel=0.0, stagger=0.0,
                   vary=0.0, extras=0.0, overlap=0.0, endLap=0.0, fixing='none', fixSize=2.5, fixSpacing=50,
                   trim=False, trimWidth=8, waveWidth=20, waveDepth=3, material='paint'),
}
STYLE_ORDER = ['scifi', 'plates', 'container', 'iron', 'flat', 'none']
FIXINGS = {'none': 'None', 'rivet': 'Rivets', 'hex': 'Hex bolts', 'screw': 'Roofing screws'}
WINDOWS = {
    'none': dict(label='None'),
    'factory': dict(label='Factory, steel grid', width=180, height=150, gap=60, panesX=6, panesY=5, frame=5, bar=2.2),
    'arched': dict(label='Factory, arched top', width=160, height=240, gap=80, panesX=5, panesY=7, frame=6, bar=2.2),
    'porthole': dict(label='Portholes', width=50, height=50, gap=110, panesX=1, panesY=1, frame=5, bar=2),
    'viewport': dict(label='Sci-fi viewports', width=200, height=80, gap=60, panesX=3, panesY=1, frame=9, bar=5),
    'sawtooth': dict(label='Sawtooth roof lights', width=350, height=180, gap=0, panesX=6, panesY=3, frame=6, bar=2.2),
}
WINDOW_ORDER = ['none', 'factory', 'arched', 'porthole', 'viewport', 'sawtooth']
UV_MODES = {'spread': 'No overlaps, real size (1 UV = 1 metre)', 'unique': 'No overlaps, each part fills 0-1',
            'tile': 'Tiling, pieces overlap (1 UV = 1 metre)'}

# what a style or window type sets when you pick it
STYLE_KEYS = ('width', 'height', 'thickness', 'gap', 'bevel', 'stagger', 'vary', 'extras', 'overlap', 'endLap',
              'fixing', 'fixSize', 'fixSpacing', 'trim', 'trimWidth', 'waveWidth', 'waveDepth')
WINDOW_KEYS = dict(winWidth='width', winHeight='height', winGap='gap', panesX='panesX', panesY='panesY',
                   winFrame='frame', winBar='bar')

DEFAULTS = dict(
    {k: STYLES['scifi'][k] for k in STYLE_KEYS},
    style='scifi', cornerAngle=40.0, flip=False, turn=False, scale=1.0, seed=1,
    bevelSteps=1, vents=8, messy=0.0, missing=0.0, wear=0.0, dents=0.6, bends=0.5, lifted=0.5,
    ribs=False, ribSpacing=300.0, ribSize=16.0, doors=False,
    window='none', winFill=True, winCount=3, winRows=1, winLevel=50.0, winGlass=True, winOpen=0.0,
    winBroken=0.0,
    detail=1, uvMode='spread', separate=False, original='auto',
    **{k: WINDOWS['factory'][v] for k, v in WINDOW_KEYS.items()})


def style_settings(style):
    return {k: STYLES[style][k] for k in STYLE_KEYS}


def window_settings(window):
    return {k: WINDOWS[window][v] for k, v in WINDOW_KEYS.items()} if window != 'none' else {}


# ── meshes ───────────────────────────────────────────────────────────────────

class Mesh(object):
    """Points, faces and UVs in flat arrays. piece says which panel a face is in."""

    def __init__(self, verts, counts, conn, uvs, uv_conn, piece):
        self.verts, self.counts, self.conn = verts, counts, conn
        self.uvs, self.uv_conn, self.piece = uvs, uv_conn, piece

    @property
    def faces(self):
        return len(self.counts)


class _Bucket(object):
    """Collects pieces, all drawn flat, until they're lifted together."""

    def __init__(self):
        self.p, self.t, self.counts, self.conn, self.tconn, self.piece = [], [], [], [], [], []
        self.nv = self.nt = self.np = 0

    def add(self, pts, tex, counts, conn, tconn=None):
        self.p.append(pts)
        self.t.append(tex)
        self.counts.append(counts)
        self.conn.append(conn + self.nv)
        self.tconn.append((conn if tconn is None else tconn) + self.nt)
        self.piece.append(np.full(len(counts), self.np))
        self.nv += len(pts)
        self.nt += len(tex)
        self.np += 1

    def mesh(self, lift=None):
        p = np.concatenate(self.p)
        return Mesh(lift(p) if lift else p, np.concatenate(self.counts), np.concatenate(self.conn),
                    np.concatenate(self.t), np.concatenate(self.tconn), np.concatenate(self.piece))


def join(meshes):
    vo = np.cumsum([0] + [len(m.verts) for m in meshes])
    uo = np.cumsum([0] + [len(m.uvs) for m in meshes])
    po = np.cumsum([0] + [m.piece.max() + 1 for m in meshes])
    return Mesh(np.concatenate([m.verts for m in meshes]), np.concatenate([m.counts for m in meshes]),
                np.concatenate([m.conn + o for m, o in zip(meshes, vo)]),
                np.concatenate([m.uvs for m in meshes]),
                np.concatenate([m.uv_conn + o for m, o in zip(meshes, uo)]),
                np.concatenate([m.piece + o for m, o in zip(meshes, po)]))


def pack_uvs(mesh, fill=True):
    """Every UV shell in its own space, all at one scale. fill squeezes the lot into 0-1;
    without it they keep their size and which way up they are."""
    owner = np.repeat(np.arange(mesh.faces), mesh.counts)
    start = np.cumsum(mesh.counts) - mesh.counts
    first = mesh.uv_conn[start][owner]
    from panelGen_surface import components
    shell = components(len(mesh.uvs), mesh.uv_conn, first)
    n = shell.max() + 1
    lo, hi = np.full((n, 2), np.inf), np.full((n, 2), -np.inf)
    np.minimum.at(lo, shell, mesh.uvs)
    np.maximum.at(hi, shell, mesh.uvs)
    size = hi - lo
    tall = (size[:, 1] > size[:, 0]) & fill             # lay them all on their side
    uv = mesh.uvs - lo[shell]
    spin = tall[shell]
    uv[spin] = np.stack([size[shell[spin], 1] - uv[spin, 1], uv[spin, 0]], 1)
    size[tall] = size[tall][:, ::-1]
    gap = 0.004 * math.sqrt(size.prod(1).sum()) + 1e-9
    gap = min(gap, 0.25 * float(np.median(size[:, 1])) + 1e-9) if n > 400 else gap
    order = np.argsort(-size[:, 1], kind='stable')
    w, h = size[order, 0] + gap, size[order, 1] + gap
    run = np.concatenate([[0], np.cumsum(w)])

    def rows(side):
        out, k, y = [], 0, gap
        while k < n:
            end = max(int(np.searchsorted(run, run[k] + side - gap + 1e-9, side='right')) - 1, k + 1)
            out.append((k, end, y))
            y += h[k]
            k = end
        return out, y

    a = max(size[:, 0].max() + 2 * gap, math.sqrt((w * h).sum()))
    b = a * 4 + gap
    for _ in range(40):
        mid = (a + b) / 2
        if rows(mid)[1] <= mid:
            b = mid
        else:
            a = mid
    at = np.empty((n, 2))
    for k, end, y in rows(b)[0]:
        at[order[k:end], 0] = gap + run[k:end] - run[k]
        at[order[k:end], 1] = y
    out = Mesh(mesh.verts, mesh.counts, mesh.conn, (uv + at[shell]) / (b if fill else 1.0), mesh.uv_conn, mesh.piece)
    return out


# ── cutting flat shapes ──────────────────────────────────────────────────────

def region(rect, edges, holes, xs=(), ys=()):
    """The part of a rectangle inside an outline and outside some holes.

    edges and holes are loose line pieces, in any order. Cut into upright
    slices at every corner, so any outline works. Returns (points, faces).
    """
    x0, x1, y0, y1 = rect
    eps = 1e-7 * max(x1 - x0, y1 - y0)
    cuts = [np.array([x0, x1]), np.asarray(xs, float)]
    soups = []
    for soup in (edges, holes):
        if soup is None or not len(soup):
            soups.append(None)
            continue
        s = soup[(soup[:, :, 0].min(1) < x1) & (soup[:, :, 0].max(1) > x0)]
        s = np.where((s[:, :1, :1] > s[:, 1:, :1]), s[:, ::-1], s)      # left to right
        soups.append(s)
        inside = (s[:, :, 1] > y0 - eps) & (s[:, :, 1] < y1 + eps)
        cuts.append(s[:, :, 0][inside])
        for y in (y0, y1):                                              # where it crosses top or bottom
            d = s[:, :, 1] - y
            c = d[:, 0] * d[:, 1] < 0
            cuts.append(s[c, 0, 0] + (s[c, 1, 0] - s[c, 0, 0]) * d[c, 0] / (d[c, 0] - d[c, 1]))
    c = np.unique(np.concatenate(cuts))
    c = c[(c >= x0) & (c <= x1)]
    keep = [x0]
    for x in c:
        if x - keep[-1] > 20 * eps:
            keep.append(x)
    if len(keep) > 1:
        keep[-1] = x1
    slabs = []

    def spans(s, a, b):
        m = (a + b) / 2
        s = s[(s[:, 0, 0] < m) & (s[:, 1, 0] > m)]
        g = (s[:, 1, 1] - s[:, 0, 1]) / (s[:, 1, 0] - s[:, 0, 0])
        # never past the piece's own ends: a steep one would shoot off
        ya, yb = (s[:, 0, 1] + (np.clip(x, s[:, 0, 0], s[:, 1, 0]) - s[:, 0, 0]) * g for x in (a, b))
        o = np.argsort(ya + yb)
        ya, yb = ya[o], yb[o]
        return [(ya[k], yb[k], ya[k + 1], yb[k + 1]) for k in range(0, len(ya) - 1, 2)]

    for a, b in zip(keep[:-1], keep[1:]):
        whole = [(y0, y0, y1, y1)]
        if soups[0] is not None:
            whole = [(max(p, y0), max(q, y0), min(r, y1), min(t, y1)) for p, q, r, t in spans(soups[0], a, b)]
        if soups[1] is not None:
            for p, q, r, t in spans(soups[1], a, b):
                cut = []
                for s in whole:
                    cut += [(s[0], s[1], min(s[2], p), min(s[3], q)), (max(s[0], r), max(s[1], t), s[2], s[3])]
                whole = cut
        for p, q, r, t in whole:
            r, t = max(r, p), max(t, q)
            if r - p + t - q > 8 * eps:
                slabs.append((a, b, p, q, r, t))
    if not slabs:
        return None
    # every corner on a shared upright line has to be in both neighbours
    line = {}
    key = lambda x: round(x / (10 * eps))
    for a, b, p, q, r, t in slabs:
        line.setdefault(key(a), set()).update((p, r))
        line.setdefault(key(b), set()).update((q, t))
    ys = np.asarray(ys, float)
    for k in line:
        line[k] = sorted(line[k] | set(ys.tolist()))
    points, index, faces = [], {}, []

    def vert(x, y):
        k = (key(x), round(y / (10 * eps)))
        if k not in index:
            index[k] = len(points)
            points.append((x, y))
        return index[k]

    for a, b, p, q, r, t in slabs:
        left = [p] + [y for y in line[key(a)] if p + 10 * eps < y < r - 10 * eps] + [r]
        right = [q] + [y for y in line[key(b)] if q + 10 * eps < y < t - 10 * eps] + [t]
        poly = [(a, left[0]), (b, right[0])] + [(b, y) for y in right[1:]] + [(a, y) for y in left[::-1][:-1]]
        low_y, high_y = min(p, q), max(r, t)
        i, j = np.searchsorted(ys, low_y, side='right'), np.searchsorted(ys, high_y, side='left')
        bands = [-BIG] + ys[i:j].tolist() + [BIG]
        for low, high in zip(bands[:-1], bands[1:]):
            part = poly
            for lim, sign in ((low, 1), (high, -1)):
                if abs(lim) >= BIG:
                    continue
                new = []
                for (xa, ya), (xb, yb) in zip(part, part[1:] + part[:1]):
                    da, db = sign * (ya - lim), sign * (yb - lim)
                    if da >= -10 * eps:
                        new.append((xa, ya))
                    if da * db < 0 and min(abs(da), abs(db)) > 10 * eps:
                        new.append((xa + (xb - xa) * da / (da - db), lim))
                part = new
            ids = []
            for x, y in part:
                v = vert(x, y)
                if v not in ids:
                    ids.append(v)
            if len(ids) > 2:
                xy = [points[v] for v in ids]
                if sum(m[0] * n[1] - m[1] * n[0] for m, n in zip(xy, xy[1:] + xy[:1])) > 1e-12:
                    faces.append(ids)
    return (np.array(points), faces) if faces else None


def rims(faces):
    """Closed loops round the outside (and any holes) of some faces."""
    edges = set()
    for f in faces:
        edges.update(zip(f, f[1:] + f[:1]))
    after = {}
    for a, b in edges:
        if (b, a) not in edges:
            after.setdefault(a, []).append(b)
    loops = []
    while after:
        a = next(iter(after))
        loop = [a]
        while True:
            b = after[loop[-1]].pop()
            if not after[loop[-1]]:
                del after[loop[-1]]
            if b == a or b not in after:
                break
            loop.append(b)
        loops.append(loop)
    return loops


def simplify(xy, tol=1e-6):
    """Drop points that sit on a straight line between their neighbours."""
    while len(xy) > 3:
        a, b = xy - np.roll(xy, 1, 0), np.roll(xy, -1, 0) - xy
        keep = np.abs(cross2(a, b)) > tol * (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-12)
        if keep.all():
            break
        xy = xy[keep]
    return xy


def outward(xy):
    """For each point of a closed loop, the way out: 1 cm from both its sides."""
    d = unit(np.roll(xy, -1, 0) - xy)
    n = np.stack([d[:, 1], -d[:, 0]], 1)
    m = np.roll(n, 1, 0)
    return (n + m) / np.maximum(1 + (n * m).sum(1), 0.35)[:, None]


def inset(xy, by):
    """Get a closed loop ready to be moved in by this much. Sides too short to survive
    are merged. Returns the loop, and how far it can really go."""
    while by > 0 and len(xy) > 3:
        d = np.roll(xy, -1, 0) - xy
        size = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
        u = d / size[:, None]
        before = np.roll(u, 1, 0)
        # how much each corner eats into the sides next to it
        eats = cross2(before, u) / np.maximum(1 + (before * u).sum(1), 0.05)
        loses = (eats + np.roll(eats, -1)) * by
        over = loses / size
        k = int(np.argmax(over))
        if over[k] <= 0.9:
            return xy, by
        if size[k] > 1.5 * by:
            return xy, by * 0.9 / over[k]
        j = (k + 1) % len(xy)
        xy = xy.copy()
        xy[k] = (xy[k] + xy[j]) / 2
        xy = np.delete(xy, j, 0)
    return xy, by


def loop_edges(xy):
    return np.stack([xy, np.roll(xy, -1, 0)], 1)


def inside_loop(xy, pts):
    a, b = xy, np.roll(xy, -1, 0)
    up = (a[None, :, 1] > pts[:, None, 1]) != (b[None, :, 1] > pts[:, None, 1])
    with np.errstate(divide='ignore', invalid='ignore'):
        x = a[:, 0] + (pts[:, None, 1] - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return (up & (pts[:, None, 0] < x)).sum(1) % 2 == 1


_GRIDS = {}


def _grid(nx, ny):
    """Faces and rim of a grid of nx by ny quads."""
    if (nx, ny) not in _GRIDS:
        r, c = np.arange(ny)[:, None], np.arange(nx)[None]
        v = r * (nx + 1) + c
        conn = np.stack([v, v + 1, v + nx + 2, v + nx + 1], -1).reshape(-1)
        row = lambda y: y * (nx + 1)
        rim = ([x for x in range(nx)] + [row(y) + nx for y in range(ny)] +
               [row(ny) + x for x in range(nx, 0, -1)] + [row(y) for y in range(ny, 0, -1)])
        _GRIDS[(nx, ny)] = conn, np.array(rim)
    return _GRIDS[(nx, ny)]


# ── drawing on a patch ───────────────────────────────────────────────────────

class _Wear(object):
    """Where a panel really ended up: slid, twisted, lifted, dented or bent."""

    def __init__(self, shift=(0, 0), spin=0.0, tilt=(0, 0), bumps=(), corner=None, size=(1, 1), at=(0, 0), room=1.0):
        self.room = room
        self.shift, self.spin, self.tilt, self.bumps, self.corner = shift, spin, tilt, bumps, corner
        self.half = size[0] / 2, size[1] / 2
        self.at = at

    def __call__(self, p, dent=True):
        x, y, h = p[:, 0] - self.at[0], p[:, 1] - self.at[1], p[:, 2].copy()
        h += self.tilt[0] * x + self.tilt[1] * y
        if dent and self.bumps:
            sunk = np.zeros(len(x))
            for cx, cy, rx, ry, a, deep in self.bumps:
                c, s = math.cos(a), math.sin(a)
                u, v = (x - cx) * c + (y - cy) * s, -(x - cx) * s + (y - cy) * c
                sunk += deep * np.exp(-(u / rx) ** 2 - (v / ry) ** 2)
            h -= self.room * np.tanh(sunk / self.room)     # never right through what's behind
        if self.corner:
            sx, sy, reach, up = self.corner
            near = (sx * x / self.half[0] + sy * y / self.half[1]) / 2
            h += up * np.clip((near - 1 + reach) / reach, 0, None) ** 2
        c, s = math.cos(self.spin), math.sin(self.spin)
        return np.stack([x * c - y * s + self.shift[0] + self.at[0],
                         x * s + y * c + self.shift[1] + self.at[1], h], 1)


class _Frame(object):
    """Real cm round one spot on a patch."""

    def __init__(self, patch, u, v):
        self.u, self.v = u, v
        self.su, self.sv = (1.0, 1.0) if patch.flat else patch.scale_at(u, v)

    def out(self, p):
        q = np.array(p, float)
        q[:, 0] = self.u + q[:, 0] / self.su
        q[:, 1] = self.v + q[:, 1] / self.sv
        return q

    def local(self, soup):
        if soup is None or not len(soup):
            return None
        return (soup - [self.u, self.v]) * [self.su, self.sv]


class _Sheet(object):
    """Everything being built on one patch."""

    def __init__(self, job, patch, shrink=None, low=0.0):
        self.job, self.patch = job, patch
        self.parts = {}
        self.fix = []
        self.holes = np.zeros((0, 2, 2))
        self.keepouts = []
        self.step = patch.step((15.0, 10.0, 6.0)[job.p['detail']])
        self.edges = patch.outline_pieces(shrink if shrink is not None else np.zeros(len(patch.edge_uv)))
        if job.keep:                                      # the panels sit on top of the surface
            self.raise_by, rise = patch.sunk()
            self.raise_by += job.room
            self.low = low - rise - self.raise_by         # where the sides of panels stop
        else:                                             # they take its place: thickness goes inwards
            self.raise_by = -_face(job.p)
            self.low = low - job.room
        self.eps = 1e-4 * float(patch.size.max())

    def bucket(self, part):
        return self.parts.setdefault(part, _Bucket())

    # what's under a rectangle of the layout

    def _crossed(self, rect, soup):
        if not len(soup):
            return False
        x0, x1, y0, y1 = rect[0] + self.eps, rect[1] - self.eps, rect[2] + self.eps, rect[3] - self.eps
        a, b = soup[:, 0], soup[:, 1]
        near = ((np.minimum(a[:, 0], b[:, 0]) < x1) & (np.maximum(a[:, 0], b[:, 0]) > x0) &
                (np.minimum(a[:, 1], b[:, 1]) < y1) & (np.maximum(a[:, 1], b[:, 1]) > y0))
        if not near.any():
            return False
        a, d = a[near], b[near] - a[near]
        t0, t1 = np.zeros(len(a)), np.ones(len(a))
        for k, (lo, hi) in enumerate(((x0, x1), (y0, y1))):
            with np.errstate(divide='ignore', invalid='ignore'):
                p, q = (lo - a[:, k]) / d[:, k], (hi - a[:, k]) / d[:, k]
            still = np.abs(d[:, k]) < 1e-12
            p, q = np.where(still, 0, p), np.where(still, 1, q)
            t0, t1 = np.maximum(t0, np.minimum(p, q)), np.minimum(t1, np.maximum(p, q))
        return bool((t1 - t0 > 1e-9).any())

    @staticmethod
    def _under(soup, u, v):
        a, b = soup[:, 0], soup[:, 1]
        c = (a[:, 0] > u) != (b[:, 0] > u)
        a, b = a[c], b[c]
        return int((a[:, 1] + (u - a[:, 0]) * (b[:, 1] - a[:, 1]) / (b[:, 0] - a[:, 0]) > v).sum()) % 2 == 1

    def inside(self, u, v):
        u, v = u + 1.3e-5 * self.patch.size[0], v + 0.7e-5 * self.patch.size[1]
        return (not len(self.edges) or self._under(self.edges, u, v)) and \
            not (len(self.holes) and self._under(self.holes, u, v))

    def status(self, rect):
        """'in', 'out' or 'cut' for a rectangle of the layout."""
        if self._crossed(rect, self.edges) or self._crossed(rect, self.holes):
            return 'cut'
        return 'in' if self.inside((rect[0] + rect[1]) / 2, (rect[2] + rect[3]) / 2) else 'out'

    # drawing

    def lines(self, a, b, axis, scale, most=BIG):
        """Even cuts between a and b (cm), close enough to follow the curve."""
        n = int(math.ceil((b - a) / min(self.step[axis] * scale, most) - 1e-6))
        return np.linspace(a, b, max(min(n, 400), 1) + 1)

    def plate(self, part, frame, rect, hi, lo=None, bevel=0.0, xs=None, ys=None, shape=None, under=None,
              wear=None, clip=True, loop=None, holes=None, fine=BIG):
        """A slab. rect is x0, x1, y0, y1 in cm on this frame; hi and lo are heights.

        shape(x, y) adds to the height. under gives it an underside, that far below
        its top. loop cuts it to any closed shape instead of the surface's outline.
        """
        x0, x1, y0, y1 = rect
        if x1 - x0 < 1e-4 or y1 - y0 < 1e-4:
            return False
        bevel = min(bevel, 0.25 * (x1 - x0), 0.25 * (y1 - y0), max(hi - (self.low if lo is None else lo), 0) * 0.9)
        lo = self.low if lo is None else lo
        xs = self.lines(x0, x1, 0, frame.su, fine) if xs is None else np.asarray(xs, float)
        ys = self.lines(y0, y1, 1, frame.sv, fine) if ys is None else np.asarray(ys, float)
        state = 'in'
        if clip and loop is None and holes is None:
            state = self.status((frame.u + x0 / frame.su, frame.u + x1 / frame.su,
                                 frame.v + y0 / frame.sv, frame.v + y1 / frame.sv))
        if state == 'out':
            return False
        if state == 'in' and loop is None and holes is None:
            gx, gy = xs, ys
            if bevel:                                      # only the lines that are still on top
                gx, gy = (np.concatenate([[a + bevel], g[(g > a + 1.3 * bevel) & (g < b - 1.3 * bevel)], [b - bevel]])
                          for a, b, g in ((x0, x1, xs), (y0, y1, ys)))
            top = np.stack([np.tile(gx, len(gy)), np.repeat(gy, len(gx))], 1)
            conn, rim = _grid(len(gx) - 1, len(gy) - 1)
            self._raise(part, frame, top, np.full(len(conn) // 4, 4), conn, [rim], hi, lo, bevel, shape, under, wear)
            return True
        if loop is not None or holes is not None:
            a, b = None if loop is None else loop_edges(loop), holes
        else:
            a, b = frame.local(self.edges), frame.local(self.holes)
        simple = shape is None and len(xs) == 2 and len(ys) == 2 and fine >= BIG and not (wear and wear.bumps)
        if not simple and not bevel:
            cut = region(rect, a, b, xs[1:-1], ys[1:-1])
        else:                                             # the bare outline first, then move it in for the bevel
            cut = region(rect, a, b)
            if cut is None:
                return False
            loops = [simplify(cut[0][r]) for r in rims(cut[1]) if len(r) > 2]
            loops = [(q, cross2(q, np.roll(q, -1, 0)).sum() / 2) for q in loops if len(q) > 2]
            good = []
            for q, ar in loops:
                round_ = np.linalg.norm(np.roll(q, -1, 0) - q, axis=1).sum()
                if ar > 0 and 2 * ar / round_ < max(0.5 * bevel, 0.01 * (x1 - x0), 1e-3):
                    continue                              # a sliver
                if ar > 0:
                    bevel = min(bevel, 0.4 * ar / round_)
                good.append((q, ar))
            if not any(ar > 0 for _, ar in good):
                return False
            good = [(q, ar) + inset(q, bevel) for q, ar in good]
            bevel = min(g[3] for g in good)
            tops = [q - outward(q) * bevel for _, _, q, _ in good]
            if simple and min(g[1] for g in good) > 0:
                for top in tops:
                    self._raise(part, frame, top, np.array([len(top)]), np.arange(len(top)), [np.arange(len(top))],
                                hi, lo, bevel, None, under, wear)
                return True
            cut = region(rect, np.concatenate([loop_edges(q) for q in tops]), None,
                         () if simple else xs[1:-1], () if simple else ys[1:-1])
        if cut is None:
            return False
        pts, faces = cut
        around = rims(faces)
        area = sum(cross2(pts[r], np.roll(pts[r], -1, 0)).sum() / 2 for r in around)
        if area < 0.004 * (x1 - x0) * (y1 - y0):
            return False
        self._raise(part, frame, pts, np.array([len(f) for f in faces]), np.concatenate([np.array(f) for f in faces]),
                    [np.array(r) for r in around if len(r) > 2], hi, lo, bevel, shape, under, wear)
        return True

    def _raise(self, part, frame, top, counts, conn, loops, hi, lo, bevel, shape, under, wear):
        """Give flat faces a height, sides, and an underside if wanted."""
        h = np.full(len(top), float(hi))
        if shape is not None:
            h = h + shape(top[:, 0], top[:, 1])
        pts, tex = [np.column_stack([top, h])], [top]
        cs, cn, tn = [counts], [conn], [conn]
        n = nt = len(top)
        deep = h - under if under is not None else np.full(len(top), float(lo))
        steps = int(self.job.p['bevelSteps']) if part in ('panels', 'accents') else 1
        turn = np.arange(1, steps + 1) * (math.pi / 2 / steps)
        chord = 2 * math.sin(math.pi / 4 / steps) * bevel  # along each facet of the bevel
        span = np.ptp(top, axis=0).max()
        beside = top[:, 0].max() + 0.05 * span
        remap = np.arange(len(top))                        # where the underside joins the sides
        for rim in loops:
            xy, m = top[rim], len(rim)
            out = outward(xy)
            levels = [(bevel * math.sin(a), h[rim] - bevel * (1 - math.cos(a)), np.full(m, (k + 1) * chord))
                      for k, a in enumerate(turn)] if bevel else []
            start = levels[-1] if bevel else (0.0, h[rim], np.zeros(m))
            levels.append((start[0], deep[rim], start[2] + np.abs(start[1] - deep[rim])))
            # sides of a simple shape fold out flat all round it. Any others would land on
            # each other, so they become a strip of their own
            d = np.roll(xy, -1, 0) - xy
            size = np.linalg.norm(d, axis=1)
            bend = cross2(np.roll(d, 1, 0), d) > -1e-6 * size * np.roll(size, 1)
            fans = bend.all() and cross2(xy, np.roll(xy, -1, 0)).sum() > 0
            ring = np.arange(m)
            if fans:
                t_above = rim, np.roll(rim, -1)
            else:
                # in rows about as long as the panel, broken at corners where possible
                deepest = levels[-1][2].max() + 0.05 * span
                left, right, owner, at, x, row = [], [], [], [], 0.0, 0
                for k in range(m):
                    if not k or x + size[k] > span * 1.05 and x > 0:
                        x, row = 0.0, row + bool(k)
                        owner.append(k)
                        at.append((0.0, row))
                    left.append(len(at) - 1)
                    x += size[k]
                    owner.append((k + 1) % m)
                    at.append((x, row))
                    right.append(len(at) - 1)
                left, right, owner, at = (np.array(q) for q in (left, right, owner, at))
                strip = np.column_stack([beside + at[:, 0], top[:, 1].max() - at[:, 1] * deepest])
                tex.append(strip)
                t_above = left + nt, right + nt
                nt += len(strip)
            above = rim
            for step, height, run in levels:
                below = ring + n
                pts.append(np.column_stack([xy + out * step, height]))
                if fans:
                    tex.append(xy + out * run[:, None])
                    t_below = ring + nt, np.roll(ring, -1) + nt
                    nt += m
                else:
                    tex.append(strip - np.column_stack([np.zeros(len(strip)), run[owner]]))
                    t_below = left + nt, right + nt
                    nt += len(strip)
                cs.append(np.full(m, 4))
                cn.append(np.stack([above, below, np.roll(below, -1), np.roll(above, -1)], 1).reshape(-1))
                tn.append(np.stack([t_above[0], t_below[0], t_below[1], t_above[1]], 1).reshape(-1))
                n += m
                above, t_above = below, t_below
            if not fans:
                beside += at[:, 0].max() + 0.05 * span
            remap[rim] = above
        p, t = np.concatenate(pts), np.concatenate(tex)
        cs, cn, tn = np.concatenate(cs), np.concatenate(cn), np.concatenate(tn)
        if under is not None:
            base = np.column_stack([top, deep])
            at = np.cumsum(counts) - counts
            back = np.concatenate([conn[s:s + c][::-1] for s, c in zip(at, counts)]) if len(set(counts.tolist())) > 1 \
                else conn.reshape(-1, counts[0])[:, ::-1].reshape(-1)
            rimmed = np.zeros(len(top), bool)
            for rim in loops:
                rimmed[rim] = True
            remap = np.where(rimmed, remap, np.arange(len(top)) + n)
            size = t[:, 0].max() - t[:, 0].min()
            tn = np.concatenate([tn, back + len(t)])
            t = np.concatenate([t, np.column_stack([-top[:, 0] + size * 1.05 + 2 * top[:, 0].max(), top[:, 1]])])
            cn = np.concatenate([cn, remap[back]])
            cs = np.concatenate([cs, counts])
            used = np.unique(cn)
            p = np.concatenate([p, base])[used]
            cn = np.searchsorted(used, cn)
        self.put(part, frame, p, t, cs, cn, tn, wear)

    def put(self, part, frame, p, t, counts, conn, tconn=None, wear=None):
        if wear:
            p = wear(p)
        q = frame.out(p)
        q[:, 2] += self.raise_by
        unitless = 1.0 / (100.0 * self.job.p['scale'])
        self.bucket(part).add(q, (t + [frame.u, frame.v]) * unitless, counts, conn, tconn)

    def band(self, part, frame, xy, section, wear=None):
        """Sweep a section round a closed loop: window frames, flanges, rings.
        section is (outward cm, height) points, closed."""
        m, k = len(xy), len(section)
        out = outward(xy)
        p = np.concatenate([np.column_stack([xy + out * a, np.full(m, b)]) for a, b in section])
        sec = np.array(section + [section[0]], float)
        across = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(sec, axis=0), axis=1))])
        along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(xy, -1, 0) - xy, axis=1))])
        t = np.stack([np.tile(along, k + 1), np.repeat(across, m + 1)], 1) + xy.min(0)
        i, j = np.arange(k)[:, None], np.arange(m)[None]
        v = lambda a, b: (a % k) * m + b % m
        w = lambda a, b: a * (m + 1) + b
        conn = np.stack(np.broadcast_arrays(v(i, j), v(i + 1, j), v(i + 1, j + 1), v(i, j + 1)), -1).reshape(-1)
        tc = np.stack(np.broadcast_arrays(w(i, j), w(i + 1, j), w(i + 1, j + 1), w(i, j + 1)), -1).reshape(-1)
        area = cross2(sec[:-1], sec[1:]).sum()
        if area > 0:                                       # face outwards whichever way it was drawn
            conn, tc = conn.reshape(-1, 4)[:, ::-1].reshape(-1), tc.reshape(-1, 4)[:, ::-1].reshape(-1)
        self.put(part, frame, p, t, np.full(k * m, 4), conn, tc, wear)

    def along(self, xy, frame):
        """More points on a loop, so it follows the surface and looks round."""
        out = []
        for a, b in zip(xy, np.roll(xy, -1, 0)):
            d = np.abs(b - a)
            n = max(int(math.ceil(d[0] / (self.step[0] * frame.su) - 1e-6)),
                    int(math.ceil(d[1] / (self.step[1] * frame.sv) - 1e-6)), 1)
            out.append(a + (b - a) * np.linspace(0, 1, min(n, 200), endpoint=False)[:, None])
        return np.concatenate(out)

    def fixings(self, frame, xy, h, wear=None, kind=None, size=None, clip=True):
        """Bolts or rivets at these spots on a frame."""
        kind = kind or self.job.p['fixing']
        if kind == 'none' or not len(xy):
            return
        p = np.column_stack([np.asarray(xy, float).reshape(-1, 2), np.broadcast_to(h, len(xy))])
        r = (size or self.job.p['fixSize']) / 2
        if clip and (len(self.edges) or len(self.holes)):
            q = frame.out(p)
            mx, my = r * 1.1 / frame.su, r * 1.1 / frame.sv
            ok = [self.status((u - mx, u + mx, v - my, v + my)) == 'in' for u, v in q[:, :2]]
            p = p[np.array(ok, bool)]
        if not len(p):
            return
        if wear:
            p = wear(p)
        q = frame.out(p)
        q[:, 2] += self.raise_by
        self.fix.append((kind, q, r))
        self.job.fixed += len(q)
        if self.job.fixed > MAX_FIXINGS:
            raise PanelGenError('That needs more than {:,} bolts or rivets. Space them wider, make the '
                                'panels bigger, or turn them off.'.format(MAX_FIXINGS))


def fixing_shape(kind, detail):
    """One bolt, rivet or screw, radius 1, standing on the ground (z up)."""
    if kind == 'hex':
        rings = [(1.0, -0.4, 6), (1.0, 0.55, 6), (0.82, 0.7, 6)]
        if detail == 0:
            rings = rings[:2]
    elif kind == 'screw':                                # a hex head on a rubber washer
        rings = [(1.0, -0.4, 6), (0.95, 0.18, 6), (0.55, 0.22, 6), (0.52, 0.75, 6)]
    else:
        n = (6, 8, 12)[detail]
        rings = [(1.0, -0.4, n), (1.0, 0.1, n), (0.8, 0.48, n), (0.42, 0.7, n)]
        rings = rings[:1] + rings[2:] if detail == 0 else rings
    n = rings[0][2]
    a = np.arange(n) * 2 * math.pi / n
    v = np.concatenate([np.column_stack([np.cos(a) * r, np.sin(a) * r, np.full(n, z)]) for r, z, _ in rings])
    conn, counts, tex = [], [], []
    out = 1.0 + np.cumsum([0] + [math.hypot(x[0] - y[0], x[1] - y[1]) for x, y in zip(rings, rings[1:])])[::-1]
    for k, r in enumerate(out):
        tex.append(np.column_stack([np.cos(a), np.sin(a)]) * (r - 1.0 + rings[-1][0]))
    for k in range(len(rings) - 1):
        for j in range(n):
            i = (j + 1) % n
            conn += [k * n + j, k * n + i, (k + 1) * n + i, (k + 1) * n + j]
            counts.append(4)
    conn += [(len(rings) - 1) * n + j for j in range(n)]
    counts.append(n)
    return v, np.array(counts), np.array(conn), np.concatenate(tex)


def fixing_mesh(sheets, kind, job):
    """All the bolts of one kind, turned to stand on the surface."""
    v, counts, conn, tex = fixing_shape(kind, job.p['detail'])
    spots, radii, ups, sides, uvs = [], [], [], [], []
    for s in sheets:
        mine = [(q, r) for k, q, r in s.fix if k == kind]
        if not mine:
            continue
        q = np.concatenate([x for x, _ in mine])
        p, n = s.patch.lift(q, normals=True)
        e = np.zeros_like(q)
        e[:, 0] = 1e-3 * max(s.patch.size[0], 1e-6)
        side = s.patch.lift(q + e) - p
        side = unit(side - (side * n).sum(1)[:, None] * n)
        spots.append(p)
        ups.append(n)
        sides.append(side)
        radii.append(np.concatenate([np.full(len(x), r) for x, r in mine]))
        uvs.append(q[:, :2])
    if not spots:
        return None
    p, n, x, r, uv = (np.concatenate(a) for a in (spots, ups, sides, radii, uvs))
    y = np.cross(n, x)
    spin = job.dice(2).uniform(0, 2 * math.pi, len(p)) if kind != 'rivet' else np.zeros(len(p))
    x, y = x * np.cos(spin)[:, None] + y * np.sin(spin)[:, None], y * np.cos(spin)[:, None] - x * np.sin(spin)[:, None]
    k = len(p)
    verts = p[:, None] + r[:, None, None] * (v[None, :, :1] * x[:, None] + v[None, :, 1:2] * y[:, None] +
                                             v[None, :, 2:] * n[:, None])
    nv = len(v)
    each = np.arange(k)[:, None] * nv
    c = (conn[None] + each).reshape(-1)
    t = (uv[:, None] + tex[None] * r[:, None, None]).reshape(-1, 2) / (100.0 * job.p['scale'])
    return Mesh(verts.reshape(-1, 3), np.tile(counts, k), c, t, c, np.repeat(np.arange(k), len(counts)))


# ── panels ───────────────────────────────────────────────────────────────────

class _Job(object):
    """One build: the settings in cm, and the dice."""

    CM = ('width', 'height', 'thickness', 'gap', 'bevel', 'overlap', 'endLap', 'fixSize', 'fixSpacing', 'trimWidth',
          'waveWidth', 'waveDepth', 'ribSpacing', 'ribSize', 'winWidth', 'winHeight', 'winGap', 'winFrame', 'winBar')

    def __init__(self, params, keep):
        self.p = dict(params)
        for k in self.CM:
            self.p[k] = params[k] * params['scale']
        self.keep = keep
        self.rng = np.random.default_rng(params['seed'])
        self.fixed = self.panels = self.windows = self.worn = self.glazed = self.vents = 0
        self.later = []
        self.relief = 4.0 * params['scale']                # sci-fi details have their own depth, whatever the panels'
        # worn panels stand off the surface a little, so there's somewhere to dent to
        p = self.p
        knocks = p['wear'] * max(p['dents'], p['bends'])
        self.room = min(0.05 * min(p['width'], p['height']), 7 * p['scale']) * min(1.5 * knocks, 1.0)
        self.room = self.room if knocks else 1e-3 * p['thickness']

    def count(self):
        self.panels += 1
        if self.panels > MAX_PANELS:
            raise PanelGenError('That needs more than {:,} panels. Make them bigger, or raise Scale.'.format(MAX_PANELS))

    def dice(self, *key):
        """Dice of their own for one job, so using them never changes anything else."""
        return np.random.default_rng((self.p['seed'],) + key)

    def wear(self, w, h, room, loose=1.0, at=(0, 0)):
        """What has happened to one panel. room is how far it can stray, in cm.

        Everything is rolled every time, whatever the sliders say: they only set
        how much of it shows. So more wear adds to what's there already.
        """
        p = self.p
        self.worn += 1
        rng = self.dice(1, self.worn)
        roll, stray, lots = rng.random(16), rng.uniform(-1, 1, 5), rng.random((12, 7))
        arrive = np.cumsum(rng.exponential(size=12))       # how worn it is when each dent turns up
        if roll[0] < p['missing'] / 100.0:
            return None
        messy, wear = p['messy'], p['wear']
        if messy == 0 and wear == 0:
            return False
        far, small = math.hypot(w, h) / 2, min(w, h)
        # two neighbours straying towards each other still only just meet
        shift = tuple(stray[:2] * messy * room * loose * 0.25)
        spin = stray[2] * messy * room * loose * 0.22 / far
        tilt = stray[3:] * messy * min(p['thickness'] * 0.35, 1.2 * p['scale'], 0.02 * small) / (max(w, h) / 2)
        bumps = []
        much = 3.0 * wear * p['dents']
        for k in np.flatnonzero(arrive < much):
            x, y, r, long_, a, deep, _ = lots[k]
            r = small * (0.06 + 0.16 * r)
            grown = min((much - arrive[k]) / 0.8, 1.0)     # starts shallow
            bumps.append(((x - 0.5) * 0.84 * w, (y - 0.5) * 0.84 * h, r, r * (0.7 + 0.8 * long_), a * math.pi,
                          r * (0.12 + 0.23 * deep) * (0.4 + 0.6 * wear) * grown))
        much = wear * p['bends'] * 1.2
        if roll[1] < much:                                 # a crease or bow right across
            a = (roll[7] - 0.5) * 0.7 + (math.pi / 2 if roll[2] < 0.5 else 0)
            r = small * (0.12 + 0.23 * roll[8])
            bumps.append(((roll[9] - 0.5) * 0.6 * w, (roll[10] - 0.5) * 0.6 * h, r, 6 * max(w, h), a,
                          r * (0.08 + 0.22 * roll[11]) * (0.4 + 0.6 * wear) * (1 if roll[3] < 0.75 else -0.6) *
                          min((much - roll[1]) / 0.2, 1.0)))
        corner = None
        much = wear * p['lifted'] * 0.9
        if roll[4] < much:
            corner = (1 if roll[5] < 0.5 else -1, 1 if roll[6] < 0.5 else -1, 0.25 + 0.35 * roll[12],
                      small * (0.04 + 0.18 * roll[13]) * wear * min((much - roll[4]) / 0.2, 1.0))
        return _Wear(shift, spin, tuple(tilt), bumps, corner, (w, h), at, self.room + 0.7 * p['thickness'])


def _rows(sheet, height, vary, rng):
    """Where the rows go up a patch: v of each joint."""
    patch = sheet.patch
    lo, hi = patch.lo[0], patch.hi[0]
    rulers = [patch.ruler(1, lo + (hi - lo) * f) for f in ((0.5,) if patch.flat else (0.1, 0.3, 0.5, 0.7, 0.9))]
    x = rulers[0][0]
    d = np.median([r[1] for r in rulers], axis=0)
    a, b = 0.0, d[-1]
    cap = [0.0, 0.0]
    for k in (0, 1):
        if patch.poles[k]:
            cap[k] = min(0.45 * height, 0.15 * b)
    a, b = cap[0], b - cap[1]
    n = max(int(round((b - a) / height)), 1)
    w = np.ones(n)
    if vary and n > 1:
        w = np.exp(rng.uniform(-1, 1, n) * vary * 0.55)
    cuts = a + (b - a) * np.concatenate([[0], np.cumsum(w) / w.sum()])
    return np.interp(cuts, d, x), [np.interp(a, d, x), np.interp(b, d, x)]


def _columns(sheet, v, width, offset=0.0, whole=None):
    """Where the joints go along a row at v: u of each joint, and the real width."""
    x, d = sheet.patch.ruler(0, v)
    total = d[-1]
    if sheet.patch.period[0]:
        n = max(int(round(total / width)), 3)
        size = total / n
        s = np.arange(n + 1) * size + (offset % 1.0) * size
        u = np.interp(s % total, d, x) + np.floor(s / total + 1e-9) * sheet.patch.period[0]
        u[np.diff(u, prepend=u[0] - 1) <= 0] += sheet.patch.period[0]
        return u, size
    n = max(int(round(total / width)), 1)
    size = total / n
    if offset % 1.0 > 1e-3:
        s = np.concatenate([[0], (np.arange(n + 1) + offset % 1.0) * size])
        s = np.append(s[s < total - 0.05 * size], total)
    else:
        s = np.arange(n + 1) * size
    return np.interp(s, d, x), size


def _cells(sheet, width, height, vary, stagger):
    """Panels as (u0, u1, v0, v1, row, column)."""
    rows, _ = _rows(sheet, height, vary, sheet.job.rng)
    for r in range(len(rows) - 1):
        v = (rows[r] + rows[r + 1]) / 2
        off = stagger if r % 2 else 0.0
        us, _ = _columns(sheet, v, width, off)
        for c in range(len(us) - 1):
            yield us[c], us[c + 1], rows[r], rows[r + 1], r, c


def _cell_frame(sheet, u0, u1, v0, v1):
    f = _Frame(sheet.patch, (u0 + u1) / 2, (v0 + v1) / 2)
    return f, (u1 - u0) * f.su / 2, (v1 - v0) * f.sv / 2


def _spread(a, b, spacing):
    """Evenly spaced from a to b, both ends included."""
    n = max(int(round((b - a) / spacing)), 1)
    return np.linspace(a, b, n + 1)


def _perimeter(w, h, inset, spacing):
    """Spots round the edge of a panel, half sizes w and h."""
    x, y = w - inset, h - inset
    if x <= 0 or y <= 0:
        return np.zeros((0, 2))
    xs, ys = _spread(-x, x, spacing), _spread(-y, y, spacing)[1:-1]
    return np.array([(a, s * y) for s in (-1, 1) for a in xs] + [(s * x, a) for s in (-1, 1) for a in ys])


def _fine(job, w, h, wear):
    return min(w, h) / (3.0, 5.0, 8.0)[job.p['detail']] if wear and (wear.bumps or wear.corner) else BIG


def panels_flat(sheet, part='panels'):
    job, p = sheet.job, sheet.job.p
    g = p['gap'] / 2
    for u0, u1, v0, v1, r, c in _cells(sheet, p['width'], p['height'], p['vary'], p['stagger']):
        f, w, h = _cell_frame(sheet, u0, u1, v0, v1)
        if min(w, h) <= g * 1.5:
            continue
        wear = job.wear(2 * w, 2 * h, p['gap'])
        if wear is None:
            continue
        if sheet.plate(part, f, (-w + g, w - g, -h + g, h - g), p['thickness'], bevel=p['bevel'], wear=wear,
                       fine=_fine(job, 2 * w, 2 * h, wear)):
            job.count()
            inset = g + max(p['fixSize'], 0.04 * min(w, h))
            sheet.fixings(f, _perimeter(w, h, inset, p['fixSpacing']), p['thickness'], wear)


def panels_plates(sheet):
    """Ship and boiler plating: every other row laps over its neighbours."""
    job, p = sheet.job, sheet.job.p
    t, g, lap = p['thickness'], p['gap'] / 2, p['overlap']
    edge = max(p['fixSize'] * 1.1, 0.35 * lap)
    for u0, u1, v0, v1, r, c in _cells(sheet, p['width'], p['height'], p['vary'], p['stagger']):
        f, w, h = _cell_frame(sheet, u0, u1, v0, v1)
        over = r % 2 == 1 and lap > 0
        up = h + (lap / 2 if over else -g)
        wear = job.wear(2 * w, 2 * h, max(p['gap'], lap * 0.15))
        if wear is None or w <= g:
            continue
        top = 2 * t if over else t
        if not sheet.plate('panels', f, (-w + g, w - g, -up, up), top, bevel=p['bevel'], wear=wear,
                           fine=_fine(job, 2 * w, 2 * h, wear)):
            continue
        job.count()
        s = p['fixSpacing']
        x = _spread(-w + g + edge, w - g - edge, s)
        inner = h - lap / 2 if lap else h
        y = _spread(-inner + edge, inner - edge, s)
        spots = [(k * (w - g - edge), b) for k in (-1, 1) for b in y]
        if over:
            spots += [(a, k * (up - edge)) for k in (-1, 1) for a in x[1:-1]]
        elif not lap:
            spots += [(a, k * (up - edge)) for k in (-1, 1) for a in x[1:-1]]
        sheet.fixings(f, spots, top, wear)


def _wave(kind, width, n, detail):
    """Cut positions across n waves, and the height (0-1) at each."""
    if kind == 'sine':
        k = (6, 8, 12)[detail]
        x = np.arange(n * k + 1) / k
        return x * width, 0.5 + 0.5 * np.cos(2 * math.pi * x)
    knots, h = np.array([0, 0.25, 0.375, 0.875]), np.array([1, 1, 0, 0])
    x = np.append((np.arange(n)[:, None] + knots).reshape(-1), n)
    return x * width, np.append(np.tile(h, n), 1)


def panels_iron(sheet):
    """Corrugated sheets, lapped at the sides and ends."""
    job, p = sheet.job, sheet.job.p
    t, depth = p['thickness'], p['waveDepth']
    # how far a sheet stands off the one it laps: loose ones ride up on its waves
    loose = p['messy'] + 0.6 * p['wear'] * max(p['bends'], p['dents'])
    rise = t * 1.6 + depth * min(0.02 + 1.3 * loose, 1.0)
    under_row = None
    cover = max(int(round(p['width'] / p['waveWidth'])), 2)
    rows, _ = _rows(sheet, p['height'], p['vary'] * 0.5, job.rng)
    domed = not sheet.patch.flat and sheet.patch.turn[1] > 0 and sheet.patch.kind != 'flat'
    if not job.keep:                                       # line the outside up with the original
        neat = t * 1.6 + depth * 0.02
        climb = 0.0
        if p['endLap'] and len(rows) > 2:
            climb = max(2.2 * neat, neat + depth + 2 * t) if domed else 2.2 * neat
        sheet.raise_by = -(t + depth + (neat if p['overlap'] else 0.0) + climb)
    for r in range(len(rows) - 1):
        us, _ = _columns(sheet, (rows[r] + rows[r + 1]) / 2, p['width'], p['stagger'] if r % 2 else 0.0)
        # on a dome each row has its own number of waves, so they can't nest
        rough = r and (len(us) != under_row or domed)
        drop = max(2.2 * rise, rise + depth + 2 * t) if rough else 2.2 * rise
        under_row = len(us)
        for c in range(len(us) - 1):
            f, w, h = _cell_frame(sheet, us[c], us[c + 1], rows[r], rows[r + 1])
            waves = max(int(round(2 * w / (p['waveWidth']))), 1) if c in (0, len(us) - 2) else cover
            pitch = 2 * w / waves
            side = int(math.ceil(p['overlap'] / pitch - 0.25)) if p['overlap'] > 0 else 0
            end = p['endLap'] if r else 0.0
            wear = job.wear(2 * w + side * pitch, 2 * h + end, 0.35 * pitch + 2.0 * p['scale'],
                            at=(side * pitch / 2, -end / 2))
            if wear is None:
                continue
            x, wave = _wave('sine', pitch, waves + side, p['detail'])
            x = x - w
            # each sheet climbs on to the next one's edge, and over the top of the row below
            lift = np.zeros_like(x)
            if side:
                lift = rise * np.clip((x - (w - pitch)) / pitch, 0, 1)
            tall = 2 * h + end
            most = min(tall / (2 if not wear else (4, 8, 14)[p['detail']]), BIG)
            # flat over the row below, then down to the wall before the next row laps it
            y = np.unique(np.concatenate([sheet.lines(-h - end, h, 1, f.sv, most), [-h, h - end] if end else []]))
            slope = lambda a, b, H=h, E=end, D=drop: D * np.clip((H - E - b) / (2 * H - E), 0, 1) if E else 0.0
            shape = lambda a, b, X=x, W=wave, L=lift: np.interp(a, X, W * depth + L) + slope(a, b)
            made = sheet.plate('panels', f, (x[0], x[-1], y[0], y[-1]), t, xs=x, ys=y, shape=shape, under=t, wear=wear)
            if not made:
                continue
            job.count()
            if p['fixing'] != 'none':
                crest = np.arange(0, waves + 1, max(int(round(waves / 4.0)), 1)) * pitch - w
                lines = _spread(-h + 4 * p['scale'], h - max(p['endLap'], 4 * p['scale']) / 2, p['fixSpacing'])
                spots = np.array([(a, b) for b in lines for a in crest])
                sheet.fixings(f, spots, t + shape(spots[:, 0], spots[:, 1]), wear)


def panels_container(sheet):
    """Pressed steel sheets between the frame."""
    job, p = sheet.job, sheet.job.p
    t, depth = p['thickness'], p['waveDepth']
    rows, _ = _rows(sheet, p['height'], 0.0, job.rng)
    for r in range(len(rows) - 1):
        us, _ = _columns(sheet, (rows[r] + rows[r + 1]) / 2, p['width'])
        for c in range(len(us) - 1):
            f, w, h = _cell_frame(sheet, us[c], us[c + 1], rows[r], rows[r + 1])
            waves = max(int(round(2 * w / p['waveWidth'])), 1)
            x, wave = _wave('box', 2 * w / waves, waves, p['detail'])
            wear = job.wear(2 * w, 2 * h, 0.0)
            if wear is None:
                continue
            if wear:                                        # welded in: it can dent, not slide or peel
                wear.shift, wear.spin, wear.corner, wear.tilt = (0, 0), 0.0, None, (0, 0)
            x = x - w
            y = sheet.lines(-h, h, 1, f.sv, 2 * h / (6, 12, 20)[p['detail']] if wear and wear.bumps else BIG)
            if sheet.plate('panels', f, (-w, w, -h, h), t, xs=x, ys=y,
                           shape=lambda a, b, X=x, W=wave: np.interp(a, X, W * depth), under=t, wear=wear):
                job.count()


def container_doors(sheet):
    """Two doors with locking bars, cams, handles and hinges."""
    job, p, k = sheet.job, sheet.job.p, sheet.job.p['scale']
    patch = sheet.patch
    f = _Frame(patch, *((patch.lo + patch.hi) / 2))
    W, H = patch.size[0] * f.su / 2 - p['trimWidth'], patch.size[1] * f.sv / 2 - p['trimWidth']
    if W < 20 * k or H < 20 * k:
        return
    deep = p['waveDepth']
    for side in (-1, 1):
        a, b = sorted((side * 0.6 * k, side * W))
        sheet.plate('panels', f, (a, b, -H, H), deep * 0.5, bevel=0.3 * k)
        rim = 7 * k                                        # raised edge round each door
        for q in ((a, a + rim, -H, H), (b - rim, b, -H, H), (a + rim, b - rim, H - rim, H), (a + rim, b - rim, -H, -H + rim)):
            sheet.plate('panels', f, q, deep, bevel=0.3 * k)
        n = max(int(round(2 * H / (55 * k))), 2)
        for y in np.linspace(-H, H, n + 1)[1:-1]:          # pressed ribs
            sheet.plate('panels', f, (a + rim * 1.3, b - rim * 1.3, y - 9 * k, y + 9 * k), deep * 0.9, bevel=1.2 * k)
        job.count()
        for at in (0.24, 0.72):
            x = a + (b - a) * (at if side > 0 else 1 - at)
            r = 1.7 * k
            z = deep + 3.2 * k
            xs = np.linspace(-r, r, 7)
            round_ = lambda q, _, X=x, R=r: np.sqrt(np.maximum(R * R - (q - X) ** 2, 0))
            sheet.plate('details', f, (x - r, x + r, -H - 3 * k, H + 3 * k), z, xs=x + xs, shape=round_, lo=z - r)
            for y in (-H + 5 * k, -H * 0.45, H * 0.45, H - 5 * k):
                sheet.plate('details', f, (x - 4.5 * k, x + 4.5 * k, y - 3 * k, y + 3 * k), z + r + 0.6 * k, bevel=0.4 * k)
                sheet.fixings(f, [(x + s * 3.3 * k, y) for s in (-1, 1)], z + r + 0.6 * k, kind='hex', size=1.8 * k)
            y = -0.14 * H + (0 if at < 0.5 else 6 * k)
            sheet.plate('details', f, (x - 2.2 * k, x + 2.2 * k, y - 4 * k, y + 4 * k), z + r + 2.4 * k, bevel=0.4 * k)
            q = sorted((x, x + side * min(38 * k, 0.4 * (b - a)) * (1 if at < 0.5 else -1)))   # folded over its own door
            sheet.plate('details', f, (q[0], q[1], y - 1.4 * k, y + 1.4 * k), z + r + 4 * k, lo=z + r + 2 * k,
                        under=1.6 * k, bevel=0.3 * k)
        for y in np.linspace(-H * 0.85, H * 0.85, 4):
            x = side * W
            q = sorted((x - side * 8 * k, x + side * 3 * k))
            sheet.plate('details', f, (q[0], q[1], y - 5 * k, y + 5 * k), deep + 1.4 * k, bevel=0.4 * k)
            sheet.fixings(f, [(x - side * 5 * k, y + s * 2.8 * k) for s in (-1, 1)], deep + 1.4 * k, kind='hex', size=1.8 * k)


# sci-fi

def _split_cell(rng, x0, x1, y0, y1, small, vary, depth=0):
    """Cut a rectangle into mixed sizes."""
    w, h = x1 - x0, y1 - y0
    if depth < 5 and rng.random() < vary * (1.05 - 0.17 * depth) and max(w, h) > 2 * small:
        t = rng.choice([0.25, 1 / 3.0, 0.5, 0.5, 2 / 3.0, 0.75])
        upright = w > h * rng.uniform(0.6, 1.6)
        if (w if upright else h) * min(t, 1 - t) > small:
            if upright:
                m = x0 + w * t
                return (_split_cell(rng, x0, m, y0, y1, small, vary, depth + 1) +
                        _split_cell(rng, m, x1, y0, y1, small, vary, depth + 1))
            m = y0 + h * t
            return (_split_cell(rng, x0, x1, y0, m, small, vary, depth + 1) +
                    _split_cell(rng, x0, x1, m, y1, small, vary, depth + 1))
    return [(x0, x1, y0, y1)]


def _cut_corners(w, h, cut, which):
    """A rectangle with some corners cut off, as a loop. Half sizes."""
    c = [(-w, -h), (w, -h), (w, h), (-w, h)]
    d = [((0, 1), (1, 0)), ((-1, 0), (0, 1)), ((0, -1), (-1, 0)), ((1, 0), (0, -1))]
    out = []
    for (x, y), (a, b), on in zip(c, d, which):
        out += [(x + a[0] * cut, y + a[1] * cut), (x + b[0] * cut, y + b[1] * cut)] if on else [(x, y)]
    return np.array(out)


def panels_scifi(sheet):
    job, p, rng = sheet.job, sheet.job.p, sheet.job.rng
    g, t, k = p['gap'] / 2, p['thickness'], p['scale']
    small = max(min(p['width'], p['height']) * 0.18, 6 * g)
    big = 1 + p['vary'] * 0.8                              # start larger, then cut up
    for u0, u1, v0, v1, r, c in _cells(sheet, p['width'] * big, p['height'] * big, p['vary'] * 0.6, p['stagger']):
        f0, w0, h0 = _cell_frame(sheet, u0, u1, v0, v1)
        for x0, x1, y0, y1 in _split_cell(rng, -w0, w0, -h0, h0, small, p['vary']):
            a, b = f0.u + x0 / f0.su, f0.u + x1 / f0.su
            f, w, h = _cell_frame(sheet, a, b, f0.v + y0 / f0.sv, f0.v + y1 / f0.sv)
            w, h = w - g, h - g
            if min(w, h) < 1.2 * max(g, 1e-3):
                continue
            wear = job.wear(2 * w, 2 * h, p['gap'])
            roll = rng.random(8)                           # always rolled, so sliders don't reshuffle
            if wear is None:
                continue
            level = t + p['vary'] * job.relief * (0, 0, 0, 0.5, 0.9, -0.4 * min(t / job.relief, 1.0))[int(roll[0] * 6)]
            sheet.dice = job.dice(3, job.worn)
            part = 'accents' if roll[1] < 0.16 else 'panels'
            status = sheet.status((a, b, f0.v + y0 / f0.sv, f0.v + y1 / f0.sv))
            size = min(w, h)
            loop = None
            if status == 'in' and roll[2] < 0.35 * p['vary'] and size > 5 * g:
                cut = size * (0.18 + 0.3 * roll[3])
                which = [(True, False, True, False), (False, True, False, True), (True,) * 4, (False, False, True, True),
                         (False, True, False, False)][int(roll[4] * 5)]
                loop = _cut_corners(w, h, cut, which)
            made = sheet.plate(part, f, (-w, w, -h, h), level, bevel=p['bevel'], wear=wear, loop=loop,
                               fine=_fine(job, 2 * w, 2 * h, wear))
            if not made:
                continue
            job.count()
            if status != 'in':
                continue
            # what goes on it waits until every panel is known, so the vents can be counted out
            job.later.append((size > 6 * k, job.dice(6, job.worn).random(), functools.partial(
                _scifi_detail, sheet, f, w, h, level, wear, roll, loop, part, sheet.dice)))


def _scifi_detail(sheet, f, w, h, level, wear, roll, loop, part, dice, vent):
    """A vent, something else, or nothing much on one panel."""
    job, p = sheet.job, sheet.job.p
    sheet.dice = dice
    size = min(w, h)
    busy = not vent and roll[5] < p['extras'] * 0.7 and size > 6 * p['scale']
    kind = roll[6]
    if vent:
        _vent(sheet, f, w, h, level, wear)
    elif busy and kind < 0.21:
        _hatch(sheet, f, w, h, level, wear)
    elif busy and kind < 0.50:
        _boxes(sheet, f, w, h, level, wear)
    elif busy and kind < 0.66:
        _pipes(sheet, f, w, h, level, wear)
    elif busy:                                             # a second, smaller plate on top
        i = size * (0.16 + 0.14 * roll[7])
        q = None if loop is None else _cut_corners(w - i, h - i, size * 0.2, (True, False, True, False))
        sheet.plate(part, f, (-w + i, w - i, -h + i, h - i), level + job.relief * 0.4, bevel=p['bevel'] * 0.7, wear=wear,
                    loop=q, clip=False, fine=_fine(job, 2 * w, 2 * h, wear))
    if p['fixing'] != 'none' and loop is None and size > 4 * p['fixSize']:
        inset = max(p['fixSize'] * 1.3, p['bevel'] * 2)
        if not vent and (not busy or kind >= 0.21):
            inset = min(inset, 0.12 * size + p['fixSize'] * 0.5)
        sheet.fixings(f, _perimeter(w, h, inset, p['fixSpacing']), level, wear, clip=False)


def finish_scifi(job):
    """Exactly as many vents as asked for, if there are panels for them. Each extra one
    joins those already there."""
    fits = sorted((score, k) for k, (big, score, _) in enumerate(job.later) if big)
    chosen = {k for _, k in fits[:job.p['vents']]}
    for k, (_, _, detail) in enumerate(job.later):
        detail(vent=k in chosen)
    job.vents, job.later = len(chosen), []


def _vent(sheet, f, w, h, level, wear):
    """Louvred grille in a raised frame."""
    k, t = sheet.job.p['scale'], sheet.job.relief
    a, b = w * 0.72, h * 0.72
    if w > 2.2 * h:
        a = w * 0.5
    rim = 0.09 * min(a, b)
    loop = np.array([(-a, -b), (a, -b), (a, b), (-a, b)])
    sheet.band('details', f, sheet.along(loop, f), [(rim, level - 0.2 * t), (rim * 0.7, level + 0.35 * t),
                                                    (-rim * 0.2, level + 0.35 * t), (-rim, level - 0.2 * t)], wear or None)
    n = int(np.clip(2 * b / (4.5 * k), 4, 14))
    step = 2 * b / n
    for j in range(n):
        y = -b + (j + 0.5) * step
        sheet.plate('details', f, (-a, a, y - step * 0.42, y + step * 0.42), level, lo=level - 0.1 * t, wear=wear, clip=False,
                    shape=lambda _, q, Y=y, S=step: 0.3 * t * np.clip(0.5 - (q - Y) / S, 0, 1))


def _hatch(sheet, f, w, h, level, wear):
    k, t = sheet.job.p['scale'], sheet.job.relief
    s = min(w, h)
    a, b = min(w, 1.5 * s) * 0.7, min(h, 1.5 * s) * 0.7
    c = 0.25 * min(a, b)
    sheet.plate('accents', f, (-a, a, -b, b), level + 0.5 * t, bevel=0.15 * t, wear=wear, clip=False,
                loop=_cut_corners(a, b, c, (True,) * 4))
    sheet.plate('panels', f, (-a * 0.78, a * 0.78, -b * 0.78, b * 0.78), level + 0.85 * t, bevel=0.15 * t, wear=wear,
                clip=False, loop=_cut_corners(a * 0.78, b * 0.78, c * 0.8, (True,) * 4))
    for y in (-0.5, 0.5):
        sheet.plate('details', f, (-a * 1.08, -a * 0.8, y * b - 0.1 * b, y * b + 0.1 * b), level + 1.1 * t,
                    bevel=0.12 * t, wear=wear, clip=False)
    sheet.plate('details', f, (a * 0.42, a * 0.54, -0.32 * b, 0.32 * b), level + 1.5 * t, bevel=0.15 * t, wear=wear, clip=False)
    e = min(a, b) * 0.86
    sheet.fixings(f, [(sx * (a - c * 0.75), sy * (b - c * 0.75)) for sx in (-1, 1) for sy in (-1, 1)], level + 0.5 * t, wear,
                  kind='hex', size=min(0.11 * e, 3 * k), clip=False)


def _boxes(sheet, f, w, h, level, wear):
    """Small equipment boxes, never two in the same place."""
    rng, t = sheet.dice, sheet.job.relief
    cells = _split_cell(rng, -w * 0.86, w * 0.86, -h * 0.86, h * 0.86, min(w, h) * 0.22, 0.95)
    for x0, x1, y0, y1 in cells:
        r = rng.random(3)
        if r[0] < 0.35:
            continue
        g = 0.07 * min(x1 - x0, y1 - y0)
        top = level + t * (0.25 + 1.3 * r[1] ** 2)
        q = (x0 + g, x1 - g, y0 + g, y1 - g)
        sheet.plate('details', f, q, top, bevel=0.12 * t, wear=wear, clip=False)
        if r[2] < 0.3:
            i = 0.2 * min(q[1] - q[0], q[3] - q[2])
            sheet.plate('details', f, (q[0] + i, q[1] - i, q[2] + i, q[3] - i), top + 0.3 * t, bevel=0.08 * t, wear=wear,
                        clip=False)


def _pipes(sheet, f, w, h, level, wear):
    rng, t = sheet.dice, sheet.job.relief
    long_x = w > h
    a, b = (w, h) if long_x else (h, w)                    # a runs along the pipes
    n = int(rng.integers(2, 5))
    r = b * 0.8 / (n * 1.5)
    r = min(r, 1.6 * t)
    seg = (4, 6, 10)[sheet.job.p['detail']]
    arc = -np.cos(np.linspace(0, math.pi, seg + 1)) * r
    for j in range(n):
        y = (j - (n - 1) / 2.0) * r * 2.6
        e = a * 0.9
        up = lambda q, Y=y: np.sqrt(np.maximum(r * r - (q - Y) ** 2, 0))
        if long_x:
            sheet.plate('details', f, (-e, e, y - r, y + r), level + 0.3 * r, lo=level - 0.1 * t, ys=y + arc, wear=wear,
                        shape=lambda _, q, U=up: U(q), clip=False)
        else:
            sheet.plate('details', f, (y - r, y + r, -e, e), level + 0.3 * r, lo=level - 0.1 * t, xs=y + arc, wear=wear,
                        shape=lambda q, _, U=up: U(q), clip=False)
    wide = (n - 1) / 2.0 * r * 2.6 + r * 1.3
    for s in (-0.6, 0.6):                                  # straps
        q = (s * a - 0.35 * r, s * a + 0.35 * r, -wide, wide)
        sheet.plate('details', f, q if long_x else (q[2], q[3], q[0], q[1]), level + 1.5 * r, bevel=0.1 * r, wear=wear,
                    clip=False)


def pole_caps(sheet):
    """A round plate where the rows run out, at the top of a dome or the nose of a hull."""
    patch, job, p = sheet.patch, sheet.job, sheet.job.p
    if not any(patch.poles):
        return
    _, ends = _rows(sheet, p['height'], 0.0, np.random.default_rng(0))
    for k in (0, 1):
        if not patch.poles[k]:
            continue
        v0, v1 = ends[k], patch.lo[1] if k == 0 else patch.hi[1]
        n, rings = (16, 32, 48)[p['detail']], (2, 4, 6)[p['detail']]
        top = p['thickness'] * 1.3 + (p['waveDepth'] if p['style'] in ('iron', 'container') else 0)
        u = np.arange(n) / float(n) * patch.period[0]
        out = v0 + (v0 - v1) * 0.06 + np.sign(v1 - v0) * p['gap'] / 2
        pts = [np.column_stack([u, np.full(n, out), np.full(n, sheet.low)])]
        for j in range(rings):
            pts.append(np.column_stack([u, np.full(n, out + (v1 - out) * j / rings), np.full(n, top)]))
        pts.append(np.array([[0.0, v1, top]]))
        q = np.concatenate(pts)
        q[:, 2] += sheet.raise_by
        conn, counts = [], []
        for j in range(rings):
            for i in range(n):
                a, b = j * n + i, j * n + (i + 1) % n
                conn += [a, b, b + n, a + n] if k else [a, a + n, b + n, b]
                counts.append(4)
        last, tip = rings * n, (rings + 1) * n
        for i in range(n):
            a, b = last + i, last + (i + 1) % n
            conn += [a, b, tip] if k else [a, tip, b]
            counts.append(3)
        ang = u / patch.period[0] * 2 * math.pi
        far = abs(out - v1)
        rad = np.concatenate([[far + top - sheet.low], far * (1 - np.arange(rings) / float(rings))])
        tex = np.concatenate([np.column_stack([np.cos(ang), np.sin(ang)]) * r for r in rad] + [np.zeros((1, 2))])
        if k:
            tex = tex * [1, 1]
        else:
            tex = tex * [-1, 1]
        sheet.bucket('panels').add(q, (tex + [0, v1]) / (100.0 * p['scale']), np.array(counts), np.array(conn))
        job.count()
        if p['fixing'] != 'none':
            f = _Frame(patch, 0.0, v0)
            ring = np.arange(max(int(round(2 * math.pi * far / p['fixSpacing'])), 6))
            at = v0 + (v1 - v0) * 0.12
            spots = np.column_stack([ring / float(len(ring)) * patch.period[0], np.full(len(ring), at),
                                     np.full(len(ring), top + sheet.raise_by)])
            sheet.fix.append((p['fixing'], spots, p['fixSize'] / 2))
            job.fixed += len(ring)


def ribs(sheet):
    """I-beams standing up the surface."""
    job, p = sheet.job, sheet.job.p
    patch, s = sheet.patch, p['ribSize']
    us, size = _columns(sheet, (patch.lo[1] + patch.hi[1]) / 2, p['ribSpacing'])
    if not patch.period[0]:
        us = us[1:-1]
    else:
        us = us[:-1]
    ends = _rows(sheet, p['height'], 0.0, np.random.default_rng(0))[1]
    top = _top(p) + s
    for u in us:
        f = _Frame(patch, u, sum(ends) / 2)
        h = (ends[1] - ends[0]) * f.sv / 2
        tf = 0.09 * s
        sheet.plate('trim', f, (-s * 0.09, s * 0.09, -h, h), top - tf * 0.5)
        sheet.plate('trim', f, (-s * 0.42, s * 0.42, -h, h), top, lo=top - tf, under=tf, bevel=tf * 0.25)
        sheet.plate('trim', f, (-s * 0.42, s * 0.42, -h, h), _top(p) + tf, bevel=tf * 0.25)
        if p['fixing'] != 'none':
            y = _spread(-h + s * 0.4, h - s * 0.4, max(p['fixSpacing'], 1.5 * p['fixSize']))
            sheet.fixings(f, [(k * s * 0.27, b) for k in (-1, 1) for b in y], _top(p) + tf,
                          size=min(p['fixSize'], 0.2 * s))


def _top(p):
    """Highest the panels themselves get."""
    return {'scifi': p['thickness'] + 3.6 * p['scale'] * p['vary'], 'plates': 2 * p['thickness'], 'flat': p['thickness'],
            'iron': p['waveDepth'] * 1.07 + p['thickness'] * 6.2, 'container': p['waveDepth'] + p['thickness'], 'none': 0.0}[p['style']]


def _face(p):
    """Height of the panels' outer face, which lines up with the original surface."""
    if p['style'] == 'scifi':
        return p['thickness']                              # raised ones stand proud by a set amount
    if p['style'] == 'container' and p['trim']:
        return _top(p) + 0.2 * p['trimWidth']              # set back inside its frame
    return _top(p)


def backing(sheet):
    """A plain skin behind the panels, with the window openings cut in it."""
    patch, k = sheet.patch, sheet.job.p['scale']
    f = _Frame.__new__(_Frame)
    f.u, f.v, f.su, f.sv = 0.0, 0.0, 1.0, 1.0
    rect = (patch.lo[0], patch.hi[0], patch.lo[1], patch.hi[1])
    for key in (0, 1):
        if patch.poles[key]:                               # the pole itself is under a round plate
            end = _rows(sheet, sheet.job.p['height'], 0.0, np.random.default_rng(0))[1][key]
            rect = rect[:2 + key] + (end,) + rect[3 + key:]
    sheet.plate('backing', f, rect, sheet.low, under=1.0 * k)


# ── windows ──────────────────────────────────────────────────────────────────

def _window_loop(style, w, h, detail):
    """Opening shape, half sizes w and h."""
    if style == 'porthole':
        n = (16, 32, 48)[detail]
        a = np.arange(n) * 2 * math.pi / n
        return np.column_stack([np.cos(a) * w, np.sin(a) * h])
    if style == 'viewport':
        return _cut_corners(w, h, 0.42 * min(w, h), (True,) * 4)
    if style == 'arched':
        rise = min(0.45 * 2 * w, 0.5 * h)
        n = (8, 14, 24)[detail]
        a = np.linspace(0, math.pi, n + 1)
        top = np.column_stack([np.cos(a) * w, h - rise + np.sin(a) * rise])
        return np.concatenate([[(-w, -h), (w, -h)], top])
    return np.array([(-w, -h), (w, -h), (w, h), (-w, h)], float)


def place_windows(sheet):
    """Where windows fit on this patch: frames with their opening loop."""
    job, p, patch = sheet.job, sheet.job.p, sheet.patch
    w, h = p['winWidth'] / 2, p['winHeight'] / 2
    if p['window'] == 'porthole':
        h = w
    rim = p['winFrame'] * 1.4
    mid = (patch.lo[0] + patch.hi[0]) / 2
    x, d = patch.ruler(1, mid)
    rows = p['winRows']
    room = d[-1] - 2 * rim
    if 2 * h * rows > room:
        return []
    free = room - 2 * h * rows
    gap = min(free / rows, max(p['winGap'], 2 * rim)) if rows > 1 else 0.0
    block = 2 * h * rows + gap * (rows - 1)
    base = rim + (d[-1] - 2 * rim - block) * p['winLevel'] / 100.0
    out = []
    for r in range(rows):
        v = np.interp(base + h + r * (2 * h + gap), d, x)
        ux, ud = patch.ruler(0, v)
        # only the stretch of this row that's really on the surface
        s = np.linspace(0, ud[-1], 241)
        on = np.array([sheet.inside(np.interp(q, ud, ux), v) for q in s]) if len(sheet.edges) else np.ones(241, bool)
        if not on.any():
            continue
        a, b = s[on.argmax()], s[240 - on[::-1].argmax()]
        total, step = b - a, 2 * w + max(p['winGap'], 2.5 * rim)
        wraps = bool(patch.period[0])
        most = int((total + (0 if wraps else step - 2 * w - 2 * rim)) / step + 1e-6)
        n = most if p['winFill'] else min(p['winCount'], int((total - 2 * rim) / (2 * w + 2.2 * rim)))
        for c in range(max(n, 0)):
            f = _Frame(patch, np.interp(a + total * (c + 0.5) / n, ud, ux), v)
            loop = _window_loop(p['window'], w, h, p['detail'])
            big = loop + outward(loop) * rim
            q = np.array([[f.u, f.v]]) + big / [f.su, f.sv]
            box = (q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max())
            if sheet._crossed(box, sheet.edges) or not sheet.inside(f.u, f.v):
                continue
            out.append((f, loop))
    return out


def cut_openings(sheet, windows):
    holes = []
    pu = sheet.patch.period[0]
    for f, loop in windows:
        q = np.array([[f.u, f.v]]) + loop / [f.su, f.sv]
        holes.append(loop_edges(q))
    if holes:
        e = np.concatenate(holes)
        sheet.holes = np.concatenate([e + [j * pu, 0] for j in (-1, 0, 1)]) if pu else e
        sheet.job.windows += len(windows)


def build_window(sheet, f, loop):
    job, p = sheet.job, sheet.job.p
    job.glazed += 1
    rng = job.dice(4, job.glazed)
    style, fw, bar = p['window'], p['winFrame'], p['winBar']
    w, h = np.abs(loop).max(0)
    top = _top(p)
    deep = min(-2.0 * fw - sheet.raise_by, sheet.low - 1.5 * p['scale'])
    fine = sheet.along(loop, f)
    face = top + {'viewport': 0.55, 'porthole': 0.5}.get(style, 0.3) * fw
    if style == 'viewport':                                # a thick, sloping surround
        sheet.band('frames', f, fine, [(fw * 1.25, sheet.low), (fw * 1.05, face * 0.8), (fw * 0.55, face), (0, face), (-fw * 0.6, deep * 0.4),
                                       (-fw * 0.6, deep), (0, deep)])
        corner = simplify(loop)
        mid = (corner + np.roll(corner, -1, 0)) / 2
        n = outward(loop)
        sheet.fixings(f, corner + n * fw * 0.3, face, kind='hex', size=0.36 * fw, clip=False)
        inner = fw * 0.6
        del mid
    elif style == 'porthole':
        sheet.band('frames', f, fine, [(fw * 1.2, sheet.low), (fw * 1.2, face * 0.75), (fw * 1.05, face), (-fw * 0.1, face), (-fw * 0.1, face * 1.35),
                                       (-fw * 0.5, face * 1.35), (-fw * 0.6, deep), (0, deep)])
        a = (np.arange(8) + 0.5) * math.pi / 4
        sheet.fixings(f, np.column_stack([np.cos(a), np.sin(a)]) * (w + fw * 0.5), face, kind='hex', size=0.38 * fw, clip=False)
        inner = fw * 0.55
    else:
        sheet.band('frames', f, fine, [(fw * 0.5, sheet.low), (fw * 0.5, face), (-fw * 0.5, face), (-fw * 0.5, deep), (0, deep)])
        inner = fw * 0.5
        k = p['scale']
        sheet.plate('frames', f, (-w - fw, w + fw, -h - fw * 1.1, -h - fw * 0.1), face + 1.6 * fw, bevel=0.4 * k,
                    shape=lambda _, y, H=h: 0.5 * fw * np.clip((y + H + fw * 1.1) / fw, 0, 1) - 0.5 * fw)
    hole = loop - outward(loop) * inner * 0.8
    z = deep * 0.35                                        # glazing sits back in the opening
    a, b = np.abs(hole).max(0)
    xs, ys = np.linspace(-a, a, p['panesX'] + 1), np.linspace(-b, b, p['panesY'] + 1)
    if style in ('porthole',) and p['panesX'] * p['panesY'] == 1:
        xs, ys = np.array([-a, a]), np.array([-b, b])
    sash = None
    if style in ('factory', 'arched') and p['panesX'] > 2 and p['panesY'] > 2 and rng.random() < p['winOpen']:
        i = max((p['panesX'] - 2) // 2, 1)
        j = max(p['panesY'] // 2 - 1, 0)
        sash = (i, p['panesX'] - i if p['panesX'] - i > i else i + 1, j, j + 2)
    for x in xs[1:-1]:
        _bar(sheet, f, hole, (x - bar / 2, x + bar / 2, -b, b), z, bar, sash, xs, ys, 0)
    for y in ys[1:-1]:
        _bar(sheet, f, hole, (-a, a, y - bar / 2, y + bar / 2), z * 1.02, bar * 0.96, sash, xs, ys, 1)
    swing = None
    if sash:
        # hung at its middle: the bottom comes out and the top goes in
        x0, x1, y0, y1 = xs[sash[0]], xs[sash[1]], ys[sash[2]], ys[sash[3]]
        swing = _Wear(tilt=(0.0, -math.tan(math.radians(rng.uniform(12, 32)))), at=((x0 + x1) / 2, (y0 + y1) / 2))
        o = bar * 0.45
        loop2 = np.array([(x0 + o, y0 + o), (x1 - o, y0 + o), (x1 - o, y1 - o), (x0 + o, y1 - o)])
        sheet.band('frames', f, sheet.along(loop2, f), [(0, z - bar), (0, z), (-bar, z), (-bar, z - bar)], swing)
        for x in xs[sash[0] + 1:sash[1]]:
            sheet.plate('frames', f, (x - bar / 2, x + bar / 2, y0 + bar, y1 - bar), z, under=bar, clip=False, wear=swing)
        for y in ys[sash[2] + 1:sash[3]]:
            sheet.plate('frames', f, (x0 + bar, x1 - bar, y - bar / 2, y + bar / 2), z * 1.02, under=bar * 0.96, clip=False, wear=swing)
    if not p['winGlass']:
        return
    thick = 0.4 * p['scale']
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            rng = job.dice(5, job.glazed, i, j)
            r = rng.random(3)
            if r[0] < p['winBroken'] * 0.35:
                continue                                   # gone altogether
            o = bar * 0.3
            q = (xs[i] + o, xs[i + 1] - o, ys[j] + o, ys[j + 1] - o)
            swung = swing if sash and sash[0] <= i < sash[1] and sash[2] <= j < sash[3] else None
            level = z - bar * 0.45
            holes = None
            if r[0] < p['winBroken']:
                m = 11
                ang = (np.arange(m) + rng.uniform(-0.3, 0.3, m)) * 2 * math.pi / m
                cx, cy = (q[0] + q[1]) / 2, (q[2] + q[3]) / 2
                star = np.column_stack([np.cos(ang) * (q[1] - q[0]), np.sin(ang) * (q[3] - q[2])]) * rng.uniform(0.16, 0.46, m)[:, None]
                holes = loop_edges(star + [cx + (r[1] - 0.5) * 0.08 * (q[1] - q[0]), cy + (r[2] - 0.5) * 0.08 * (q[3] - q[2])])
            edge = i in (0, len(xs) - 2) or j in (0, len(ys) - 2)
            shaped = hole if style != 'factory' and edge else None
            sheet.plate('glass', f, q, level, under=thick, clip=False, loop=shaped, holes=holes, wear=swung)


def _bar(sheet, f, hole, rect, z, thick, sash, xs, ys, axis):
    """One glazing bar, broken where an opening sash interrupts it."""
    spans = [rect]
    if sash:
        box = (xs[sash[0]], xs[sash[1]], ys[sash[2]], ys[sash[3]])
        m = (rect[axis * 2] + rect[axis * 2 + 1]) / 2
        e = 1e-6
        if box[axis * 2] + e < m < box[axis * 2 + 1] - e:
            o = 2 - axis * 2                               # the long way
            first, second = list(rect), list(rect)
            first[o + 1], second[o] = box[o], box[o + 1]
            spans = [tuple(first), tuple(second)]
    for q in spans:
        sheet.plate('frames', f, q, z, under=thick, clip=False, loop=hole)


def sawtooth(job, patch):
    """Factory roof: upright glazing facing one way, sheeted slopes behind."""
    p = job.p
    sheet = _Sheet(job, patch)
    depth, tall = p['winWidth'], p['winHeight']
    n = max(int(round(patch.size[1] / depth)), 1)
    v = np.linspace(patch.lo[1], patch.hi[1], n + 1)
    out, made = [], 0
    for a, b in zip(v[:-1], v[1:]):
        # the widest stretch that's on the roof all the way back
        cut = region((patch.lo[0], patch.hi[0], a, b), sheet.edges, None)
        if cut is None:
            continue
        pts, faces = cut
        good = [(pts[g][:, 0].min(), pts[g][:, 0].max()) for g in faces
                if pts[g][:, 1].max() - pts[g][:, 1].min() > 0.999 * (b - a) and
                all(np.ptp(pts[g][np.abs(pts[g][:, 0] - x) < 1e-6, 1]) > 0.999 * (b - a)
                    for x in (pts[g][:, 0].min(), pts[g][:, 0].max()))]
        runs = []
        for x0, x1 in sorted(good):
            if runs and x0 - runs[-1][1] < 1e-5 * patch.size[0]:
                runs[-1][1] = x1
            else:
                runs.append([x0, x1])
        for x0, x1 in runs:
            if x1 - x0 < 2 * p['winFrame']:
                continue
            c = patch.lift([[x0, a, 0], [x1, a, 0], [x0, b, 0], [x1, b, 0], [x0, a, tall], [x1, a, tall]])
            glass = rectangle(c[0], c[1], c[5], c[4])
            slope = rectangle(c[4], c[5], c[3], c[2])
            ends = [(c[2], c[0], c[4]), (c[1], c[3], c[5])]
            made += 1
            out.append((glass, slope, ends))
    if not made:
        raise PanelGenError('No room for a sawtooth there. Try less depth, or a bigger roof.')
    sheets = []
    for glass, slope, ends in out:
        s = _Sheet(job, glass)
        q = dict(p, window='factory', winGap=0.0)
        wide = glass.size[0]
        bays = max(int(round(wide / (2.2 * tall))), 1)
        was, job.p = job.p, q
        for k in range(bays):
            f = _Frame(glass, glass.lo[0] + wide * (k + 0.5) / bays, (glass.lo[1] + glass.hi[1]) / 2)
            m = p['winFrame']
            loop = _window_loop('factory', wide / bays / 2 - m * 0.75, glass.size[1] / 2 - m * 1.2, p['detail'])
            build_window(s, f, loop)
            job.windows += 1
        job.p = was
        sheets.append(s)
        s = _Sheet(job, slope)
        (PANELS.get(p['style']) or panels_flat)(s)
        backing(s)
        sheets.append(s)
        for tri in ends:                                   # close the triangles at each end
            t = np.array(tri)
            face = Surface(t, [[0, 1, 2]], [0], [3], [0, 1, 2])
            s = _Sheet(job, split(face)[0])
            (PANELS.get(p['style']) or panels_flat)(s)
            backing(s)
            sheets.append(s)
    return sheets


# ── trims along the corners ──────────────────────────────────────────────────

def _corner_runs(patches, sheets):
    """Every corner between two patches, and every open edge, as runs of points.

    Each run: (points, normal on one side, normal on the other, closed, open edge)
    """
    owner = {}
    for k, patch in enumerate(patches):
        for e, (a, b) in enumerate(patch.edge_ids.tolist()):
            owner[(a, b)] = (k, e)
    groups, done = {}, set()
    for (a, b), (k, e) in owner.items():
        if (a, b) in done:
            continue
        other = owner.get((b, a))
        done.add((a, b))
        if other:
            done.add((b, a))
            j = other[0]
            if j == k:
                continue
            # the rounder side sets the curve
            if patches[j].turn.sum() > patches[k].turn.sum():
                groups.setdefault((j, k), []).append((b, a, other[1], e))
            else:
                groups.setdefault((k, j), []).append((a, b, e, other[1]))
        else:
            groups.setdefault((k, -1), []).append((a, b, e, None))
    runs = []
    for (k, j), edges in groups.items():
        after = {e[0]: e for e in edges}
        ends = {e[1] for e in edges}
        while after:
            start = next((a for a in after if a not in ends), next(iter(after)))
            chain = [after.pop(start)]
            while chain[-1][1] in after:
                chain.append(after.pop(chain[-1][1]))
            closed = chain[-1][1] == chain[0][0]
            patch = patches[k]
            pts, na, nb = [], [], []
            for a, b, e, m in chain:
                uv = patch.edge_uv[e]
                d = np.abs(uv[1] - uv[0])
                n = int(np.clip(math.ceil((d / sheets[k].step).max() - 1e-6), 1, 40))
                w = np.linspace(0, 1, n, endpoint=False)[:, None]
                if (a, b) == chain[-1][:2] and not closed:
                    w = np.append(w, [[1.0]], 0)
                q = uv[0] + (uv[1] - uv[0]) * w
                p, nrm = patch.lift(np.column_stack([q, np.zeros(len(q))]), normals=True)
                pts.append(p)
                na.append(nrm)
                if m is None:
                    nb.append(np.full((len(q), 3), np.nan))
                else:
                    o = patches[j]
                    t, c = o.edge_tri[m], o.edge_corner[m]
                    nb.append(o.vnormal[t, (c + 1) % 3] * (1 - w) + o.vnormal[t, c] * w)
            pts, na, nb = np.concatenate(pts), np.concatenate(na), np.concatenate(nb)
            d = np.diff(np.concatenate([pts, pts[:1]]) if closed else pts, axis=0)
            keep = np.linalg.norm(d, axis=1) > 1e-6
            if not closed:
                keep = np.append(keep, True)
            pts, na, nb = pts[keep], na[keep], nb[keep]
            if len(pts) < 2:
                continue
            # break it where it turns a sharp corner
            t = unit(np.diff(np.concatenate([pts, pts[:1]]) if closed else pts, axis=0))
            turn = (t * np.roll(t, 1, 0)).sum(1) if closed else np.append((t[1:] * t[:-1]).sum(1), 1.0)
            if j < 0:                                  # an open edge turns corners in one piece
                turn = np.where(turn > -0.6, 1.0, turn)
            elif patches[k].kind == patches[j].kind == 'chart' and (na * nb).sum(1).mean() > 0.75 and \
                    np.degrees(np.arccos(np.clip(turn, -1, 1))).mean() > 14:
                continue                           # a join on a lumpy shape, not a real corner
            sharp = np.flatnonzero(turn < 0.8) if closed else np.flatnonzero(turn[:-1] < 0.8) + 1
            if closed and len(sharp):
                r = sharp[0]
                pts, na, nb = (np.concatenate([x[r:], x[:r + 1]]) for x in (pts, na, nb))
                sharp = np.append(sharp - r, len(pts) - 1)[1:]
                closed = False
            if not len(sharp):
                runs.append((pts, na, nb, closed, j < 0))
                continue
            cut = [0] + [int(s) for s in sharp] + [len(pts) - 1]
            for a, b in zip(cut[:-1], cut[1:]):
                if b > a:
                    runs.append((pts[a:b + 1], na[a:b + 1], nb[a:b + 1], False, j < 0))
    return runs


def trims(job, patches, sheets):
    """Angle iron, ridge caps or a box frame along every corner."""
    p, bucket, spots = job.p, _Bucket(), []
    w, style = p['trimWidth'], p['style']
    top = max(_top(p) + max(s.raise_by for s in sheets), 0.0)
    under = min(min(s.low + s.raise_by for s in sheets), 0.0) if not job.keep else 0.0
    thick = {'iron': 0.12, 'container': 0.12 if not job.keep else 0.45, 'scifi': 0.3 if job.keep else 0.15}.get(style, 0.14) * w
    runs = _corner_runs(patches, sheets)
    corners = {}
    for r, (pts, na, nb, closed, loose) in enumerate(runs):
        m = len(pts)
        ahead = np.roll(pts, -1, 0) - pts
        back = pts - np.roll(pts, 1, 0)
        if not closed:
            ahead[-1], back[0] = back[-1], ahead[0]
        t = unit(unit(ahead) + unit(back))
        # into the first patch, longer on a corner so both sides come out the same width
        s1, s2 = unit(np.cross(na, unit(back))), unit(np.cross(na, unit(ahead)))
        ta = (s1 + s2) / np.maximum(1 + (s1 * s2).sum(1), 0.3)[:, None]
        if loose:
            nb = -ta
            tb = -na
        else:
            nb = unit(nb)
            tb = unit(np.cross(t, nb))
        seen = (na * nb).sum(1)
        length = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
        if length < 0.5 * w or seen.mean() < -0.8:
            continue
        inner = (ta * nb).sum(1).mean() > 0.05             # an inside corner
        ho = top + thick * (1 + 0.05 * (r % 5))            # never quite level with the next one
        wide = w * (1 - 0.012 * (r % 4))
        near = min(wide, 0.45 * job.reach)
        other = near if not loose else 0.0
        mid = lambda d: (na + nb) * (d / np.maximum(1 + seen, 0.3))[:, None]
        low = under - 0.02 * w
        if not loose:                                      # deeper than it's wide, its ends would poke out
            low = max(low, -0.7 * near)
        if loose:
            lipped = min(near, max(ho, 0.3 * w))
            sec = [pts + ta * near + na * low, pts + ta * near + na * ho, pts + na * ho + nb * thick, pts + nb * thick - na * lipped,
                   pts - na * lipped, pts + na * low]
        elif style == 'scifi' and not inner:               # a chamfered corner
            c = min(0.45 * near, 2 * thick + top)
            a1 = pts + mid(ho)
            sec = [pts + ta * near + na * low, pts + ta * near * 0.92 + na * ho, a1 + ta * c, a1 + tb * c,
                   pts + tb * other * 0.92 + nb * ho, pts + tb * other + nb * low, pts + mid(low)]
        else:
            sec = [pts + ta * near + na * low, pts + ta * near + na * ho, pts + mid(ho), pts + tb * other + nb * ho,
                   pts + tb * other + nb * low, pts + mid(low)]
        sec = np.stack(sec)                                # (points round, along, 3)
        k = len(sec)
        v = sec.reshape(-1, 3)
        along = np.concatenate([[0], np.cumsum(np.linalg.norm(ahead, axis=1))])[:m + closed]
        ring = np.concatenate([sec, sec[:1]])[:, m // 2]
        across = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1))])
        tex = np.stack([np.tile(along, k + 1), np.repeat(across, len(along))], 1)
        i, j = np.arange(k)[:, None], np.arange(m - (not closed))[None]
        q = lambda a, b: (a % k) * m + b % m
        g = lambda a, b: a * len(along) + b
        conn = np.stack(np.broadcast_arrays(q(i, j), q(i, j + 1), q(i + 1, j + 1), q(i + 1, j)), -1)
        tc = np.stack(np.broadcast_arrays(g(i, j), g(i, j + 1), g(i + 1, j + 1), g(i + 1, j)), -1)
        counts = np.full(conn[..., 0].size, 4)
        conn, tc = conn.reshape(-1), tc.reshape(-1)
        if not closed:                                     # cap both ends
            a, b = np.arange(k) * m, (np.arange(k) * m + m - 1)[::-1]
            ends = np.concatenate([a, b])
            e = len(tex)
            flat = np.column_stack([across[:-1] * 0, across[:-1]])
            local = sec[:, 0] - sec[:, 0].mean(0)
            flat = np.column_stack([local @ ta[0], local @ na[0]])
            size = np.ptp(flat, axis=0).max() * 1.1
            tex = np.concatenate([tex, flat + [-size, 0], flat[::-1] * [-1, 1] + [along[-1] + size, 0]])
            conn, tc = np.concatenate([conn, ends]), np.concatenate([tc, np.arange(2 * k) + e])
            counts = np.concatenate([counts, [k, k]])
        # wind it to face out: compare with the first normal
        f = v[conn[4:8]]
        if np.cross(f[1] - f[0], f[2] - f[0]) @ (na[0] + 0.3 * nb[0]) < 0:
            s = np.cumsum(counts) - counts
            order = np.concatenate([np.arange(a, a + c)[::-1] for a, c in zip(s, counts)])
            conn, tc = conn[order], tc[order]
        bucket.add(v, tex / (100.0 * p['scale']), counts, conn, tc)
        if p['fixing'] != 'none' and style != 'container':
            for n_, t_, on in ((na, ta, True), (nb, tb, not loose)):
                if not on:
                    continue
                line = pts + t_ * near * 0.6 + n_ * ho
                d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
                e = min(0.8 * w, 0.4 * d[-1]) if not closed else 0.0
                s = _spread(e, d[-1] - e, p['fixSpacing'])
                at = lambda x: np.column_stack([np.interp(s, d, x[:, c]) for c in range(3)])
                spots.append((at(line), unit(at(n_)), unit(at(t) + 1e-6), np.full(len(s), min(p['fixSize'], 0.3 * near) / 2)))
        if not closed:
            for end, d in ((0, t[0]), (-1, -t[-1])):
                corners.setdefault(tuple(np.round(pts[end], 2)), []).append((pts[end], d, ho))
    if style == 'container':
        _castings(bucket, corners, w, p)
    return bucket, spots


def _castings(bucket, corners, w, p):
    """The solid blocks at a container's corners, with their lifting holes."""
    for ends in corners.values():
        if len(ends) != 3:
            continue
        at = ends[0][0]
        d = np.array([e[1] for e in ends])
        if abs(np.linalg.det(d)) < 0.6:
            continue
        if np.linalg.det(d) < 0:
            d = d[[0, 2, 1]]
        lo, hi = -(max(e[2] for e in ends) + 0.08 * w), 1.35 * w
        c = np.array([(x, y, z) for z in (lo, hi) for y in (lo, hi) for x in (lo, hi)])
        faces = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]])
        s = hi - lo
        tex = np.concatenate([np.array([(0, 0), (s, 0), (s, s), (0, s)]) + [k * s * 1.05, 0] for k in range(6)])
        bucket.add(at + c @ d, tex / (100.0 * p['scale']), np.full(6, 4), faces.reshape(-1), np.arange(24))
        for axis in range(3):                              # an oval slot on each outside face
            n = 12
            a = np.arange(n) * 2 * math.pi / n
            mid = (lo + hi) / 2
            q = np.zeros((2 * n, 3))
            o1, o2 = (axis + 1) % 3, (axis + 2) % 3
            for r, size in enumerate((0.30, 0.22)):
                q[r * n:(r + 1) * n, axis] = lo - 0.05 * w * (1 - r) - 0.002 * w
                q[r * n:(r + 1) * n, o1] = mid + np.cos(a) * size * s
                q[r * n:(r + 1) * n, o2] = mid + np.sin(a) * size * 0.62 * s
            i = np.arange(n)
            j = (i + 1) % n
            q = np.concatenate([q, q[:n] + np.eye(3)[axis] * 0.06 * w])
            ring = np.concatenate([np.stack([i, i + n, j + n, j], 1), np.stack([i, j, j + 2 * n, i + 2 * n], 1)]).reshape(-1)
            t = np.column_stack([q[:, o1], q[:, o2]])
            t[2 * n:] = mid + (t[2 * n:] - mid) * 1.2
            bucket.add(at + q @ d, t / (100.0 * p['scale']), np.full(2 * n, 4), ring)


# ── putting it together ──────────────────────────────────────────────────────

PANELS = {'flat': panels_flat, 'scifi': panels_scifi, 'plates': panels_plates, 'iron': panels_iron,
          'container': panels_container}


def suggested_scale(surface, params):
    """1 for anything building sized; smaller for props, so they get a few panels."""
    size = math.sqrt(surface.area.sum())
    need = 2.5 * math.sqrt(params['width'] * params['height'])
    if size > need:
        return 1.0
    return float('%.2g' % max(size / need, 0.001))


def build(params, surface):
    """Returns ({part: Mesh}, info)."""
    if params['flip']:
        surface = surface.flipped()
    patches = split(surface, params['cornerAngle'])
    windowed = params['window'] != 'none'
    keep = params['original'] == 'keep'
    job = _Job(params, keep)
    p = job.p
    biggest = max(q.area for q in patches)
    small = max(0.05 * min(p['width'], p['height']), 0.5 * p['scale'])
    used, skipped = [], 0
    for q in patches:
        if q.area < 1e-5 * biggest or q.size.min() < small:
            skipped += 1
        else:
            used.append(q)
    if not used:
        raise PanelGenError('The surface is too small for panels this size. Lower Scale.')
    job.reach = min(q.size.min() for q in used)
    if p['turn']:
        used = [turned(q) for q in used]

    # sides that meet at an inside corner stop short of each other
    owner = {}
    for k, q in enumerate(used):
        for e, ids in enumerate(q.edge_ids.tolist()):
            owner[tuple(ids)] = (k, e)
    sheets = []
    deep = _top(p) + (job.room if keep else -_face(p))
    for k, q in enumerate(used):
        shrink = np.zeros(len(q.edge_uv))
        for e, (a, b) in enumerate(q.edge_ids.tolist()):
            other = owner.get((b, a))
            if other and other[0] != k:
                o = used[other[0]]
                if not keep:
                    q.meet(e, o.vnormal[o.edge_tri[other[1]], o.edge_corner[other[1]]])
                t = unit(surface.verts[b] - surface.verts[a])
                into = np.cross(q.vnormal[q.edge_tri[e], q.edge_corner[e]], t)
                if into @ o.vnormal[o.edge_tri[other[1]], o.edge_corner[other[1]]] > 0.3:
                    shrink[e] = deep
        shrink = np.minimum(shrink, 0.3 * q.size.min())
        sheets.append(_Sheet(job, q, shrink))

    roof = None
    if p['window'] == 'sawtooth':
        flat = [k for k, q in enumerate(used) if q.flat and (q.mean[1] > 0.7 or len(used) == 1)]
        if not flat:
            raise PanelGenError('Sawtooth roof lights need a flat roof. Select the faces on top.')
        roof = max(flat, key=lambda k: used[k].area)
    elif windowed:
        upright = [k for k, q in enumerate(used) if q.up > 0.35 or len(used) == 1 or q.kind in ('grid', 'round')]
        for k in upright:
            sheets[k].windows = place_windows(sheets[k])
            cut_openings(sheets[k], sheets[k].windows)
        if not job.windows:
            raise PanelGenError('No windows that size fit there. Make them smaller, or lower Scale.')
    door = None
    if p['doors'] and p['style'] == 'container':
        flat = [k for k, q in enumerate(used) if q.flat and q.up > 0.9]
        if flat:
            door = min(flat, key=lambda k: (round(used[k].area, 1), k))

    if p['uvMode'] not in UV_MODES:
        raise PanelGenError('Unknown UV mode: %s' % p['uvMode'])
    groups = []
    for k, sheet in enumerate(sheets):
        if k == roof:
            groups += sawtooth(job, sheet.patch)
            continue
        if k == door:
            container_doors(sheet)
        elif p['style'] != 'none':
            PANELS[p['style']](sheet)
            pole_caps(sheet)
            if p['ribs']:
                ribs(sheet)
        if not keep:
            backing(sheet)
        for f, loop in getattr(sheet, 'windows', []):
            build_window(sheet, f, loop)
        groups.append(sheet)
    finish_scifi(job)

    parts = {}
    for sheet in groups:
        for name, bucket in sheet.parts.items():
            parts.setdefault(name, []).append(bucket.mesh(sheet.patch.lift))
    if p['trim'] and p['style'] != 'none':
        bucket, spots = trims(job, used, sheets)
        if bucket.p:
            parts.setdefault('trim', []).append(bucket.mesh())
        if spots:
            parts.setdefault('fixings', []).append(_loose_fixings(p['fixing'], spots, job))
            job.fixed += sum(len(s[0]) for s in spots)
    for kind in FIXINGS:
        m = fixing_mesh(groups, kind, job) if kind != 'none' else None
        if m:
            parts.setdefault('fixings', []).append(m)
    if not parts:
        raise PanelGenError('Nothing fitted there. Try a lower Scale, or smaller panels.')
    out = {k: join(v) for k, v in parts.items()}
    if params['uvMode'] == 'unique':
        out = {k: pack_uvs(m) for k, m in out.items()}
    elif params['uvMode'] == 'spread':                     # one layout for the lot, so parts can be combined
        tex = pack_uvs(join(list(out.values())), fill=False).uvs
        at = 0
        for m in out.values():
            m.uvs, at = tex[at:at + len(m.uvs)], at + len(m.uvs)
    info = dict(panels=job.panels, vents=job.vents, windows=job.windows, fixings=job.fixed, skipped=skipped, patches=len(used),
                faces=sum(m.faces for m in out.values()), keep=keep,
                lumpy=sum(q.kind == 'chart' for q in used))
    return out, info


def _loose_fixings(kind, spots, job):
    """Bolts placed straight in 3D, along the trims."""
    v, counts, conn, tex = fixing_shape(kind, job.p['detail'])
    p, n, x, r = (np.concatenate([s[k] for s in spots]) for k in range(4))
    x = unit(x - (x * n).sum(1)[:, None] * n)
    y = np.cross(n, x)
    k = len(p)
    verts = p[:, None] + r[:, None, None] * (v[None, :, :1] * x[:, None] + v[None, :, 1:2] * y[:, None] +
                                             v[None, :, 2:] * n[:, None])
    c = (conn[None] + np.arange(k)[:, None] * len(v)).reshape(-1)
    at = np.column_stack([np.arange(k) % 100, np.arange(k) // 100]) * 0.1
    t = (at[:, None] + tex[None] * r[:, None, None] / (100.0 * job.p['scale'])).reshape(-1, 2)
    return Mesh(verts.reshape(-1, 3), np.tile(counts, k), c, t, c, np.repeat(np.arange(k), len(counts)))
