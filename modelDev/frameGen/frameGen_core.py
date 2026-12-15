"""frameGen_core -- works out a building's frame from its low-poly shell.

Plain numpy, no Maya. build(params, surface, roles, doors) gives {part: Mesh}.

The shell's faces are sorted into roof, walls and floor. The building is then
sliced across its length at every bay: where a slice cuts the walls becomes
posts, where it cuts the roof becomes rafters or a truss. Purlins, girts, end
posts, bracing and door frames follow from the flat pieces of roof and wall.

Directions: A runs along the building, B across it, U is up. Sizes come from
common building practice so it looks right. It is not engineering.
"""
import math

import numpy as np

from modelKit_beams import (Kit, UP, c_section, i_section, l_section, merge, ray, rect_section, round_section,
                            slice_tris, spread, subtract)
from panelGen_core import UV_MODES
from panelGen_surface import PanelGenError, components, cross2, unit


class FrameGenError(PanelGenError):
    """Something to tell the user, in plain words."""


ROLES = ('roof', 'wall', 'floor', 'skip')
STYLES = {
    'steel': dict(label='Steel I-beams', bay=600, purlinGap=150, girtGap=150, postGap=500, roofType='rafter', brace='ends', fixing='hex'),
    'iron': dict(label='Riveted lattice iron', bay=450, purlinGap=140, girtGap=170, postGap=450, roofType='truss', brace='ends', fixing='rivet'),
    'timber': dict(label='Timber posts and trusses', bay=360, purlinGap=90, girtGap=110, postGap=360, roofType='truss', brace='ends', fixing='hex'),
    'box': dict(label='Welded box steel, sci-fi', bay=600, purlinGap=180, girtGap=200, postGap=600, roofType='rafter', brace='all', fixing='hex'),
}
STYLE_ORDER = ['steel', 'iron', 'timber', 'box']
STYLE_KEYS = ('bay', 'purlinGap', 'girtGap', 'postGap', 'roofType', 'brace', 'fixing')
ROOFS = {'rafter': 'Rafters', 'truss': 'Trusses'}
BRACES = {'none': 'None', 'ends': 'End bays', 'all': 'Every bay'}
SEEN = {'inside': 'Inside: frame within the walls', 'outside': 'Outside: frame stands outside the walls',
        'both': 'Both: frame shows through the walls'}
WINDOWS = {'none': 'None', 'sides': 'Along the sides', 'all': 'All round'}
FIXINGS = {'none': 'None', 'hex': 'Hex bolts', 'rivet': 'Rivets'}

DEFAULTS = dict(
    {k: STYLES['steel'][k] for k in STYLE_KEYS}, style='steel', scale=1.0, heft=1.0, middle=0, seen='inside', clear=4.0,
    turn=False, frames=True, purlins=True, girts=True, posts=True, doorFrames=True, footings=True, plates=True,
    window='none', winPer=1, winWidth=180.0, winHeight=120.0, winSill=120.0, winGlass=True,
    wear=0.0, messy=0.0, missing=0.0, seed=1, detail=1, uvMode='spread', shell='hide', separate=False)

MAX_FRAMES = 200
MAX_MEMBERS = 20000


def style_settings(style):
    return {k: STYLES[style][k] for k in STYLE_KEYS}


# ── reading the shell ────────────────────────────────────────────────────────

class Shell(object):
    """The building's faces, which way they face, and what each one is."""

    def __init__(self, surface, roles, k):
        self.k = k
        self.v, self.t, self.tf = surface.verts, surface.tris, surface.tri_face
        self.tri = self.v[self.t]
        n = np.cross(self.tri[:, 1] - self.tri[:, 0], self.tri[:, 2] - self.tri[:, 0]) / 2
        nf = len(surface.counts)
        vec = np.zeros((nf, 3))
        np.add.at(vec, self.tf, n)
        self.area = np.linalg.norm(vec, axis=1)
        self.n = unit(vec)
        mid, w = np.zeros((nf, 3)), np.zeros(nf)
        a = np.linalg.norm(n, axis=1)
        np.add.at(mid, self.tf, self.tri.mean(1) * a[:, None])
        np.add.at(w, self.tf, a)
        self.mid = mid / np.maximum(w, 1e-12)[:, None]
        self.lo, self.hi = self.v[self.t].reshape(-1, 3).min(0), self.v[self.t].reshape(-1, 3).max(0)
        self.tall = self.hi[1] - self.lo[1]
        if self.tall < 1e-6:
            raise FrameGenError('That is flat. Select a whole building, with walls and a roof.')
        self._sort(roles or {})
        self._regions(surface)

    def _sort(self, given):
        """Roof, wall or floor for every face, unless it has been said already."""
        nf, up = len(self.n), self.n[:, 1]
        high = self.mid[:, 1] > self.lo[1] + 0.25 * self.tall
        if (self.area * up)[high].sum() < 0:               # inside out
            self.n, up = -self.n, -up
        self.role = np.full(nf, 'wall', object)
        for f in range(nf):
            low = self.mid[f, 1] < self.lo[1] + 0.12 * self.tall
            if abs(up[f]) > 0.2:
                self.role[f] = 'floor' if low else 'roof' if up[f] > 0 else 'skip'
        self.skin = np.zeros(nf)
        for f in range(nf):
            if self.role[f] not in ('wall', 'roof') or self.area[f] <= 0:
                continue
            at = self._inside_point(f)
            away, _ = ray(at, self.n[f], self.tri)
            back, hit = ray(at, -self.n[f], self.tri)
            if self.role[f] == 'wall' and len(away) % 2 and not len(back) % 2:
                self.n[f] = -self.n[f]                     # this one was inside out
                away, (back, hit) = back, ray(at, -self.n[f], self.tri)
            # walls with a thickness: work from the outside face, and allow for it
            if len(back) and back[0] < 60 * self.k:
                other = self.n[self.tf[hit[0]]]
                if abs(other @ self.n[f]) > 0.9:
                    if len(away) and self.role[f] == 'wall' and (other @ self.n[f]) < 0:
                        self.role[f] = 'skip'
                    else:
                        self.skin[f] = back[0]
        for f, role in given.items():
            if 0 <= int(f) < nf and role in ROLES:
                self.role[int(f)] = role
                if role == 'roof' and self.n[int(f), 1] < 0:
                    self.n[int(f)] = -self.n[int(f)]

    def _inside_point(self, f):
        """Somewhere on a face for certain: the middle of its biggest triangle."""
        t = np.flatnonzero(self.tf == f)
        a = np.linalg.norm(np.cross(self.tri[t, 1] - self.tri[t, 0], self.tri[t, 2] - self.tri[t, 0]), axis=1)
        return self.tri[t[np.argmax(a)]].mean(0)

    def _regions(self, surface):
        """Join neighbouring faces that are flat together."""
        owner, pairs = {}, []
        at = 0
        for f, c in enumerate(surface.counts):
            ids = surface.conn[at:at + c].tolist()
            at += c
            for a, b in zip(ids, ids[1:] + ids[:1]):
                owner.setdefault((min(a, b), max(a, b)), []).append(f)
        self.edges = owner
        for fs in owner.values():
            for f, g in zip(fs, fs[1:]):
                if self.role[f] == self.role[g] and self.n[f] @ self.n[g] > 0.996:
                    pairs.append((f, g))
        pairs = np.array(pairs, int).reshape(-1, 2)
        self.region_of = components(len(self.n), pairs[:, 0], pairs[:, 1])
        self.regions = []
        for r in range(self.region_of.max() + 1):
            faces = np.flatnonzero(self.region_of == r)
            self.regions.append(Region(self, r, faces))


class Region(object):
    """One flat piece of roof, wall or floor."""

    def __init__(self, shell, index, faces):
        self.index, self.role = index, shell.role[faces[0]]
        a = shell.area[faces]
        self.area = a.sum()
        self.n = unit((shell.n[faces] * a[:, None]).sum(0) + 1e-12)
        self.at = (shell.mid[faces] * a[:, None]).sum(0) / max(self.area, 1e-12)
        self.skin = float(shell.skin[faces].max())
        self.tri = shell.tri[np.isin(shell.tf, faces)]
        self.pts = self.tri.reshape(-1, 3)

    def frame(self, along=None):
        """Level direction in this plane, and the way up it."""
        h = np.cross(UP, self.n)
        if np.linalg.norm(h) < 0.02:
            h = np.array([1.0, 0, 0]) if along is None else along
            h = h - (h @ self.n) * self.n
        h = unit(h)
        return h, np.cross(self.n, h)

    def line(self, across, value, along, gap=0.0):
        """Where the line across=value runs through it, as lengths in along."""
        _, s = slice_tris(self.tri, across, value)
        return merge([tuple(sorted(q @ along)) for q in s], gap)


def roles_of(surface, given=None, scale=1.0):
    """What each face would be taken for."""
    return Shell(surface, given, scale).role.tolist()


def suggested_scale(surface):
    """1 for a real-size building. Otherwise what its units seem to be."""
    size = np.ptp(surface.verts[np.unique(surface.tris)], axis=0)
    size = max(size[0], size[2])
    if 400 <= size <= 30000:
        return 1.0
    if 4 <= size <= 150:
        return 0.01                                        # modelled in metres
    return float('%.2g' % (size / 2000.0))


# ── the frame ────────────────────────────────────────────────────────────────

class _Line(object):
    """A line in a slice (across, up), and the way out from it."""

    def __init__(self, p, d, n):
        self.p, self.d, self.n = np.asarray(p, float), unit(np.asarray(d, float)), np.asarray(n, float)

    def moved(self, by):
        return _Line(self.p - self.n * by, self.d, self.n)

    def meet(self, other):
        den = cross2(self.d, other.d)
        if abs(den) < 1e-4:
            return None
        return self.p + self.d * cross2(other.p - self.p, other.d) / den

    def height(self, t):
        return self.p[1] + (t - self.p[0]) * self.d[1] / self.d[0] if abs(self.d[0]) > 1e-6 else self.p[1]


class _Chain(object):
    """One stretch of roof across a slice, post to post."""


class _Frame(object):
    def __init__(self, s, at):
        self.s, self.at, self.chains = s, at, []           # where it stands, and where it was sliced

    def under(self, t, default):
        """How high something standing at t can go before it meets the roof beams."""
        got = [c.low(t) for c in self.chains if c.nodes[0][0] - 1 <= t <= c.nodes[-1][0] + 1]
        return min(got) if got else default


class _Build(object):

    def __init__(self, params, surface, roles, doors):
        self.p, self.k = params, params['scale']
        k = self.k
        self.kit = Kit(k, params['detail'], params['seed'])
        self.shell = Shell(surface, roles, k)
        rs = [r for r in self.shell.regions if r.area > (10 * k) ** 2]
        self.roof = [r for r in rs if r.role == 'roof']
        self.walls = [r for r in rs if r.role == 'wall']
        self.floor = [r for r in rs if r.role == 'floor']
        if not self.roof and not self.walls:
            raise FrameGenError('There are no walls or roof there. Select the whole building.')
        self._axis()
        self._sizes()
        self.doors, self.skylights, self.made, self.girt_at, self.held = [], [], [], {}, {}
        for cloud in doors:
            self._door(np.asarray(cloud, float))
        self._join_doors()
        self.lost = 0

    def _axis(self):
        """Along the ridge: at right angles to the way the roof slopes."""
        m = np.zeros((2, 2))
        for r in self.roof:
            h = r.n[[0, 2]]
            m += r.area * np.outer(h, h)
        value, vec = np.linalg.eigh(m)
        total = sum(r.area for r in self.roof) or 1.0
        if value[1] > 0.002 * total and value[1] > 1.3 * value[0]:
            a = np.array([-vec[1, 1], 0, vec[0, 1]])
        else:                                              # flat roof, or four equal slopes: the long way
            pts = np.concatenate([r.pts for r in self.walls or self.roof])[:, [0, 2]]
            best = None
            for r in self.walls or self.roof:
                h = r.frame()[0][[0, 2]]
                if np.linalg.norm(h) < 0.5:
                    continue
                h = unit(h)
                size = np.ptp(pts @ h), np.ptp(pts @ np.array([-h[1], h[0]]))
                if best is None or size[0] / size[1] > best[0] + 1e-6:
                    best = size[0] / size[1], h
            h = best[1] if best else np.array([1.0, 0])
            a = np.array([h[0], 0, h[1]])
        if a[np.argmax(np.abs(a))] < 0:
            a = -a
        self.A, self.B = unit(a), unit(np.cross(UP, a))
        if self.p['turn']:
            self.A, self.B = self.B, -self.A

    def _sizes(self):
        p, k = self.p, self.k
        pts = np.concatenate([r.pts for r in self.walls or self.roof])
        self.s0, self.s1 = (pts @ self.A).min(), (pts @ self.A).max()
        self.t0, self.t1 = (pts @ self.B).min(), (pts @ self.B).max()
        self.base = min(r.pts[:, 1].max() for r in self.floor) if self.floor else self.shell.lo[1]
        span = (self.t1 - self.t0) / (p['middle'] + 1) / k
        heft, style, truss = p['heft'], p['style'], p['roofType'] == 'truss'
        if style == 'timber':
            post = np.clip(span / 45, 14, 34) * heft
            self.col = (post, post)
            self.raf = (np.clip(span / 55, 14, 30) * heft, post * 0.55) if truss else (np.clip(span / 32, 18, 45) * heft, post * 0.6)
            sec = (np.clip(p['bay'] / 26, 8, 20) * heft, np.clip(p['bay'] / 70, 4, 8) * heft)
        elif style == 'iron':
            deep = np.clip(span / 34, 24, 60) * heft
            self.col = (deep, deep * 0.62)
            self.raf = (np.clip(span / 75, 12, 26) * heft, np.clip(span / 85, 10, 22) * heft) if truss else (deep, deep * 0.62)
            sec = (np.clip(p['bay'] / 45, 7, 16) * heft, np.clip(p['bay'] / 55, 5, 12) * heft)
        else:
            deep = np.clip(span / 40, 18, 75) * heft
            self.col = (deep, deep * (0.55 if style == 'steel' else 0.7))
            self.raf = (np.clip(span / 85, 12, 28) * heft, np.clip(span / 85, 12, 28) * heft) if truss else \
                (deep * 0.9, self.col[1])
            sec = (np.clip(p['bay'] / 36, 9, 25) * heft, np.clip(p['bay'] / 85, 5, 9) * heft)
        self.col, self.raf, self.sec = (tuple(float(x) * k for x in q) for q in (self.col, self.raf, sec))
        self.c = p['clear'] * k
        self.band = self.c + self.sec[0]                   # from the skin to the main frame
        self.way = -1 if p['seen'] == 'outside' else 1

    def depth(self, region, deep, main):
        """How far in from the skin the middle of a member goes (out, if negative)."""
        if main and self.p['seen'] == 'both':
            return 0.0
        skin = region.skin if self.way > 0 else 0.0
        return self.way * (skin + self.c + (self.sec[0] if main else 0) + deep / 2)

    def P(self, s, t, y):
        return self.A * s + self.B * t + UP * y

    def count(self):
        if self.kit.beams > MAX_MEMBERS:
            raise FrameGenError('That needs more than {:,} beams. Space them wider, or raise Scale.'.format(MAX_MEMBERS))

    # sections

    def section(self, what, deep, wide):
        style, k = self.p['style'], self.k
        if style == 'timber':
            return rect_section(deep, wide, 0.5 * k if self.p['detail'] else 0.0)
        if style == 'box':
            return rect_section(deep, wide, 0.09 * min(deep, wide) if self.p['detail'] else 0.0)
        if what == 'small':
            if style == 'iron':
                return l_section(deep, wide, 0.09 * deep) - [wide / 2, deep / 2]
            return c_section(deep, wide, max(0.07 * wide, 0.3 * k))
        return i_section(deep, wide, max(0.035 * deep, 0.5 * k), max(0.055 * deep, 0.7 * k))

    def main(self, what, a, b, up, cut_a=None, cut_b=None):
        """A post or rafter, whatever this style makes them from."""
        deep, wide = self.col if what == 'posts' else self.raf
        if self.p['style'] == 'iron' and deep > 20 * self.p['heft'] * self.k:
            return self.kit.lattice(what, a, b, deep, wide, up, deep * 0.2, deep * 0.11, cut_a, cut_b,
                                    self.p['fixing'])
        return self.kit.beam(what, self.section('main', deep, wide), a, b, up, cut_a, cut_b)

    def small(self, part, a, b, up, deep=None, wide=None, key=(0, 0), straight=False, out=None):
        """A purlin, girt or strut, with whatever has happened to it since."""
        p, d = self.p, self.kit.dice(1, *key)
        roll, lean = d.random(4), d.uniform(-1, 1, (4, 3))
        if not straight and roll[0] < p['missing'] / 100.0:
            self.lost += 1
            return False
        deep, wide = deep or self.sec[0], wide or self.sec[1]
        a, b = np.asarray(a, float), np.asarray(b, float)
        long_ = np.linalg.norm(b - a)
        bow = None
        if not straight:
            slack = p['messy'] * min(0.35 * deep, 4 * self.k)
            d = unit(b - a)
            off = [(x - (x @ d) * d) * slack for x in lean[:2]]  # sideways only: longer ones would hit the corners
            if out is not None:                            # never out through the cladding
                off = [x - out * max(x @ out, 0) for x in off]
            a, b = a + off[0], b + off[1]
            # more wear bends more of them, further
            much = p['wear'] * 0.75
            if roll[1] < much:
                far = min(0.035 * long_, 0.8 * deep) * (0.3 + 0.7 * roll[2]) * min((much - roll[1]) / 0.25, 1.0)
                bow = (unit(lean[2]) * 0.5 - UP * 0.8) * far * (0.4 + 0.6 * p['wear'])
                if out is not None:
                    bow = bow - out * max(bow @ out, 0)
                    bow = bow - d * (bow @ d)
                    bow[1] = max(bow[1], -max(min(a[1], b[1]) - self.base - wide, 0))
        self.count()
        return self.kit.beam(part, self.section('small', deep, wide), a, b, up, bow=bow)

    # doors

    def _door(self, cloud):
        """A hole in the nearest wall or roof, the size of the door, window or skylight."""
        best = None
        mid = (cloud.min(0) + cloud.max(0)) / 2
        for r in self.walls + self.roof:
            h, g = r.frame(self.A)
            up = g if r.role == 'roof' else UP
            q, w, e = cloud @ h, cloud @ up, r.pts @ h
            off, thin = abs((mid - r.at) @ r.n), np.ptp(cloud @ r.n)
            if q.min() > e.max() or q.max() < e.min() or thin > 0.7 * np.ptp(q) or thin > 0.7 * np.ptp(w):
                continue
            if best is None or off + thin < best[0]:
                best = off + thin, r, h, [q.min(), q.max(), w.min(), w.max()], off
        if best and best[4] < 200 * self.k:
            if best[1].role == 'roof':
                self.skylights.append(best[1:4])
            else:
                self.doors.append(list(best[1:4]))

    def _join_doors(self):
        """Pairs of doors share one opening."""
        out = []
        for r, h, q in sorted(self.doors, key=lambda d: (d[0].index, d[2][0])):
            if out and out[-1][0] is r and q[0] < out[-1][2][1] + 40 * self.k and abs(q[2] - out[-1][2][2]) < 60 * self.k:
                o = out[-1][2]
                o[1], o[2], o[3] = max(o[1], q[1]), min(o[2], q[2]), max(o[3], q[3])
            else:
                out.append([r, h, q])
        self.doors = out
        self.jamb = max(self.sec[1] * 1.3, 6 * self.k)

    def ground(self, s, t, default):
        """Height of the floor under a post."""
        for r in self.floor:
            hit, _ = ray(self.P(s, t, self.shell.lo[1] - 100 * self.k), UP, r.tri)
            if len(hit):
                return self.shell.lo[1] - 100 * self.k + hit[-1]
        return default

    # the main frames

    def place(self):
        """Where along the building the frames stand: evenly, but never in a doorway."""
        p, k = self.p, self.k
        edge = 0.0
        if p['seen'] != 'both':
            skin = max([r.skin for r in self.walls if abs(r.n @ self.A) > 0.7] or [0.0]) if self.way > 0 else 0.0
            edge = self.way * (skin + self.band + self.col[1] / 2)
        a, b = self.s0 + edge, self.s1 - edge
        if b - a < 50 * k:
            a = b = (self.s0 + self.s1) / 2
        n = max(int(round((b - a) / (p['bay'] * k))), 1)
        if n > MAX_FRAMES:
            raise FrameGenError('That needs %d frames. Space them wider, or raise Scale.' % n)
        at = np.linspace(a, b, n + 1) if b > a else np.array([a])
        for r, h, q in self.doors:
            if abs(r.n @ self.A) > 0.7:
                continue
            s = sorted((q[0] * (h @ self.A) + (r.at @ self.A - (r.at @ h) * (h @ self.A)),
                        q[1] * (h @ self.A) + (r.at @ self.A - (r.at @ h) * (h @ self.A))))
            lo, hi = s[0] - self.jamb * 2 - self.col[1] / 2, s[1] + self.jamb * 2 + self.col[1] / 2
            for i in range(1, len(at) - 1):
                if lo < at[i] < hi:
                    at[i] = lo if at[i] - lo < hi - at[i] else hi
        at = np.unique(np.clip(at, a, b))
        keep = [at[0]]
        for s in at[1:]:
            if s - keep[-1] > 0.2 * p['bay'] * k:
                keep.append(s)
        if len(at) > 1 and keep[-1] != at[-1]:
            keep[-1] = at[-1]
        inside = 1e-3 * (self.s1 - self.s0)
        self.frames = [_Frame(s, float(np.clip(s, self.s0 + inside, self.s1 - inside))) for s in keep]

    def cut(self, frame):
        """Slice the shell here. Returns roof chains and walls, in (across, up)."""
        flat = lambda q: np.stack([q @ self.B, q[..., 1]], -1)
        roofs, walls = [], []
        for r in self.roof + self.walls:
            _, s = slice_tris(r.tri, self.A, frame.at)
            if not len(s):
                continue
            q = flat(s).reshape(-1, 2)
            n = np.array([r.n @ self.B, r.n[1]])
            size = np.linalg.norm(n)
            if size < 0.3:                                 # an end wall, seen edge on
                continue
            n = n / size
            d = np.array([n[1], -n[0]])
            e = q @ d
            a, b = q[np.argmin(e)], q[np.argmax(e)]
            if np.linalg.norm(b - a) < 5 * self.k:
                continue
            (roofs if r.role == 'roof' else walls).append((a, b, n, r, 1.0 / size))
        # roof pieces that touch end to end make one chain
        roofs.sort(key=lambda q: q[0][0])
        chains, near = [], 6 * self.k
        for q in roofs:
            for c in chains:
                if np.linalg.norm(c[-1][1] - q[0]) < near:
                    c.append(q)
                    break
            else:
                chains.append([q])
        return chains, walls

    def build_frame(self, f, index):
        chains, walls = self.cut(f)
        for c in chains:
            if c[-1][1][0] - c[0][0][0] > 60 * self.k:
                self._chain(f, c, walls, index)

    def _post_line(self, chain, walls, left):
        """What holds up one end of a roof: (line of the post, outside wall or None, whether to draw it)."""
        end = chain[0][0] if left else chain[-1][1]
        span = chain[-1][1][0] - chain[0][0][0]
        roof = [_Line(q[0], q[1] - q[0], q[2]) for q in chain]
        sign = -1 if left else 1
        best = None
        for a, b, n, r, f in walls:
            lo, hi = (a, b) if a[1] < b[1] else (b, a)
            into = (hi[0] - end[0]) * -sign                # how far in from the end of the roof
            if not -20 * self.k <= into <= min(0.3 * span, 400 * self.k):
                continue
            seg = roof[0] if left else roof[-1]
            for q, ln in zip(chain, roof):
                if q[0][0] - 1e-3 <= hi[0] <= q[1][0] + 1e-3:
                    seg = ln
            y = seg.height(hi[0])
            if abs(hi[1] - y) < 25 * self.k and n[0] * sign > 0.2:
                if best is None or into < best[0]:
                    best = into, (lo, hi, n, r, f), True
            elif lo[1] - 25 * self.k < y and hi[1] > y + 25 * self.k and best is None:
                best = into, (lo, hi, n, r, f), False      # a lower roof leaning on a taller wall
        if best is None:                                   # open side: a post on its own
            t = end[0] - sign * (self.col[0] / 2 + 4 * self.k) * (1 if self.way > 0 else -1)
            return _Line((t, end[1]), (0, 1), (sign, 0)), None, True
        lo, hi, n, r, f = best[1]
        line = _Line(lo, hi - lo, n)
        if not best[2]:                                    # up against the taller part's post
            return line.moved(-self.way * (self.c + 0.5 * self.k) * np.sign(n[0] * sign) if self.p['seen'] != 'both' else 0.0), r, False
        return line.moved(self.depth(r, self.col[0], True) * f), r, True

    def _chain(self, f, chain, walls, index):
        p, k, kit = self.p, self.k, self.kit
        D, W = self.col
        R, RW = self.raf
        truss = p['roofType'] == 'truss'
        tops = [_Line(q[0], q[1] - q[0], q[2]).moved(self.depth(q[3], R, True) * q[4]) for q in chain]
        left, lw, draw_l = self._post_line(chain, walls, True)
        right, rw, draw_r = self._post_line(chain, walls, False)

        def land(post, first):
            """Which slope the post meets, and where."""
            order = range(len(tops)) if first else range(len(tops) - 1, -1, -1)
            for i in order:
                m = tops[i].meet(post)
                if m is not None and (chain[i][1][0] + 30 * k > m[0] if first else chain[i][0][0] - 30 * k < m[0]):
                    return i, m
            return None
        a, b = land(left, True), land(right, False)
        while True:
            if not a or not b or b[1][0] - a[1][0] < 40 * k or a[0] > b[0]:
                return
            nodes = [a[1]]
            for i in range(a[0], b[0]):
                m = tops[i].meet(tops[i + 1])
                nodes.append(chain[i][1] - chain[i][2] * self.depth(chain[i][3], R, True) if m is None else m)
            nodes = np.array(nodes + [b[1]])
            step = np.diff(nodes[:, 0])
            if (step > 2 * k).all():
                break
            # a slope too narrow to reach past the post: land on the next one along
            if a[0] < b[0] and step[0] <= 2 * k:
                m = tops[a[0] + 1].meet(left)
                a = None if m is None else (a[0] + 1, m)
            elif a[0] < b[0] and step[-1] <= 2 * k:
                m = tops[b[0] - 1].meet(right)
                b = None if m is None else (b[0] - 1, m)
            else:
                return
        c = _Chain()
        c.nodes, c.walls, c.draw = nodes, (lw, rw), (draw_l, draw_r)
        c.lines = tops[a[0]:b[0] + 1]
        c.normals = [ln.n for ln in c.lines]
        span = nodes[-1, 0] - nodes[0, 0]
        c.y = lambda t: float(np.interp(t, nodes[:, 0], nodes[:, 1]))
        half = lambda t: R / 2 / max(c.normals[min(max(int(np.searchsorted(nodes[:, 0], t)) - 1, 0), len(c.normals) - 1)][1], 0.3)
        c.chord = None
        if truss:
            rise = nodes[:, 1].max() - min(nodes[0, 1], nodes[-1, 1])
            heel = max(span / 13 - rise, 1.25 * R)
            c.chord = min(nodes[0, 1], nodes[-1, 1]) - heel
        c.low = lambda t: (c.chord - R / 2) if truss else c.y(t) - half(t)
        # posts
        c.feet = []
        for e, (post, wall, draw) in enumerate(((left, lw, draw_l), (right, rw, draw_r))):
            top = nodes[0 if e == 0 else -1]
            foot = post.p + post.d * ((self.base - post.p[1]) / post.d[1]) if abs(post.d[1]) > 0.3 else np.array([top[0], self.base])
            y = self.ground(f.s, foot[0], self.base)
            foot = post.p + post.d * ((y - post.p[1]) / post.d[1]) if abs(post.d[1]) > 0.3 else np.array([top[0], y])
            c.feet.append(foot)
        P = lambda q: self.P(f.s, q[0], q[1])
        V = lambda q: self.B * q[0] + UP * q[1]
        bisect = lambda d1, d2: V(unit(unit(d1) + unit(d2)))
        if p['frames']:
            whole = not truss                              # rafters and posts mitred into one
            for e in (0, 1):
                if not c.draw[e]:
                    continue
                top, nxt = (nodes[0], nodes[1]) if e == 0 else (nodes[-1], nodes[-2])
                foot = self.foot(f.s, c.feet[e], index)
                if whole:
                    cut = bisect(top - foot, nxt - top)
                else:                                      # up to the underside of the top chord
                    ln = c.lines[0 if e == 0 else -1]
                    top = top - (top - foot) / max(np.linalg.norm(top - foot), 1e-9) * (R / 2 / max(ln.n[1], 0.3))
                    cut = V(ln.n)
                self.main('posts', P(foot), P(top), self.B * (1 if e else -1), None, cut)
                if whole and p['plates']:
                    self.joint(f.s, nodes[0 if e == 0 else -1], top - foot, nxt - nodes[0 if e == 0 else -1], D, W, knee=True)
            for i in range(len(nodes) - 1):
                q0, q1 = nodes[i], nodes[i + 1]
                d = q1 - q0
                cut0 = cut1 = None
                if i:
                    cut0 = bisect(nodes[i] - nodes[i - 1], d)
                elif whole and c.draw[0]:
                    cut0 = bisect(nodes[0] - c.feet[0], d)
                else:
                    cut0 = self.B
                if i < len(nodes) - 2:
                    cut1 = bisect(d, nodes[i + 2] - q1)
                elif whole and c.draw[1]:
                    cut1 = bisect(d, c.feet[1] - nodes[-1])
                else:
                    cut1 = self.B
                if truss:                                  # run over the posts to their outside faces
                    far = 0.5 * D * max(d[0] / np.linalg.norm(d), 0.3)
                    q0 = q0 - unit(d) * (far if i == 0 and c.draw[0] else 0)
                    q1 = q1 + unit(d) * (far if i == len(nodes) - 2 and c.draw[1] else 0)
                self.main('rafters', P(q0), P(q1), V(c.normals[i]), cut0, cut1)
                if i and whole and p['plates'] and abs(cross2(unit(nodes[i] - nodes[i - 1]), unit(d))) > 0.08:
                    self.joint(f.s, nodes[i], nodes[i] - nodes[i - 1], d, R, RW)
            if whole:
                self.haunches(f.s, c, span)
            else:
                self.truss(f.s, c, span, index)
        # posts in between, for wide buildings
        for t in np.linspace(nodes[0, 0], nodes[-1, 0], p['middle'] + 2)[1:-1]:
            t = self.clear_of_doors(f.s, t)
            if p['frames'] and nodes[0, 0] + D < t < nodes[-1, 0] - D:
                foot = self.foot(f.s, np.array([t, self.ground(f.s, t, self.base)]), index)
                i = min(max(int(np.searchsorted(nodes[:, 0], t)) - 1, 0), len(c.normals) - 1)
                self.main('posts', P(foot), P((t, c.low(t))), self.B, None, None if truss else V(c.normals[i]))
        f.chains.append(c)

    def clear_of_doors(self, s, t):
        """Move a middle post sideways if it stands in an end doorway."""
        wide = self.col[0] / 2 + self.jamb + self.k + (18 * self.k if self.p['footings'] else 0)
        for r, h, q in self.doors:
            if abs(r.n @ self.A) < 0.7 or abs(s - r.at @ self.A) > 150 * self.k + self.band + self.col[0]:
                continue
            a = sorted(float((h * u + r.at - (r.at @ h) * h) @ self.B) for u in q[:2])
            if a[0] - wide < t < a[1] + wide:
                t = a[0] - wide if t - a[0] < a[1] - t else a[1] + wide
        return t

    def foot(self, s, foot, index):
        """Base plate, bolts and a concrete pad. Returns where the post itself starts."""
        p, k = self.p, self.k
        D, W = self.col
        foot = np.array(foot, float)
        if p['footings']:
            high, wide = 8 * k, 0.5 * max(D, W) + 18 * k
            self.kit.beam('footings', rect_section(2 * wide, 2 * wide * 0.9, 2 * k), self.P(s, foot[0], foot[1] - 12 * k),
                          self.P(s, foot[0], foot[1] + high), up=self.B)
            self.kit.beams -= 1
            foot[1] += high
        if p['plates']:
            t, a, b = 1.6 * k, D / 2 + 6 * k, W / 2 + 7 * k
            self.kit.plate('plates', self.P(s, foot[0], foot[1] + t / 2), self.A, self.B, [(-b, -a), (b, -a), (b, a), (-b, a)], t)
            self.kit.bolt(p['fixing'], [self.P(s + i * (b - 3 * k), foot[0] + j * (a - 3.2 * k), foot[1] + t) for i in (-1, 1) for j in (-1, 1)],
                          UP, self.A, 3 * k)
            foot[1] += t
        return foot

    def joint(self, s, at, d1, d2, deep, wide, knee=False):
        """The end plates bolted together where two main beams meet."""
        k, style = self.k, self.p['style']
        if style == 'iron':
            return
        n = unit(unit(d1) + unit(d2))
        lean = max(abs(n @ unit(d1)), 0.4)
        along = np.array([-n[1], n[0]])
        V = lambda q: self.B * q[0] + UP * q[1]
        at3 = self.P(s, at[0], at[1])
        if style == 'timber':                              # steel straps either side instead
            for side in (-1, 1):
                x = self.A * side
                arm = 1.1 * deep
                shape = [at + unit(-d1) * arm, at, at + unit(d2) * arm]
                for q0, q1 in zip(shape, shape[1:]):
                    self.kit.beam('plates', rect_section(0.35 * deep, 0.6 * k), self.P(s, *q0) + x * wide / 2, self.P(s, *q1) + x * wide / 2,
                                  up=np.cross(V(unit(q1 - q0)), x))
                    self.kit.beams -= 1
                self.kit.bolt(self.p['fixing'], [self.P(s, *(at + unit(v) * arm * r)) + x * (wide / 2 + 0.3 * k) for v in (-d1, d2) for r in (0.45, 0.85)],
                              x, V(unit(d1)), 2.6 * k)
            return
        h, w, t = deep / lean / 2 + (0 if knee else 1.5 * k), wide / 2 + 0.6 * k, 1.4 * k
        self.kit.plate('plates', at3, self.A, V(along), [(-w, -h), (w, -h), (w, h), (-w, h)], 2 * t)
        rows = spread(-h * 0.72, h * 0.72, 14 * k, 2)
        for side in (-1, 1):
            self.kit.bolt(self.p['fixing'], [at3 + self.A * i * w * 0.62 + V(along) * r + V(n) * side * t for i in (-1, 1) for r in rows],
                          V(n) * side, self.A, 2.4 * k)

    def haunches(self, s, c, span):
        """Deeper where posts meet rafters, and under the ridge. Knee braces in timber."""
        p, k = self.p, self.k
        D, W = self.col
        R, RW = self.raf
        V = lambda q: self.B * q[0] + UP * q[1]
        P = lambda q: self.P(s, q[0], q[1])
        for e in (0, 1):
            if not c.draw[e]:
                continue
            knee, nxt, foot = (c.nodes[0], c.nodes[1], c.feet[0]) if e == 0 else (c.nodes[-1], c.nodes[-2], c.feet[1])
            along, down = unit(nxt - knee), unit(foot - knee)
            reach = min(0.1 * span + D / 2, 0.4 * np.linalg.norm(nxt - knee), 0.45 * np.linalg.norm(foot - knee))
            n1 = c.normals[0 if e == 0 else -1]
            inner = np.array([1.0 if e == 0 else -1.0, 0.0])
            under = _Line(knee - n1 * R / 2, along, n1)
            face = _Line(knee + inner * D / 2 / max(abs(down[1]), 0.5), down, inner)
            corner = under.meet(face)
            if corner is None or reach < D * 0.8:
                continue
            q1, q2 = corner + along * reach * 0.9, corner + down * reach * 0.62
            if p['style'] == 'timber':
                d = unit(q1 - q2)
                self.kit.beam('braces', self.section('main', 0.62 * R, 0.8 * RW), P(q2 - d * 0.3 * D), P(q1 + d * 0.3 * R), up=V((-d[1], d[0])))
                continue
            thin = max(0.04 * D, 0.6 * k)
            tri = np.array([corner - along * thin - down * thin, q2, q1])
            self.kit.plate('rafters', self.P(s, 0, 0), self.B, UP, tri, thin) if cross2(tri[1] - tri[0], tri[2] - tri[0]) else None
            d = unit(q1 - q2)
            f = max(0.055 * D, 0.8 * k)
            self.kit.beam('rafters', rect_section(f, W * 0.96), P(q2 - d * f), P(q1 + d * f), up=V((-d[1], d[0])))
            self.kit.beams -= 1
        for i in range(1, len(c.nodes) - 1):
            a, m, b = c.nodes[i - 1], c.nodes[i], c.nodes[i + 1]
            if cross2(unit(m - a), unit(b - m)) > -0.12:   # only under a ridge
                continue
            u, v = unit(a - m), unit(b - m)
            reach = min(0.09 * span, 0.4 * np.linalg.norm(a - m), 0.4 * np.linalg.norm(b - m))
            q1 = m + u * reach - c.normals[i - 1] * R / 2
            q2 = m + v * reach - c.normals[i] * R / 2
            if p['style'] == 'timber':                     # a collar between the two
                q1, q2 = m + u * reach * 2, m + v * reach * 2
                self.kit.beam('braces', self.section('main', 0.7 * R, 0.5 * RW), P(q1), P(q2))
                continue
            thin, f = max(0.04 * R, 0.6 * k), max(0.055 * R, 0.8 * k)
            mid = _Line(m - c.normals[i - 1] * R / 2, u, c.normals[i - 1]).meet(_Line(m - c.normals[i] * R / 2, v, c.normals[i]))
            if mid is None:
                continue
            self.kit.plate('rafters', self.P(s, 0, 0), self.B, UP, [q1, q2, mid + np.array([0, thin])], thin)
            d = unit(q2 - q1)
            self.kit.beam('rafters', rect_section(f, RW * 0.96), P(q1 - d * f), P(q2 + d * f), up=UP)
            self.kit.beams -= 1

    def truss(self, s, c, span, index):
        """Bottom chord, uprights and diagonals between it and the rafters."""
        p, k = self.p, self.k
        R, RW = self.raf
        D, W = self.col
        P = lambda q: self.P(s, q[0], q[1])
        V = lambda q: self.B * q[0] + UP * q[1]
        yb = c.chord
        x0 = c.nodes[0, 0] + (D / 2 if c.draw[0] else 0)
        x1 = c.nodes[-1, 0] - (D / 2 if c.draw[1] else 0)
        self.main('rafters', P((x0, yb)), P((x1, yb)), UP)
        # the uprights stand under every bend in the roof, and evenly between
        gap = max(span / 10, 110 * k)
        at = [x0]
        for a, b in zip(c.nodes[:-1, 0], c.nodes[1:, 0]):
            n = max(int(round((b - a) / gap)), 1)
            at += np.linspace(a, b, n + 1)[1:].tolist()
        at[-1] = x1
        at = np.array(at)
        thin = 0.72 * RW
        deep = 0.62 * R
        sec = self.section('small' if p['style'] in ('steel', 'iron') else 'main', deep, thin)
        tall = np.array([c.y(t) - yb for t in at])
        up = [h > 1.9 * R for h in tall]
        up[0] = up[-1] = False
        peak = at[int(np.argmax(tall))]
        if np.ptp(tall) < 0.05 * span:
            peak = (x0 + x1) / 2
        gusset = []
        for i in range(1, len(at) - 1):
            if up[i]:
                self.kit.beam('webs', sec, P((at[i], yb + R * 0.35)), P((at[i], c.y(at[i]) - R * 0.35)), up=self.B)
            gusset.append((at[i], yb, 1))
            gusset.append((at[i], c.y(at[i]), -1))
        for i in range(len(at) - 1):
            # each one leans out from the bottom towards the nearer post
            a, b = (i, i + 1) if (at[i] + at[i + 1]) / 2 > peak else (i + 1, i)
            q0, q1 = np.array([at[a], yb]), np.array([at[b], c.y(at[b])])
            if np.linalg.norm(q1 - q0) < 2.5 * R or q1[1] - q0[1] < 1.6 * R:
                q0, q1 = np.array([at[b], yb]), np.array([at[a], c.y(at[a])])
                if q1[1] - q0[1] < 2.2 * R:
                    continue
            d = unit(q1 - q0)
            q0, q1 = q0 + d * 0.5 * R, q1 - d * 0.5 * R
            self.kit.beam('webs', sec * [0.92, 1], P(q0), P(q1), up=V((-d[1], d[0])))
        if not p['plates'] or not p['detail']:
            return
        for t, y, way in gusset:
            h = 0.5 * R + 0.9 * R
            shape = np.array([(-1.5 * R, 0), (1.5 * R, 0), (0.75 * R, h), (-0.75 * R, h)])
            if way < 0:
                shape = shape * [1, -1]
            lean = np.zeros(2)
            if way < 0:                                    # follows the rafter
                i = min(max(int(np.searchsorted(c.nodes[:, 0], t)) - 1, 0), len(c.normals) - 1)
                lean[:] = c.normals[i]
                for j in range(1, len(c.nodes) - 1):       # halfway between the two at a bend
                    if abs(c.nodes[j, 0] - t) < R:
                        lean[:] = unit(c.normals[j - 1] + c.normals[j])
                        shape = shape * [0.8, 1] + [0, -0.12 * R]
            x, yv = (np.array([lean[1], -lean[0]]), lean) if lean.any() else (np.array([1.0, 0]), np.array([0, 1.0]))
            if way < 0:
                shape = shape - [0, 0.1 * R]
            for side in (-1, 1):
                at3 = P((t, y)) + self.A * side * (RW / 2 + 0.4 * k)
                self.kit.plate('plates', at3, V(x), V(yv), shape, 0.8 * k)
                spots = [(-0.95 * R, way * 0.28 * R), (0.95 * R, way * 0.28 * R), (0, way * 1.0 * R), (0, way * 0.28 * R)]
                self.kit.bolt(p['fixing'], [at3 + V(x) * u + V(yv) * v + self.A * side * 0.4 * k for u, v in spots],
                              self.A * side, V(x), min(0.16 * R, 2.6 * k))

    # along the building

    def ties(self):
        """Struts from frame to frame at the eaves and the ridge."""
        p = self.p
        deep, wide = self.sec[0] * 1.05, self.sec[1] * 1.25
        web = self.raf[1] / 2 if p['style'] in ('timber', 'box', 'iron') else 0.03 * self.raf[0]
        for j, (f, g) in enumerate(zip(self.frames, self.frames[1:])):
            for ci, c in enumerate(f.chains):
                for ni, q in enumerate(c.nodes):
                    end = ni in (0, len(c.nodes) - 1)
                    if not end and q[1] < max(c.nodes[ni - 1, 1], c.nodes[min(ni + 1, len(c.nodes) - 1), 1]):
                        continue
                    if end and not c.draw[0 if ni == 0 else 1]:
                        continue
                    got = [m for o in g.chains for m in o.nodes if np.linalg.norm(m - q) < 40 * self.k]
                    if not got:
                        continue
                    m = min(got, key=lambda m: np.linalg.norm(m - q))
                    drop = np.array([0, 0.0 if end else -0.12 * self.raf[0]])
                    self.small('ties', self.P(f.s + web, *(q + drop)), self.P(g.s - web, *(m + drop)), UP, deep, wide, (10, j, ci, ni), straight=True)

    def lines(self, regions, gap, part, key):
        """Purlins or girts: level lines up each flat piece, a set distance apart."""
        p, k = self.p, self.k
        deep, wide = self.sec
        wall = part == 'girts'
        spots = []
        for ri, r in enumerate(regions):
            h, g = r.frame(self.A)
            w = r.pts @ g
            lo, hi = w.min(), w.max()
            end = wall and abs(r.n @ self.A) > 0.7
            off = self.way * ((r.skin if self.way > 0 else 0) + self.c + deep / 2)
            clear = self.band * 1.15
            if wall:
                a, b = lo + 14 * k + deep * 0.3, hi - clear - wide
            else:
                a, b = lo + wide + 4 * k + (self.band * 0.6 if self.way > 0 else 0), hi - wide - 5 * k - abs(off) * 0.4
            if b < a:
                if hi - lo < 25 * k:
                    continue
                a = b = (lo + hi) / 2
            holes = [(q[0] - self.jamb * 1.05, q[1] + self.jamb * 1.05, q[2] - self.jamb, q[3] + self.jamb) for o, _, q in (self.doors + self.made if wall else self.skylights) if o is r]
            for wi, v in enumerate(spread(a, b, gap * k) if b > a else [a]):
                spans = r.line(g, v, h, 2 * k)
                if wall:                                   # clear of the roof purlins above
                    above = r.line(g, v + clear, h, 2 * k)
                    spans = [(max(x[0], y[0]), min(x[1], y[1])) for x in spans for y in above if min(x[1], y[1]) > max(x[0], y[0])]
                    pull = self.c + 0.5 * k if end else self.band + 1.5 * k
                    spans = [(x + pull, y - pull) for x, y in spans]
                    y = v * g[1] + (r.at - (r.at @ g) * g)[1]
                    self.girt_at.setdefault(r.index, []).append(y)
                    spans = subtract(spans, [(q[0], q[1]) for q in holes if q[2] - wide < y < q[3] + wide])
                else:
                    spans = [(x + self.c + k, y - self.c - k) for x, y in spans]
                    spans = subtract(spans, [(q[0], q[1]) for q in holes if q[2] - wide < v < q[3] + wide])
                if p['seen'] == 'both' and abs(h @ self.A) > 0.98:   # they fit between the frames
                    at = [(f.s - r.at @ self.A) / (h @ self.A) + r.at @ h for f in self.frames]
                    gap_ = self.raf[1] / 2 if p['style'] in ('timber', 'box', 'iron') else 0.03 * self.raf[0]
                    spans = subtract(spans, [(s - gap_, s + gap_) for s in at])
                origin = r.at - (r.at @ h) * h - (r.at @ g) * g - r.n * off + g * v
                if not wall:
                    self.girt_at.setdefault(r.index, []).append(float(v))
                for si, (x, y) in enumerate(spans):
                    if y - x < 25 * k:
                        continue
                    if self.small(part, origin + h * x, origin + h * y, r.n * self.way, key=(key, ri, wi, si), out=r.n * self.way) and p['plates'] and \
                            p['detail'] and abs(h @ self.A) > 0.98 and p['seen'] != 'both' and p['wear'] < 0.01 and p['messy'] < 0.01:
                        for f in self.frames:
                            u = (f.s - r.at @ self.A) / (h @ self.A) + r.at @ h
                            if x + 4 * k < u < y - 4 * k:
                                spots.append((origin + h * u, h, g, r.n * self.way))
        # the little angle each one is bolted to
        for at, h, g, n in spots:
            s = 0.7 * deep
            t = max(0.06 * deep, 0.5 * k)
            self.kit.plate('plates', at - g * (wide / 2 + t / 2) - n * 0.08 * deep, h, n, rect_section(0.84 * deep, s), t)
            self.kit.bolt(p['fixing'], [at - g * (wide / 2 + t) + h * u * s * 0.25 for u in (-1, 1)], -g, h, min(2 * k, 0.16 * deep))

    def end_posts(self):
        """Posts up the end walls, between the corners."""
        p, k = self.p, self.k
        deep, wide = self.col[0] * 0.72, self.col[1] * 0.8
        sec = self.section('main', deep, wide)
        self.gable = []
        for ri, r in enumerate(self.walls):
            if abs(r.n @ self.A) < 0.7:
                continue
            h, g = r.frame()
            e = r.pts @ h
            lo, hi = e.min(), e.max()
            n = max(int(round((hi - lo) / (p['postGap'] * k))), 1)
            at = np.linspace(lo, hi, n + 1)[1:-1]
            doors = [q for o, _, q in self.doors if o is r]
            for q in doors:                                # step aside for doors
                a, b = q[0] - self.jamb - wide / 2 - k, q[1] + self.jamb + wide / 2 + k
                at = np.array([x if not a < x < b else (a if x - a < b - x else b) for x in at])
            at = np.unique(np.round(at, 4))
            f = min(self.frames, key=lambda f: abs(f.s - r.at @ self.A))
            off = self.depth(r, deep, True)
            last = -1e9
            for pi, u in enumerate(at):
                if u - last < 60 * k or u - lo < self.band + self.col[0] or hi - u < self.band + self.col[0]:
                    continue
                spans = r.line(h, u, UP, 2 * k)
                if not spans:
                    continue
                at3 = h * u + (r.at - (r.at @ h) * h - r.at[1] * UP) - r.n * off
                at3 = at3 - UP * at3[1]
                t = at3 @ self.B
                self.held.setdefault(r.index, []).append((u, wide / 2))
                top = min(f.under(t, spans[-1][1] - self.band), spans[-1][1] - (self.band if self.way > 0 else 0))
                y = self.ground(at3 @ self.A, t, self.base)
                if p['plates']:
                    z = 1.4 * k
                    a, b = deep / 2 + 4 * k, wide / 2 + 5 * k
                    self.kit.plate('plates', at3 + UP * (y + z / 2), h, r.n, [(-b, -a), (b, -a), (b, a), (-b, a)], z)
                    self.kit.bolt(p['fixing'], [at3 + UP * (y + z) + h * i * (b - 2.6 * k) + r.n * j * (a - 2.4 * k) for i in (-1, 1) for j in (-1, 1)], UP, h, 2.6 * k)
                    y += z
                if top - y < 60 * k:
                    continue
                self.kit.beam('posts', sec, at3 + UP * y, at3 + UP * top, up=r.n)
                last = u

    def windows(self):
        """Rows of windows between the posts. Where one won't fit, it's left out."""
        p, k = self.p, self.k
        if p['window'] == 'none':
            return
        w, tall, sill, n, j = p['winWidth'] * k, p['winHeight'] * k, p['winSill'] * k, p['winPer'], self.jamb
        for r in self.walls:
            end = abs(r.n @ self.A) > 0.7
            if end and p['window'] != 'all' or r.n[1] > 0.3:
                continue
            h, _ = r.frame()
            e = r.pts @ h
            if end:
                held = [(e.min(), self.band + self.col[0])] + sorted(self.held.get(r.index, [])) + [(e.max(), self.band + self.col[0])]
            else:
                a = h @ self.A
                held = sorted(((f.s - (r.at - (r.at @ h) * h) @ self.A) / a, self.col[1] / 2) for f in self.frames)
            for (u0, g0), (u1, g1) in zip(held[:-1], held[1:]):
                room = u1 - g1 - u0 - g0 - 2 * k
                each = room / n
                wide = min(w, each - 2 * j - 4 * k)
                if wide < 25 * k:
                    continue
                for i in range(n):
                    mid = u0 + g0 + k + each * (i + 0.5)
                    q = [mid - wide / 2, mid + wide / 2, self.base + sill, self.base + sill + tall]
                    if any(o is r and q[0] - 2 * j < x[1] and q[1] + 2 * j > x[0] and q[2] - j < x[3] and q[3] + j > x[2] for o, _, x in self.doors):
                        continue
                    top = [max([y for _, y in r.line(h, u, UP, 2 * k)] or [-1e9]) for u in q[:2]]
                    foot = [min([y for y, _ in r.line(h, u, UP, 2 * k)] or [1e9]) for u in q[:2]]
                    q[3] = min(q[3], min(top) - self.band * 1.15 - 2 * j)
                    if q[3] - q[2] < 25 * k or max(foot) > q[2]:
                        continue
                    self.made.append([r, h, q])
        if not self.made:
            raise FrameGenError('No windows that size fit between the posts. Make them smaller or lower.')

    def glaze(self):
        """Frames, glazing bars and glass in the windows made here."""
        p, k = self.p, self.k
        bar = (5.0 if p['style'] == 'timber' else 3.5) * k
        for r, h, (u0, u1, y0, y1) in self.made:
            off = self.way * ((r.skin if self.way > 0 else 0) + self.c + self.sec[0] * 0.3)
            on = lambda u, y: r.at + h * (u - r.at @ h) + UP * (y - r.at[1]) - r.n * off
            rim = rect_section(1.6 * bar, bar)
            for u in (u0 + bar / 2, u1 - bar / 2):
                self.kit.beam('windowFrames', rim, on(u, y0), on(u, y1), up=r.n)
            for y in (y0 + bar / 2, y1 - bar / 2):
                self.kit.beam('windowFrames', rim, on(u0 + bar, y), on(u1 - bar, y), up=r.n)
            nx, ny = (max(int(round((b - a) / (45 * k))), 1) for a, b in ((u0, u1), (y0, y1)))
            thin = rect_section(0.9 * bar, 0.5 * bar)
            for u in np.linspace(u0 + bar, u1 - bar, nx + 1)[1:-1]:
                self.kit.beam('windowFrames', thin, on(u, y0 + bar), on(u, y1 - bar), up=r.n)
            for y in np.linspace(y0 + bar, y1 - bar, ny + 1)[1:-1]:
                self.kit.beam('windowFrames', thin * 0.94, on(u0 + bar, y), on(u1 - bar, y), up=r.n)
            if p['winGlass']:
                self.kit.plate('glass', on((u0 + u1) / 2, (y0 + y1) / 2), h, UP, rect_section(y1 - y0 - bar, u1 - u0 - bar), 0.6 * k)
            self.count()

    def skylight_frames(self):
        """Trimmers round openings in the roof, level with the purlins."""
        k, w = self.k, self.sec[1]
        deep = self.sec[0]
        sec = self.section('small', deep, w)
        for r, h, (u0, u1, v0, v1) in self.skylights:
            g = r.frame(self.A)[1]
            n = r.n * self.way
            off = self.way * ((r.skin if self.way > 0 else 0) + self.c + deep / 2)
            on = lambda u, v: r.at + h * (u - r.at @ h) + g * (v - r.at @ g) - r.n * off
            for v in (v0 - w / 2, v1 + w / 2):
                self.kit.beam('doorFrames', sec, on(u0 - w, v), on(u1 + w, v), up=n)
            rows = self.girt_at.get(r.index, [])           # out to the purlins either side
            lo = max([v + w / 2 for v in rows if v < v0 - w] or [v0])
            hi = min([v - w / 2 for v in rows if v > v1 + w] or [v1])
            for u in (u0 - w / 2, u1 + w / 2):
                for a, b in ((lo, v0 - w), (v0, v1), (v1 + w, hi)):
                    if b - a > 2 * k:
                        self.kit.beam('doorFrames', sec, on(u, a), on(u, b), up=n)

    def door_frames(self):
        """A post either side of every door, and a beam across the top."""
        k, w = self.k, self.jamb
        deep = self.sec[0]
        sec = self.section('small', deep, w) if self.p['style'] != 'steel' else c_section(deep, w, max(0.09 * w, 0.5 * k))
        for r, h, (u0, u1, y0, y1) in self.doors + self.made:
            off = self.way * ((r.skin if self.way > 0 else 0) + self.c + deep / 2)
            g = r.frame()[1]
            on = lambda u, y: r.at + h * (u - r.at @ h) + g * ((y - r.at[1]) / max(g[1], 0.3)) - r.n * off
            raised = y0 > self.base + 30 * k
            foot = y0 - w if raised else self.base
            wall_top = max(r.pts[:, 1].max() - self.band, y1)
            head = min(y1 + w, wall_top + w)
            # carry on to the rails above and below, so there's something to fix to
            rails = self.girt_at.get(r.index, [])
            above = [y for y in rails if y > y1 + w]
            below = [y for y in rails if y < y0 - w]
            if above:
                head = max(head, min(above) - self.sec[1] / 2)
            if below and foot > self.base:
                foot = max(below) + self.sec[1] / 2
            n = r.n * self.way
            # the open side of a channel faces away from the door
            flip = np.cross(n, UP) @ h
            for u, side in ((u0 - w / 2, -1), (u1 + w / 2, 1)):
                s = sec * [1 if side * flip < 0 else -1, 1]
                s = s if side * flip < 0 else s[::-1]
                self.kit.beam('doorFrames', s, on(u, foot), on(u, head), up=n)
            level = [(u0, u1, y1 + w / 2)] + ([(u0, u1, y0 - w / 2)] if raised else [])
            for a, b, y in level:
                self.kit.beam('doorFrames', sec, on(a, y), on(b, y), up=n)
            if self.p['plates']:
                t = deep / 2 + 0.4 * k
                for u in (u0 - w / 2, u1 + w / 2):
                    at = on(u, y1 + w / 2) - n * t
                    self.kit.plate('plates', at, h, UP, rect_section(0.94 * w, 0.94 * w), 0.8 * k)
                    self.kit.bolt(self.p['fixing'], [at - n * 0.4 * k + h * i * 0.28 * w + UP * j * 0.28 * w for i in (-1, 1) for j in (-1, 1)], -n, h, min(0.2 * w, 2 * k))

    def braces(self):
        """Crossed braces between frames, in the walls and the roof."""
        p, k = self.p, self.k
        if p['brace'] == 'none' or len(self.frames) < 2:
            return
        bays = list(range(len(self.frames) - 1))
        doorways = {}
        for r, h, q in self.doors:
            if abs(r.n @ self.A) < 0.7:
                a = h @ self.A
                s = sorted((q[0] * a + (r.at - (r.at @ h) * h) @ self.A, q[1] * a + (r.at - (r.at @ h) * h) @ self.A))
                doorways.setdefault(r.index, []).append(s)
        deep = self.sec[0] * (0.75 if p['style'] == 'timber' else 0.55)
        wide = deep * (0.35 if p['style'] == 'timber' else 1.0)
        size = 0.36 * self.sec[0]

        def cross(a, b, c, d, normal, key):
            """a-b on one frame, c-d on the next."""
            for n, (x, y) in enumerate(((a, d), (b, c))):
                e = unit(y - x)
                x, y = x + e * 3 * k, y - e * 3 * k
                off = normal * (1 if n else -1) * (0.52 * (size if p['style'] == 'steel' or p['style'] == 'iron' else wide))
                part = 'braces'
                if p['style'] in ('steel', 'iron'):
                    self.kit.beam(part, round_section(size / 2, (6, 8, 12)[p['detail']]), x + off, y + off)
                else:
                    self.small(part, x + off, y + off, np.cross(normal, e), deep, wide, (30,) + key + (n,), straight=True)
            self.count()
        done = set()
        wanted = bays if p['brace'] == 'all' else [bays[0], bays[-1]]
        for side in (0, 1):
            for bay in wanted:
                # in a doorway's bay, go to the next one along instead
                tries = [bay] if p['brace'] == 'all' else (bays if bay == bays[0] else bays[::-1])
                for j in tries:
                    f, g = self.frames[j], self.frames[j + 1]
                    if not f.chains or not g.chains:
                        continue
                    c, o = f.chains[0 if side == 0 else -1], g.chains[0 if side == 0 else -1]
                    if c.walls[side] is None or not c.draw[side] or not o.draw[side]:
                        break
                    if any(a < g.s and b > f.s for a, b in doorways.get(c.walls[side].index, [])):
                        continue
                    if (side, j) not in done:
                        done.add((side, j))
                        lift = 12 * k + (10 * k if p['footings'] else 0)
                        q = [c.feet[side] + [0, lift], c.nodes[0 if side == 0 else -1] - [0, self.raf[0]],
                             o.feet[side] + [0, lift], o.nodes[0 if side == 0 else -1] - [0, self.raf[0]]]
                        web = self.col[1] / 2 if p['style'] != 'steel' else 0.03 * self.col[0]
                        a, b = (self.P(f.s + web, *x) for x in q[:2])
                        c_, d = (self.P(g.s - web, *x) for x in q[2:])
                        if b[1] - a[1] > 80 * k:
                            cross(a, b, c_, d, self.B, (0, side, j))
                    break
        for j in wanted:
            f, g = self.frames[j], self.frames[j + 1]
            for ci, c in enumerate(f.chains):
                o = [x for x in g.chains if len(x.nodes) == len(c.nodes) and np.abs(x.nodes - c.nodes).max() < 60 * k]
                if not o or ('roof', j, ci) in done:
                    continue
                done.add(('roof', j, ci))
                for i in range(len(c.nodes) - 1):
                    q0, q1, r0, r1 = c.nodes[i], c.nodes[i + 1], o[0].nodes[i], o[0].nodes[i + 1]
                    long_ = np.linalg.norm(q1 - q0)
                    if long_ < 120 * k:
                        continue
                    n = max(int(round(long_ / max(g.s - f.s, 1e-6))), 1)
                    web = self.raf[1] / 2 if p['style'] != 'steel' else 0.03 * self.raf[0]
                    e0 = max(self.col[0] * 0.7 / long_, 0.02)
                    fr = np.linspace(e0, 1 - e0, n + 1)
                    nrm = self.B * c.normals[i][0] + UP * c.normals[i][1]
                    for m in range(n):
                        pt = lambda s, u, v, x: self.P(s, *(u + (v - u) * x))
                        cross(pt(f.s + web, q0, q1, fr[m]), pt(f.s + web, q0, q1, fr[m + 1]), pt(g.s - web, r0, r1, fr[m]),
                              pt(g.s - web, r0, r1, fr[m + 1]), nrm, (1 + ci, j, i, m))

    def hips(self):
        """A rafter under every edge where two roofs meet on a slope."""
        R, RW = self.raf
        edges = {}
        for (a, b), fs in self.shell.edges.items():
            if len(fs) != 2 or any(self.shell.role[f] != 'roof' for f in fs):
                continue
            r, s = (self.shell.region_of[f] for f in fs)
            if r != s:
                edges.setdefault((min(r, s), max(r, s)), []).append((a, b))
        for (r, s), es in edges.items():
            q = self.shell.v[np.array(es).reshape(-1)]
            r, s = self.shell.regions[r], self.shell.regions[s]
            d = unit(q[np.argmax(np.linalg.norm(q - q[0], axis=1))] - q[0] + 1e-12)
            x = q @ d
            a, b = q[np.argmin(x)], q[np.argmax(x)]
            if abs(d[1]) < 0.05 or abs(d @ self.A) < 0.15 or np.linalg.norm(b - a) < 60 * self.k:
                continue
            n = unit(r.n + s.n)
            n = unit(n - (n @ d) * d)
            o = self.way * ((max(r.skin, s.skin) if self.way > 0 else 0) + self.band + R / 2) / max(n @ r.n, 0.4)
            if self.p['seen'] == 'both':
                o = 0.0
            e = unit(b - a) * (self.band + self.col[0])
            self.main('rafters', a - n * o + e, b - n * o - e * 0.3, n)

    def run(self):
        p = self.p
        self.place()
        for i, f in enumerate(self.frames):
            self.build_frame(f, i)
        if p['frames']:
            if not any(f.chains for f in self.frames) and self.roof:
                raise FrameGenError('The roof and walls don\'t line up well enough to frame. Check which faces are roof and which are walls.')
            self.hips()
            self.ties()
            self.braces()
        if p['posts']:
            self.end_posts()
        self.windows()
        if p['purlins']:
            self.lines(self.roof, p['purlinGap'], 'purlins', 2)
        if p['girts']:
            self.lines(self.walls, p['girtGap'], 'girts', 3)
        if p['doorFrames']:
            self.door_frames()
            self.skylight_frames()
        self.glaze()
        parts = self.kit.finish(p['uvMode'])
        if not parts:
            raise FrameGenError('Nothing fitted there. Try a lower Scale, or turn more of the frame on.')
        info = dict(frames=sum(bool(f.chains) for f in self.frames), beams=self.kit.beams, fixings=self.kit.bolts, doors=sum(q[2] < self.base + 30 * self.k for _, _, q in self.doors),
                    windows=len(self.made) + len(self.skylights) + sum(q[2] >= self.base + 30 * self.k for _, _, q in self.doors),
                    lost=self.lost, faces=sum(m.faces for m in parts.values()),
                    roof=len(self.roof), walls=len(self.walls), floor=len(self.floor))
        return parts, info


def build(params, surface, roles=None, doors=()):
    """Returns ({part: Mesh}, info)."""
    return _Build(params, surface, roles, doors).run()
