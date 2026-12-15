"""ropeGen_core -- geometry and settling maths for the rope/cable/chain tool.

Pure numpy, no Maya imports, so it can be tested and timed on its own.
Everything is in centimetres (1 Maya unit = 1 cm), Y up. ropeGen_api converts
for Z-up scenes.

Pipeline:
    centreline(params)  -> an (n, 3) path, laid out and settled
    build_mesh(params, path) -> vertices / faces / UVs along that path
"""
import math

import numpy as np

from ropeGen_knots import KNOTS

# ── what can be built ────────────────────────────────────────────────────────

# 'bend' is the tightest bend radius, in multiples of the body diameter.
TYPES = {
    'rope_twisted':  dict(label='Rope - twisted strands', family='rope', bend=1.2),
    'rope_cablelaid': dict(label='Rope - cable-laid (rope of ropes)', family='rope', bend=1.6),
    'rope_braided':  dict(label='Rope - braided', family='rope', bend=1.2),
    'cable_smooth':  dict(label='Cable - smooth rubber', family='cable', bend=2.5),
    'cable_twisted': dict(label='Cable - twisted pair', family='cable', bend=2.0),
    'cable_conduit': dict(label='Cable - ribbed conduit', family='cable', bend=3.0),
    'cable_steel':   dict(label='Cable - steel wire rope', family='steel', bend=4.0),
    # pitch and width are in multiples of the link's wire thickness
    'chain_short':   dict(label='Chain - standard link', family='steel', bend=2.0, pitch=3.0, width=3.5),
    'chain_long':    dict(label='Chain - long link', family='steel', bend=3.0, pitch=5.0, width=3.5),
    'chain_round':   dict(label='Chain - round rings', family='steel', bend=0.8, pitch=3.4, width=5.4),
    'chain_stud':    dict(label='Chain - anchor (stud link)', family='steel', bend=2.4, pitch=4.0, width=3.6),
    'chain_curb':    dict(label='Chain - twisted (curb) link', family='steel', bend=2.0, pitch=3.3, width=4.0),
    'chain_ball':    dict(label='Chain - ball chain', family='steel', bend=1.5, pitch=1.35, width=1.0),
}
TYPE_ORDER = list(TYPES)

# How a braid's strands pass over and under each other.
WEAVES = {
    'plain':  'Plain (over 1, under 1)',
    'twill':  'Twill (over 2, under 2)',
    'basket': 'Basket (paired strands, over 1, under 1)',
}
WEAVE_ORDER = list(WEAVES)

# Things that sit on the rope. 'knots' are tied in the rope itself; the rest
# go round it, or replace a link. radius and span are in rope thicknesses.
FITTINGS = {
    'overhand':  dict(label='Knot - overhand', group='knot'),
    'double':    dict(label='Knot - double overhand', group='knot'),
    'barrel':    dict(label='Knot - triple overhand', group='knot'),
    'eight':     dict(label='Knot - figure-eight', group='knot'),
    'reef':      dict(label='Knot - reef (joins two ropes)', group='knot'),
    'whipping':  dict(label='Whipping (wound twine)', group='round', span=2.0, radius=0.62, look='twine'),
    'tape':      dict(label='Tape', group='round', span=2.6, radius=0.57, look='cable'),
    'sleeve':    dict(label='Joiner - heat-shrink sleeve', group='round', span=4.5, radius=0.68, look='cable'),
    'ferrule':   dict(label='Joiner - metal ferrule', group='round', span=2.4, radius=0.74, look='steel'),
    'coupling':  dict(label='Joiner - threaded coupling', group='round', span=3.6, radius=1.06, look='steel'),
    'plug':      dict(label='Joiner - plug and socket', group='round', span=7.4, radius=1.12, look='plastic'),
    'box':       dict(label='Joiner - junction box', group='round', span=5.6, radius=1.75, rest=0.97, look='plastic'),
    'quicklink': dict(label='Joiner - quick link', group='link', look='steel'),
    'shackle':   dict(label='Joiner - shackle', group='link', look='steel'),
}
for _name, _knot in KNOTS.items():
    _knot['paths'] = [np.array(_p) for _p in _knot['paths']]
    FITTINGS[_name]['span'] = _knot['span']
    # a reef knot's tails stick out past the ends of the knot
    FITTINGS[_name]['reach'] = max(np.abs(_p[:, 0]).max() for _p in _knot['paths']) + 0.2
    FITTINGS[_name]['radius'] = max(np.hypot(_p[:, 1], _p[:, 2]).max() for _p in _knot['paths']) + 0.5
MAX_FITTINGS = 50


def fittings_for(kind):
    """Keys of the fittings that make sense on this type."""
    if kind == 'chain_ball':
        return ['sleeve', 'ferrule', 'coupling']
    link = kind.startswith('chain')
    return [k for k, f in FITTINGS.items() if (f['group'] == 'link') == link]


UV_MODES = {
    'tile':   'Tiling (repeats along the length)',
    'unique': 'Unique (packed 0-1, no overlaps)',
}

PATTERNS = {
    'straight': 'Straight on the ground',
    'coil':     'Coiled on the ground',
    'eight':    'Figure-eight on the ground',
    'hook':     'Hanging from a hook',
    'curve':    'Along a selected curve',
}
PATTERN_ORDER = list(PATTERNS)
GROUND_PATTERNS = ('straight', 'coil', 'eight')

DEFAULTS = dict(
    type='rope_twisted', length=1000.0, thickness=2.0,
    pattern='coil', messy=0.15, seed=1,
    # rope construction. twist = diameters travelled per full turn: low is tight
    strands=3, twist=3.6, leftHanded=False, weave='plain', carriers=8,
    coilDiameter=60.0, holeDiameter=25.0, looseEnd=25.0,
    hookDiameter=4.0, hookWidth=12.0, hangDrop=70.0, buildHook=True,
    # knots and joiners. Positions are percentages along the rope.
    # fitList is used when fitEven is off: [[kind, position], ...]
    fitKind='none', fitCount=3, fitEven=True, fitStart=10.0, fitEnd=90.0, fitSize=1.0, fitList=[],
    detail=1, uvMode='tile', separateLinks=False, keepCurve=False, curve='',
)

MAX_PATH_POINTS = 40000
MAX_FACES = 4000000


class RopeGenError(Exception):
    """A problem to show the user in plain words."""


def is_chain(params):
    return params['type'].startswith('chain')


def chain_dims(params):
    """(wire thickness, pitch, outer width) of one link, in cm."""
    spec, t = TYPES[params['type']], params['thickness']
    return t, t * spec['pitch'], t * spec['width']


def body_diameter(params):
    """Diameter of the clear space this needs around its centreline.

    For a chain that is the full width of a link, so two runs of chain never
    cut into each other whichever way their links happen to be turned.
    """
    if not is_chain(params):
        return params['thickness']
    # rigid links cut the corner slightly on a bend, hence the few % extra
    return chain_dims(params)[2] * (1.12 if params['type'] == 'chain_ball' else 1.06)


def rest_height(params):
    """Height of the centreline when lying on the ground."""
    if not is_chain(params) or params['type'] == 'chain_ball':
        return params['thickness'] / 2.0
    if params['type'] == 'chain_curb':        # lies flat: half its own depth
        return float(link_template(params).verts[:, 2].max())
    t, _, width = chain_dims(params)
    # links lie at +/-45 degrees, so a chain sits lower than its full width
    return math.sqrt(0.5) * (width - t) / 2.0 + t / 2.0


# ── small maths helpers ──────────────────────────────────────────────────────

def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _arc(p):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])


def _sample(p, s, at):
    """Smooth (cubic) sample of path p, whose arc lengths are s, at lengths `at`."""
    m = np.gradient(p, s, axis=0) if len(p) > 2 else np.repeat((p[1:] - p[:1]) / s[-1], 2, axis=0)
    i = np.clip(np.searchsorted(s, at, side='right') - 1, 0, len(p) - 2)
    h = (s[i + 1] - s[i])[:, None]
    u = (at - s[i])[:, None] / h
    u2, u3 = u * u, u * u * u
    return ((2 * u3 - 3 * u2 + 1) * p[i] + (u3 - 2 * u2 + u) * h * m[i]
            + (-2 * u3 + 3 * u2) * p[i + 1] + (u3 - u2) * h * m[i + 1])


def resample(p, spacing=None, length=None, count=None):
    """Even spacing along the path, optionally trimmed to an exact length."""
    keep = np.concatenate([[True], np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-9])
    p = p[keep]
    s = _arc(p)
    fine = _sample(p, s, np.linspace(0.0, s[-1], (len(p) - 1) * 4 + 1))
    s = _arc(fine)
    end = s[-1] if length is None else min(length, s[-1])
    n = count or max(2, int(round(end / spacing)) + 1)
    return _sample(fine, s, np.linspace(0.0, end, n))


def wander(s, wavelength, rng):
    """Smooth random signal along the path, roughly -1..1.

    A sum of sines rather than filtered random numbers: it depends only on the
    distance along the rope, so changing length or messiness morphs the same
    tangle instead of jumping to a different one.
    """
    f = rng.uniform(0.45, 1.35, 5) / wavelength
    phase = rng.uniform(0, 2 * math.pi, 5)
    amp = rng.uniform(0.5, 1.0, 5)
    return (np.sin(2 * math.pi * np.outer(s, f) + phase) * amp).sum(axis=1) / amp.sum() * 1.6


def _smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


# ── collision search ─────────────────────────────────────────────────────────

def close_pairs(p, radius, skip):
    """Index pairs (i > j + skip) closer than radius. Grid search, no scipy."""
    n, dims = p.shape
    cell = np.floor((p - p.min(axis=0)) / radius).astype(np.int64) + 1
    size = cell.max(axis=0) + 2
    mult = np.ones(dims, np.int64)
    for k in range(1, dims):
        mult[k] = mult[k - 1] * size[k - 1]
    key = cell @ mult
    order = np.argsort(key, kind='stable')
    skey = key[order]
    out_i, out_j = [], []
    offsets = np.stack(np.meshgrid(*[[-1, 0, 1]] * dims, indexing='ij'), -1).reshape(-1, dims)
    for off in offsets:
        target = key + int(off @ mult)
        lo = np.searchsorted(skey, target, 'left')
        cnt = np.searchsorted(skey, target, 'right') - lo
        total = int(cnt.sum())
        if not total:
            continue
        i = np.repeat(np.arange(n), cnt)
        start = np.repeat(lo - (np.cumsum(cnt) - cnt), cnt)
        j = order[start + np.arange(total)]
        ok = i > j + skip
        i, j = i[ok], j[ok]
        ok = ((p[i] - p[j]) ** 2).sum(axis=1) < radius * radius
        out_i.append(i[ok])
        out_j.append(j[ok])
    if not out_i:
        return np.zeros(0, int), np.zeros(0, int)
    return np.concatenate(out_i), np.concatenate(out_j)


def _skip(d, spacing):
    # a tight bend legitimately brings a rope near itself over this distance
    return int(math.ceil(2.5 * d / spacing))


def worst_overlap(p, d, spacing, girth=None):
    """Deepest self-intersection as a fraction of the diameter (0 = none)."""
    if girth is None:
        i, j = close_pairs(p, d, _skip(d, spacing))
        need = d
    else:
        r = girth(np.arange(len(p)) * spacing) * d
        i, j = fat_pairs(p, r, 1.0, _skip(d, spacing))
        need = r[i] + r[j]
        ok = (i - j) * spacing > 2.5 * need
        i, j, need = i[ok], j[ok], need[ok]
    if not len(i):
        return 0.0
    return float(max(0.0, (1.0 - np.linalg.norm(p[i] - p[j], axis=1) / need).max()))


def fat_pairs(p, r, margin, skip):
    """close_pairs, when a few places are much fatter than the rest."""
    thin = r.min()
    i, j = close_pairs(p, 2 * thin * margin, skip)
    big = np.flatnonzero(r > thin * 1.001)
    if len(big):
        ok = (r[i] <= thin * 1.001) & (r[j] <= thin * 1.001)
        away = ((p[big][:, None] - p[None]) ** 2).sum(axis=-1)
        a, b = np.nonzero(away < ((r[big][:, None] + r[None]) * margin) ** 2)
        a = big[a]
        once = (np.abs(a - b) > skip) & ((r[b] <= thin * 1.001) | (a > b))
        a, b = a[once], b[once]
        i = np.concatenate([i[ok], np.maximum(a, b)])
        j = np.concatenate([j[ok], np.minimum(a, b)])
    return i, j


# ── settling ─────────────────────────────────────────────────────────────────

def lay_down(p, d, spacing, floor, rank=None, radius=None):
    """Lay the path on the ground in order: later rope rests on earlier rope.

    Solves heights only, so a coil of any depth stacks correctly in a handful
    of passes. Rope bridges down from each high point at a limited slope.
    rank overrides the order: higher ranks always lie over lower ones.
    """
    r = np.full(len(p), d / 2.0) if radius is None else radius
    floor = np.broadcast_to(np.asarray(floor, float), r.shape)
    i, j = fat_pairs(p[:, [0, 2]], r, 0.85, _skip(d, spacing))
    need = r[i] + r[j]
    apart = np.linalg.norm((p[i] - p[j])[:, [0, 2]], axis=1)
    ok = (apart < need * 0.85) & ((i - j) * spacing > 2.5 * need)
    i, j, need, apart = i[ok], j[ok], need[ok], apart[ok]
    if rank is not None:
        # only where two strands truly cross; side by side they stay in order
        t = _unit(np.gradient(p[:, [0, 2]], axis=0))
        swap = (rank[i] < rank[j]) & (np.abs((t[i] * t[j]).sum(axis=1)) < 0.8)
        i, j = np.where(swap, j, i), np.where(swap, i, j)
    y = floor.copy()
    if len(i):
        gap = np.sqrt(np.maximum(need * need - apart * apart, 0.0))
        order = np.argsort(i, kind='stable')
        i, j, gap = i[order], j[order], gap[order]
        first = np.flatnonzero(np.concatenate([[True], np.diff(i) > 0]))
        ramp = np.arange(len(p)) * spacing * 0.45
        for _ in range(300):
            new = y.copy()
            new[i[first]] = np.maximum(new[i[first]], np.maximum.reduceat(y[j] + gap, first))
            new = np.maximum(np.maximum.accumulate(new + ramp) - ramp,
                             (np.maximum.accumulate((new - ramp)[::-1]))[::-1] + ramp)
            moved = np.abs(new - y).max()
            y = new
            if moved < d * 0.01:
                break
    elif floor.max() > floor.min():
        ramp = np.arange(len(p)) * spacing * 0.45
        y = np.maximum(np.maximum.accumulate(y + ramp) - ramp,
                       (np.maximum.accumulate((y - ramp)[::-1]))[::-1] + ramp)
    out = p.copy()
    out[:, 1] = y
    return out


def relax(p, d, spacing, iters, gravity=0.0, collide=None, margin=1.04, bend=0.0, radius=None, stiff=()):
    """Position-based settle: no self-intersection, no stretching, no kinks."""
    p = p.copy()
    n = len(p)
    r = np.full(n, d / 2.0) if radius is None else radius
    skip = _skip(d, spacing)
    quiet = max(15, iters // 4)          # last iterations: no gravity, just clean up
    edges = [np.arange(0, n - 1, 2), np.arange(1, n - 1, 2)]
    # minimum bend radius: points a short way apart may not come too close
    span = 4
    chord = 2 * bend * math.sin(min(span * spacing / (2 * bend), math.pi / 2)) if bend else 0.0
    pairs = None
    for it in range(iters):
        if gravity and it < iters - quiet:
            p[:, 1] -= gravity * d
        if n > 6:                        # smooths kinks but leaves broad curves alone
            lap = np.zeros_like(p)
            lap[1:-1] = p[:-2] - 2 * p[1:-1] + p[2:]
            p[2:-2] -= 0.06 * (lap[1:-3] - 2 * lap[2:-2] + lap[3:-1])
        if chord and n > 2 * span:
            v = p[span:] - p[:-span]
            dist = np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
            c = v * (0.5 * np.maximum(chord - dist, 0.0) / dist)
            p[span:] += 0.5 * c
            p[:-span] -= 0.5 * c
        for a, b in stiff:               # straight through anything rigid
            # about its own middle, so it can still be pushed clear of things
            line = p[a:b + 1].mean(axis=0) + (p[b] - p[a]) * np.linspace(-0.5, 0.5, b - a + 1)[:, None]
            p[a:b + 1] += 0.35 * (line - p[a:b + 1])
        for e in edges:
            v = p[e + 1] - p[e]
            dist = np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
            c = v * (0.5 * (dist - spacing) / dist)
            p[e] += c
            p[e + 1] -= c
        if it % 8 == 0:
            i, j = fat_pairs(p, r, margin * 1.35, skip)
            need = (r[i] + r[j]) * margin
            if radius is not None:
                ok = ((i - j) * spacing > 2.5 * (r[i] + r[j])) & (
                    ((p[i] - p[j]) ** 2).sum(axis=1) < (need * 1.35) ** 2)
                i, j, need = i[ok], j[ok], need[ok]
            pairs = i, j, need
        i, j, need = pairs
        if len(i):
            v = p[i] - p[j]
            dist = np.linalg.norm(v, axis=1)
            hit = dist < need
            if hit.any():
                i, j, v, dist = i[hit], j[hit], v[hit], np.maximum(dist[hit], 1e-9)
                push = v * (0.5 * (need[hit] - dist) / dist)[:, None]
                idx = np.concatenate([i, j])
                cnt = np.maximum(np.bincount(idx, minlength=n), 1)
                for k in range(3):
                    total = np.bincount(idx, np.concatenate([push[:, k], -push[:, k]]), n)
                    p[:, k] += 1.3 * total / cnt
        if collide is not None:
            collide(p)
    return p


def settle(p, d, spacing, iters, gravity, collide, bend, girth=None):
    """Relax, then keep separating until nothing intersects (or we give up)."""
    # room is made slightly past each end of a fitting, so rounding can't expose it
    radii = lambda q: None if girth is None else girth(np.arange(len(q)) * spacing, 0.8 * spacing) * d

    def stiff(q):
        ends = [] if girth is None else [(int(a / spacing), int(b / spacing) + 1) for a, b in girth.spans]
        return [(a, b) for a, b in ends if b < len(q) and b - a > 1]
    p = relax(p, d, spacing, iters, gravity, collide, bend=bend, radius=radii(p), stiff=stiff(p))
    for _ in range(30):
        # measured on the smooth path, as that is what gets meshed
        smooth = resample(p, spacing * 0.4)
        if girth is None:
            fat = None
        else:
            # it stretches a touch as it settles: follow the piece of rope
            # each knot is on, not its distance along
            along = _arc(p)
            fat = lambda x: girth(np.interp(x, along, np.arange(len(p)) * spacing))
        if worst_overlap(smooth, d * 1.006, spacing * 0.4, fat) == 0.0:
            break
        p = relax(p, d, spacing, 40, 0.0, collide, margin=1.08, bend=bend, radius=radii(p), stiff=stiff(p))
    return p


# ── layouts ──────────────────────────────────────────────────────────────────

def _circle(R):
    a = np.linspace(0, 2 * math.pi, 721)
    return np.stack([R * np.cos(a), R * np.sin(a)], -1)


def _figure_eight(R):
    """Two loops of radius ~R/2 joined by a crossing; overall width 2R."""
    a = np.linspace(0, 2 * math.pi, 1441) + math.pi / 2
    k = 1.0 + np.sin(a) ** 2
    q = np.stack([np.cos(a) / k, 1.25 * np.sin(a) * np.cos(a) / k], -1)
    return q * R


def _wind(base, pitch, turns_per_layer, total, spacing, centred):
    """Wind round a closed 2D shape, stepping sideways one pitch per turn.

    Reverses direction at each edge, so a long rope becomes layers. Returns
    the path and which turn each point belongs to.
    """
    s = _arc(np.c_[base, np.zeros(len(base))])
    tan = np.gradient(base, s, axis=0)
    tan[0] = tan[-1] = _unit(tan[0] + tan[-1])
    tan = _unit(tan)
    nor = np.stack([-tan[:, 1], tan[:, 0]], -1)
    m = max(turns_per_layer - 1, 0)
    ppt = max(48, int(s[-1] / spacing))
    # turns needed: assume the shortest turn, trim afterwards
    shortest = s[-1] - (0 if centred else 2 * math.pi * m * pitch)
    turns = total / max(shortest, s[-1] * 0.15) + 1
    t = np.linspace(0, turns, int(turns * ppt) + 2)
    if m:
        tri = np.abs((t + m) % (2 * m) - m)
        off = tri * pitch
    else:
        off = np.zeros_like(t)
    if centred:
        off = off - m * pitch / 2.0
    at = (t % 1.0) * s[-1]
    pt = np.stack([np.interp(at, s, base[:, k]) for k in (0, 1)], -1)
    nn = _unit(np.stack([np.interp(at, s, nor[:, k]) for k in (0, 1)], -1))
    q = pt + nn * off[:, None]
    arc = _arc(np.c_[q, np.zeros(len(q))])
    keep = arc <= total
    return q[keep], arc[keep], t[keep]


def _ground(params, d, spacing, total, info, girth):
    rng = np.random.default_rng(int(params['seed']))
    messy = params['messy']
    bend = TYPES[params['type']]['bend'] * d
    pitch = d * 1.05
    pattern = params['pattern']
    floor = rest_height(params)
    radii = lambda n: None if girth is None else girth(np.arange(n) * spacing, 0.8 * spacing) * d
    if info['fittings']:
        # how high the middle of the rope sits, all the way along
        at = np.arange(int(total / spacing) * 2 + 50) * spacing
        floor = np.full(len(at), floor)
        for f in info['fittings']:
            on = np.abs(at - f['s']) <= max(f['reach'], f['half']) + 0.5 * params['thickness']
            floor[on] = np.maximum(floor[on], f['rest'])
    else:
        floor = np.full(int(total / spacing) * 2 + 50, floor)

    if pattern == 'straight':
        s = np.arange(int(total / spacing) + 1) * spacing
        # a messy straight rope is one that was dropped: slow snaking curves.
        # Integrate a heading, so length is right and nothing can double back.
        wave = max(total * 0.22, bend * 10, 10 * d)
        head = messy * (1.0 * wander(s, wave, rng) + 0.35 * wander(s, wave * 0.4, rng))
        head -= head.mean()
        q = np.stack([np.cumsum(np.cos(head)), np.cumsum(np.sin(head))], -1) * (s[1] - s[0])
        q -= q.mean(axis=0)
        p = np.c_[q[:, 0], np.zeros(len(q)), q[:, 1]]
        return lay_down(p, d, spacing, floor[:len(p)], radius=radii(len(p)))

    R = max(params['coilDiameter'] / 2.0 - d / 2.0, bend)
    if pattern == 'coil':
        hole = min(max(params['holeDiameter'] / 2.0 + d / 2.0, bend), R)
        per_layer = max(1, int((R - hole) / pitch) + 1)
        base = _circle(R)
    else:
        per_layer = max(1, int(0.45 * R / pitch) + 1)
        base = _figure_eight(R)
    loose = min(params['looseEnd'], total * 0.4)
    q, s, t = _wind(base, pitch, per_layer, total - loose, spacing, pattern == 'eight')

    # A neat figure-eight crosses as a flat mat: within each layer every strand
    # going one way lies under every strand going the other. Laid strictly in
    # order it would build a tall mound in the middle instead.
    rank = None
    if pattern == 'eight':
        # + 0.25: change layers out at the end of a loop, never mid-crossing
        layer = np.floor((t + 0.25) / max(per_layer - 1, 1))
        rank = 2 * layer + (np.abs(t % 1.0 - 0.5) < 0.25)

    # the loose end leaves the coil on a tangent, swinging gently outwards
    if loose > spacing:
        n = int(loose / spacing)
        head0 = q[-1] - q[-2]
        a0 = math.atan2(head0[1], head0[0])
        away = q[-1] / max(np.linalg.norm(q[-1]), 1e-9)
        side = head0[0] * away[1] - head0[1] * away[0]
        u = np.arange(1, n + 1) * spacing
        # unwind: turn outwards, but never tighter than it can bend
        turn = math.copysign(1.0, side) * np.minimum(u / max(R, bend * 1.5), 0.9)
        a = a0 + turn
        tail = q[-1] + np.cumsum(np.stack([np.cos(a), np.sin(a)], -1), axis=0) * spacing
        q = np.concatenate([q, tail])
        s = np.concatenate([s, s[-1] + u])

    if messy > 0:
        lap = 2 * math.pi * R
        wave = max(lap * 0.75, 8 * bend)
        amp = R * (0.42 * messy + 0.16 * messy ** 2)
        # nothing is perfectly even: a little scatter appears straight away
        drift = np.stack([wander(s, wave, rng), wander(s, wave, rng)], -1) * amp
        short = max(lap * 0.3, 5 * bend)
        kink = np.stack([wander(s, short, rng), wander(s, short, rng)], -1) * amp * 0.28
        size = 1.0 + 0.30 * messy * wander(s, wave * 1.6, rng)
        q = q * size[:, None] + drift + kink

    p = np.c_[q[:, 0], np.zeros(len(q)), q[:, 1]]
    old = _arc(p)
    p = resample(p, spacing)
    if rank is not None:
        rank = np.concatenate([rank, np.where(np.arange(len(old) - len(rank)) * spacing < 6 * d, rank[-1], rank.max() + 2)])
        at = np.linspace(0, old[-1], len(p))
        rank = rank[np.clip(np.searchsorted(old, at), 0, len(old) - 1)]
    laid = lay_down(p, d, spacing, floor[:len(p)], radius=radii(len(p)))
    if rank is not None:
        # the mat only works while the turns are fairly orderly; once they
        # tangle it can ask for the impossible, so keep whichever lies lower
        mat = lay_down(p, d, spacing, floor[:len(p)], rank, radii(len(p)))
        if mat[:, 1].max() < laid[:, 1].max():
            laid = mat
    p = laid


    def ground(x):
        np.maximum(x[:, 1], floor[:len(x)], out=x[:, 1])
    p = settle(p, d, spacing, 90, 0.02, ground, bend, girth)
    info['height'] = float(p[:, 1].max() + rest_height(params))
    info['layers'] = int(round(info['height'] / d))
    return p


def _belt(top_r, bottom_r, span, n=240):
    """Closed loop hanging over a peg: a belt round a small and a big pulley.

    Starts at the top, 2D (z, y), top pulley centred on the origin.
    """
    if span <= abs(bottom_r - top_r):
        span = abs(bottom_r - top_r) + 1e-3
    lean = math.asin(np.clip((bottom_r - top_r) / span, -1, 1))
    # right-hand side: top arc, straight, bottom arc; mirrored for the left
    a = np.linspace(math.pi / 2, lean, n // 4)
    b = np.linspace(lean, -math.pi / 2, n // 4)
    right = np.concatenate([np.stack([top_r * np.cos(a), top_r * np.sin(a)], -1),
                            np.stack([bottom_r * np.cos(b), bottom_r * np.sin(b) - span], -1)])
    left = right[::-1][1:] * [-1, 1]
    return np.concatenate([right, left])


def _hook(params, d, spacing, total, info, girth):
    """Loops over a peg that runs along X, centred on the origin."""
    rng = np.random.default_rng(int(params['seed']))
    messy = params['messy']
    bend = TYPES[params['type']]['bend'] * d
    if is_chain(params):
        bend = min(bend, 1.5 * d)         # a chain folds tightly over a hook
    peg = params['hookDiameter'] / 2.0
    pitch = d * 1.06
    top_r = max(peg + d / 2.0, bend)
    lift = peg + d / 2.0 - top_r          # keeps a wide bend resting on a thin peg
    width = max(params['hookWidth'], d)
    per_layer = max(1, int((width - d) / pitch) + 1)
    drop = max(params['hangDrop'], 4 * top_r)

    bottom_r = min(max(drop * 0.17, bend * 1.4, top_r * 1.15), drop * 0.4)
    tail = min(max(params['looseEnd'], 2 * d), total * 0.3)

    def spans(n):
        return [drop - bottom_r - top_r] * n

    def lap_length(k, span):
        grow = (k // per_layer) * pitch
        b = _belt(top_r + grow, bottom_r + grow, span)
        return _arc(np.c_[b, np.zeros(len(b))])[-1]

    # a whole number of loops: adjust the drop slightly so the length works out
    body = total - 2 * tail
    count, used = 0, 0.0
    base_span = spans(1)[0]
    while used + 0.5 * lap_length(count, base_span) < body:
        used += lap_length(count, base_span)
        count += 1
    if count:
        lo, hi = abs(bottom_r - top_r) + 1e-3, base_span * 2.5 + body
        for _ in range(40):
            mid = (lo + hi) / 2
            if sum(lap_length(k, mid) for k in range(count)) > body:
                hi = mid
            else:
                lo = mid
        base_span = (lo + hi) / 2
    else:
        tail = total / 2.0                # too short to loop: just draped over

    # side-to-side position of loop k on the peg, sweeping back and forth
    m = per_layer - 1

    def across(t):
        if not m:
            return np.zeros_like(t)
        return (np.abs((t + m) % (2 * m) - m) - m / 2.0) * pitch

    noise = rng.uniform(-1, 1, (count + 2, 4))
    pts = []

    def hang_tail(radius, side):
        arc = np.linspace(math.pi / 2, 0, 24)
        down = np.linspace(0, max(tail - radius * math.pi / 2, d), 40)[1:]
        z = np.concatenate([radius * np.cos(arc), np.full(len(down), radius)])
        y = np.concatenate([radius * np.sin(arc), -down])
        return np.stack([z * side, y], -1)

    first = hang_tail(top_r, -1)[::-1]
    pts.append(np.c_[np.full(len(first), across(np.zeros(1))[0]), first[:, 1], first[:, 0]])
    for k in range(count):
        layer = k // per_layer
        grow = layer * pitch
        # loops hang to different depths when it was hung up carelessly
        span = base_span * (1 + 0.42 * messy * noise[k, 0])
        span = max(span, abs(bottom_r - top_r) + d)
        wide = bottom_r * (1 + 0.45 * messy * noise[k, 1])
        b = _belt(top_r + grow, max(wide, bend) + grow, span)
        u = _arc(np.c_[b, np.zeros(len(b))])
        u /= u[-1]
        x = across(k + u)
        if (k + 1) % per_layer == 0:      # climb to the next layer over the last bit
            b = b + np.stack([np.zeros(len(b)), _smoothstep((u - 0.75) * 4) * pitch], -1)
        # each loop also swings and twists a little below the hook
        depth = np.clip(-b[:, 1] / max(drop, 1e-6), 0, 1.5)
        twist = messy * 0.9 * noise[k, 2] * _smoothstep(depth * 1.4)
        z = b[:, 0]
        xx = x + z * np.sin(twist) + messy * noise[k, 3] * 0.10 * drop * depth
        pts.append(np.c_[xx, b[:, 1], z * np.cos(twist)][1:])
    last_layer = count // per_layer if count else 0
    last = hang_tail(top_r + last_layer * pitch, 1)
    pts.append(np.c_[np.full(len(last), across(np.array([float(count)]))[0]), last[:, 1], last[:, 0]][1:])
    p = np.concatenate(pts)
    p[:, 1] += lift
    p = resample(p, spacing)
    if messy > 0:
        s = _arc(p)
        sway = 0.035 * messy * drop * np.clip(-p[:, 1] / drop, 0, 1)
        p[:, 0] += sway * wander(s, max(drop * 0.6, bend * 8), rng)
        p[:, 2] += sway * wander(s, max(drop * 0.6, bend * 8), rng)

    room = np.arange(len(p) * 2) * spacing
    room = peg + (np.full(len(room), 0.5) if girth is None else girth(room)) * d
    half = max(width / 2.0 - d / 2.0, 0.0)

    def hook(x):
        keep_out = room[:len(x)]
        r = np.hypot(x[:, 1], x[:, 2])
        hit = r < keep_out
        if hit.any():
            f = keep_out[hit] / np.maximum(r[hit], 1e-6)
            x[hit, 1] *= f
            x[hit, 2] *= f
        near = (x[:, 1] > 0) & (np.abs(x[:, 2]) < keep_out + d)
        x[near, 0] = np.clip(x[near, 0], -half, half)
    p = settle(p, d, spacing, 70 + int(130 * messy), 0.006, hook, min(bend, peg + d), girth)
    info['loops'] = count
    info['drop'] = float(-p[:, 1].min())
    return p


def _along_curve(params, d, spacing, total, info, curve_points):
    if curve_points is None or len(curve_points) < 2:
        raise RopeGenError('Pick a NURBS curve to follow first.')
    p = resample(np.asarray(curve_points, float), spacing)
    messy = params['messy']
    if messy > 0:
        rng = np.random.default_rng(int(params['seed']))
        s = _arc(p)
        wave = max(12 * d, TYPES[params['type']]['bend'] * d * 10)
        amp = messy * 1.5 * d * _smoothstep(np.minimum(s, s[-1] - s) / wave)
        p = p + np.stack([wander(s, wave, rng) for _ in range(3)], -1) * amp[:, None]
    info['curveLength'] = float(_arc(p)[-1])
    return p


def centreline(params, curve_points=None):
    """Settled centreline for these settings. Returns (points, info)."""
    d = body_diameter(params)
    length = float(params['length'])
    if length < 2 * d:
        raise RopeGenError('That is shorter than it is thick. Increase the length.')
    spacing = d * 0.5
    if length / spacing > MAX_PATH_POINTS:
        raise RopeGenError('Too long for its thickness (%.0f m at %.2g cm). Shorten it or make it thicker.'
                           % (length / 100.0, params['thickness']))
    info = {}
    fits, length = place_fittings(params)   # knots use up some of the rope
    girth = _girth(fits, params, d)
    info['fittings'] = fits
    total = length * 1.06 + 4 * d         # spare, trimmed off once it has settled
    if params['pattern'] == 'curve':
        p = _along_curve(params, d, spacing, total, info, curve_points)
    elif params['pattern'] == 'hook':
        p = _hook(params, d, spacing, total, info, girth)
    else:
        p = _ground(params, d, spacing, total, info, girth)
    if fits and params['pattern'] != 'curve':
        # where each one ended up, as the rope stretches a touch settling
        along = _arc(p) * (_arc(resample(p, spacing * 0.25))[-1] / _arc(p)[-1])
        for f in fits:
            f['s'] = float(np.interp(f['s'], np.arange(len(p)) * spacing, along))
        length = max(length, fits[-1]['s'] + fits[-1]['half'] + 0.5 * params['thickness'])
        girth = _girth(fits, params, d)
    p = resample(p, spacing, length=length)
    info['length'] = float(_arc(resample(p, spacing * 0.2))[-1]) + sum(f['extra'] for f in fits)
    if fits and fits[-1]['s'] + fits[-1]['half'] > info['length']:
        raise RopeGenError('The curve is too short for where the knots or joiners are.')
    info['overlap'] = worst_overlap(resample(p, spacing * 0.4), d, spacing * 0.4, girth)
    return p, info


# ── knots and joiners: where they go ─────────────────────────────────────────

def wanted_fittings(params):
    """[(kind, percent along)] as asked for, before making them fit."""
    allowed = fittings_for(params['type'])
    if not params['fitEven']:
        return [(k, float(x)) for k, x in params['fitList'] if k in allowed]
    kind, n = params['fitKind'], int(params['fitCount'])
    if kind not in allowed or n < 1:
        return []
    if n == 1:
        return [(kind, params['fitStart'])]
    return [(kind, float(x)) for x in np.linspace(params['fitStart'], params['fitEnd'], n)]


def _resting_roll(kind, index, on_ground):
    """(roll about the rope, height of the rope above the ground) for a knot.

    On the ground it lies whichever way is flattest, alternating between the
    two best sides so a row of knots doesn't look copied.
    """
    q = np.concatenate(KNOTS[kind]['paths'])

    def height(roll):
        return 0.5 - (q[:, 1] * math.cos(roll) - q[:, 2] * math.sin(roll)).min()
    if not on_ground:
        return 2.4 * index, height(2.4 * index)
    rolls = np.linspace(0, 2 * math.pi, 72, endpoint=False)
    heights = np.array([height(x) for x in rolls])
    best = int(heights.argmin())
    if index % 2:
        away = np.abs((rolls - rolls[best] + math.pi) % (2 * math.pi) - math.pi) > 1.5
        best = int(np.where(away, heights, 99).argmin())
    return float(rolls[best]), float(heights[best])


def place_fittings(params):
    """Exact places along the rope, in order. Returns (fittings, length left to lay out).

    Each has s (its middle, cm along), half (half the length it covers), radius
    (cm) and extra (rope used up inside it). Nudged so none overlap or hang
    off the end.
    """
    t = params['thickness']
    length = float(params['length'])
    out = []
    for kind, percent in sorted(wanted_fittings(params), key=lambda x: x[1]):
        spec = FITTINGS[kind]
        size = t * params['fitSize']
        fit = dict(kind=kind, percent=percent, size=size, extra=0.0, roll=0.0, reach=0.0)
        if spec['group'] == 'link':
            _, pitch, width = chain_dims(params)
            fit.update(half=pitch / 2.0, radius=width * 0.72, rest=width * (0.6 if kind == 'quicklink' else 0.72), size=t)
        else:
            fit.update(half=spec['span'] * size / 2.0, radius=spec['radius'] * size)
            fit['rest'] = spec.get('rest', spec['radius']) * size
            fit['reach'] = max(spec.get('reach', 0.0) * size, fit['half'])
        if spec['group'] == 'knot':
            used = sum(_arc(q)[-1] for q in KNOTS[kind]['paths'])
            # a slack knot is a bigger loop of the same rope
            fit['extra'] = (used - spec['span']) * size
            fit['roll'], fit['rest'] = _resting_roll(kind, len(out), params['pattern'] in GROUND_PATTERNS)
            fit['rest'] *= size
        out.append(fit)
    if not out:
        return [], length
    laid = length - sum(f['extra'] for f in out)
    gap = 0.8 * t
    need = sum(2 * f['half'] for f in out) + gap * (len(out) + 1)
    if laid < need:
        raise RopeGenError('Not enough length for %d of those: it needs at least %.1f m.'
                           % (len(out), (need + length - laid) / 100.0))
    at = 0.0
    for f in out:
        f['s'] = max(f['percent'] / 100.0 * laid, at + gap + f['half'])
        at = f['s'] + f['half']
    at = laid
    for f in reversed(out):
        f['s'] = min(f['s'], at - gap - f['half'])
        at = f['s'] - f['half']
    if is_chain(params) and params['type'] != 'chain_ball':
        pitch = chain_dims(params)[1]         # on a link, not between two
        for f in out:
            f['s'] = (max(round(f['s'] / pitch - 0.5), 0) + 0.5) * pitch
    return out, laid


def _girth(fits, params, d):
    """Radius along the rope (as a multiple of d), fatter where something is fitted."""
    if not fits:
        return None

    def girth(s, pad=0.0):
        r = np.full(len(s), 0.5)
        for f in fits:
            on = np.abs(s - f['s']) <= max(f['reach'], f['half']) + pad
            r[on] = np.maximum(r[on], f['radius'] / d * 1.03)
        return r
    girth.spans = [(f['s'] - f['half'], f['s'] + f['half']) for f in fits]
    return girth


# ── frames along a path ──────────────────────────────────────────────────────

def frames(p):
    """Tangent, normal, binormal with no added twist (double reflection)."""
    t = _unit(np.gradient(p, axis=0))
    up = np.array([0.0, 1.0, 0.0]) if abs(t[0][1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    r = up - t[0] * up.dot(t[0])
    r = tuple(r / np.linalg.norm(r))
    P, T = p.tolist(), t.tolist()
    out = [r]
    for i in range(len(P) - 1):           # plain floats: much quicker than tiny arrays
        a, b, ta, tb = P[i], P[i + 1], T[i], T[i + 1]
        vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        c = 2.0 / max(vx * vx + vy * vy + vz * vz, 1e-18)
        k = c * (vx * r[0] + vy * r[1] + vz * r[2])
        rx, ry, rz = r[0] - k * vx, r[1] - k * vy, r[2] - k * vz
        k = c * (vx * ta[0] + vy * ta[1] + vz * ta[2])
        wx, wy, wz = tb[0] - ta[0] + k * vx, tb[1] - ta[1] + k * vy, tb[2] - ta[2] + k * vz
        c = wx * wx + wy * wy + wz * wz
        if c > 1e-18:
            k = 2.0 / c * (wx * rx + wy * ry + wz * rz)
            rx, ry, rz = rx - k * wx, ry - k * wy, rz - k * wz
        r = (rx, ry, rz)
        out.append(r)
    n = np.array(out)
    n = _unit(n - t * (n * t).sum(axis=1, keepdims=True))
    return t, n, np.cross(t, n)


# ── mesh pieces ──────────────────────────────────────────────────────────────

class Mesh(object):
    """Vertices, faces and UVs in flat arrays.

    strips and caps remember how the UVs were made, so they can be repacked:
    strips: (first uv, first face-vertex, uv rows, uv columns, lengths cm, width cm)
    caps:   (first uv, first face-vertex, sides, radius cm)
    """

    def __init__(self, verts, counts, conn, uvs, uv_conn, strips=(), caps=()):
        self.verts, self.counts, self.conn = verts, counts, conn
        self.uvs, self.uv_conn = uvs, uv_conn
        self.strips, self.caps = list(strips), list(caps)

    @property
    def faces(self):
        return len(self.counts)

    @staticmethod
    def join(meshes):
        meshes = list(meshes)
        vo = np.cumsum([0] + [len(m.verts) for m in meshes])
        uo = np.cumsum([0] + [len(m.uvs) for m in meshes])
        co = np.cumsum([0] + [len(m.conn) for m in meshes])
        return Mesh(np.concatenate([m.verts for m in meshes]),
                    np.concatenate([m.counts for m in meshes]),
                    np.concatenate([m.conn + o for m, o in zip(meshes, vo)]),
                    np.concatenate([m.uvs for m in meshes]),
                    np.concatenate([m.uv_conn + o for m, o in zip(meshes, uo)]),
                    [(x[0] + u, x[1] + c) + x[2:] for m, u, c in zip(meshes, uo, co) for x in m.strips],
                    [(x[0] + u, x[1] + c) + x[2:] for m, u, c in zip(meshes, uo, co) for x in m.caps])

    def repeated(self, verts, k):
        """k copies of this mesh, with new vertex positions."""
        nv, nu, nc = len(self.verts), len(self.uvs), len(self.conn)
        each = range(k)
        return Mesh(verts, np.tile(self.counts, k),
                    (self.conn[None] + np.arange(k)[:, None] * nv).reshape(-1),
                    np.tile(self.uvs, (k, 1)),
                    (self.uv_conn[None] + np.arange(k)[:, None] * nu).reshape(-1),
                    [(x[0] + i * nu, x[1] + i * nc) + x[2:] for i in each for x in self.strips],
                    [(x[0] + i * nu, x[1] + i * nc) + x[2:] for i in each for x in self.caps])


def _grid_uv(rows, cols):
    """UV indices for the faces of a grid of rows x cols UVs."""
    r, c = np.arange(rows - 1)[:, None], np.arange(cols - 1)[None, :]
    w = lambda x, y: x * cols + y
    return np.stack(np.broadcast_arrays(w(r, c), w(r, c + 1), w(r + 1, c + 1), w(r + 1, c)), -1).reshape(-1)


def pack_uvs(mesh):
    """Lay every strip out flat in the 0-1 square with nothing overlapping.

    All pieces keep the same texture scale. Strips too long for the square are
    cut across between two rings of faces and continue in the next column.
    """
    strips, caps = mesh.strips, mesh.caps
    widest = max(x[5] for x in strips)
    gap = widest * 0.06
    cap_order = sorted(range(len(caps)), key=lambda k: -caps[k][3])

    def layout(side):
        """Place everything in a square of this size (cm); None if it won't fit."""
        # caps first, in rows along the bottom
        x, y, row, cap_at = gap, gap, 0.0, {}
        for k in cap_order:
            w = 2 * caps[k][3]
            if x + w + gap > side and x > gap:
                x, y, row = gap, y + row + gap, 0.0
            if w + 2 * gap > side:
                return None
            cap_at[k] = (x + w / 2, y + w / 2)
            x += w + gap
            row = max(row, w)
        low = y + row + gap if caps else gap
        high = side - gap
        x, y, col, pieces = gap, low, 0.0, []
        for k, (_, _, rows, _, lengths, width) in enumerate(strips):
            r = 0
            while r < rows - 1:
                left = lengths[-1] - lengths[r]
                whole = left <= high - low
                if y > low and (y + left > high if whole and r == 0 else y + lengths[r + 1] - lengths[r] > high):
                    x, y, col = x + col + gap, low, 0.0
                end = int(np.searchsorted(lengths, lengths[r] + (high - y) + 1e-9, side='right')) - 1
                if end <= r or x + width + gap > side:
                    return None
                pieces.append((k, r, end, x, y))
                y += lengths[end] - lengths[r] + gap
                col = max(col, width)
                r = end
        return cap_at, pieces

    area = sum(x[4][-1] * x[5] for x in strips) + sum(4 * x[3] ** 2 for x in caps)
    lo = hi = math.sqrt(area)
    best = layout(hi)
    while best is None:
        lo, hi = hi, hi * 1.25
        best = layout(hi)
    for _ in range(9):
        mid = (lo + hi) / 2
        trial = layout(mid)
        if trial is None:
            lo = mid
        else:
            best, hi = trial, mid

    cap_at, pieces = best
    uvs, conn, used = [], mesh.uv_conn.copy(), 0
    for k, r0, r1, x, y in pieces:
        _, c0, _, cols, lengths, width = strips[k]
        v = y + lengths[r0:r1 + 1] - lengths[r0]
        uu, vv = np.meshgrid(x + np.linspace(0, width, cols), v)
        uvs.append(np.stack([uu, vv], -1).reshape(-1, 2))
        per = (cols - 1) * 4
        conn[c0 + r0 * per:c0 + r1 * per] = used + _grid_uv(r1 - r0 + 1, cols)
        used += len(uvs[-1])
    for k, (u0, c0, sides, radius) in enumerate(caps):
        disc = mesh.uvs[u0:u0 + sides]
        mid = (disc.max(axis=0) + disc.min(axis=0)) / 2
        size = (disc.max(axis=0) - disc.min(axis=0)).max() / 2
        uvs.append((disc - mid) / size * radius + cap_at[k])
        conn[c0:c0 + sides] += used - u0
        used += sides
    mesh.uvs, mesh.uv_conn = np.concatenate(uvs) / hi, conn
    return mesh


def _grid(rows, cols, wrap_rows):
    """Quads of a rows x cols grid that wraps round in cols (and maybe rows)."""
    r = np.arange(rows if wrap_rows else rows - 1)[:, None]
    c = np.arange(cols)[None, :]
    v = lambda a, b: (a % rows) * cols + (b % cols)
    return np.stack(np.broadcast_arrays(v(r, c), v(r, c + 1), v(r + 1, c + 1), v(r + 1, c)), -1).reshape(-1)


def tube(p, n, b, radius, sides, flat=1.0, outline=None, along=None, caps=True, start=0.0):
    """Capped tube. radius is a number or one value per path point.

    flat scales the thickness along n, for the flattened strands of a braid.
    outline (m, 2) replaces the circle. along gives the V length of each ring.
    """
    rows = len(p)
    # start on the side facing away from n: that hides the UV seam inside the
    # rope, or underneath a cable on the ground
    a = math.pi + np.linspace(0, 2 * math.pi, sides, endpoint=False)
    rad = np.broadcast_to(np.asarray(radius, float), (rows,))
    ring = flat * np.cos(a)[None, :, None] * n[:, None] + np.sin(a)[None, :, None] * b[:, None]
    if outline is not None:
        ring = outline[None, :, :1] * n[:, None] + outline[None, :, 1:] * b[:, None]
    verts = (p[:, None] + ring * rad[:, None, None]).reshape(-1, 3)
    conn = _grid(rows, sides, False)
    # V runs at the same scale as U, so a texture never stretches with length
    size = float(rad.max())
    width = 2 * math.pi * size * math.sqrt((1 + flat * flat) / 2)
    along = _arc(p) if along is None else along
    uu, vv = np.meshgrid(np.linspace(0, 1, sides + 1), (along + start) / width)
    uvs = np.stack([uu, vv], -1).reshape(-1, 2)

    if not caps:
        return Mesh(verts, np.full(len(conn) // 4, 4), conn, uvs, _grid_uv(rows, sides + 1),
                    [(0, 0, rows, sides + 1, along, width)])

    # end caps: one n-gon each, with their own UV island at the same scale
    first = np.arange(sides)[::-1]
    last = (rows - 1) * sides + np.arange(sides)
    disc = np.stack([np.sin(a), -flat * np.cos(a)], -1)
    if outline is not None:
        disc = np.stack([outline[:, 1], -outline[:, 0]], -1)
    ends = [np.stack([-disc[:, 0], disc[:, 1]], -1)[::-1] * rad[0], disc * rad[-1]]
    nu, nc = len(uvs), len(conn)
    return Mesh(verts, np.concatenate([np.full(nc // 4, 4), [sides, sides]]),
                np.concatenate([conn, first, last]),
                np.concatenate([uvs] + [e / width + 0.5 for e in ends]),
                np.concatenate([_grid_uv(rows, sides + 1), nu + np.arange(2 * sides)]),
                [(0, 0, rows, sides + 1, along, width)],
                [(nu, nc, sides, float(rad[0])), (nu + sides, nc + sides, sides, float(rad[-1]))])


def _strand_frame(p, n, b, angle, offset):
    """Path and frame of something wound round p, its normal facing outwards."""
    out = np.cos(angle)[:, None] * n + np.sin(angle)[:, None] * b
    q = p + out * np.broadcast_to(np.asarray(offset, float), (len(p),))[:, None]
    t = _unit(np.gradient(q, axis=0))
    nn = _unit(out - t * (out * t).sum(axis=1, keepdims=True))
    return q, nn, np.cross(t, nn)


def _strand(p, n, b, angle, offset, radius, sides, flat=1.0):
    """Tube wound round the path at a given angle and distance from its centre."""
    return _strand_frame(p, n, b, angle, offset) + (radius, sides, flat)


def _twisted(radius, count, lay):
    """(strand radius, distance from centre) for strands that just touch.

    Strands lean over as they spiral, which makes them wider across the rope,
    so a tighter twist needs slimmer strands.
    """
    k = math.sin(math.pi / count)
    r = radius * k / (1 + k)
    for _ in range(20):
        off = radius - r
        r = off * k * math.cos(math.atan(2 * math.pi * off * math.cos(math.pi / count) / lay))
    return r * 0.995, radius - r * 0.995


def _braid(params):
    """Strand sizes for a braid: dict of each, half, r, flat, mid, lay, ends."""
    R = params['thickness'] / 2.0
    weave = params['weave']
    step = 4 if weave == 'twill' else 2
    each = max(step, int(round(params['carriers'] / 2.0 / step)) * step)
    ends = 2 if weave == 'basket' else 1
    lay = params['twist'] * params['thickness']
    flat, mid = 0.62, R * 0.8
    if each <= 4:
        flat = 0.5
    for _ in range(30):
        room = 2 * math.pi * mid / each * math.cos(math.atan(2 * math.pi * mid / lay))
        r = min(room * 0.47 / ends, R * 0.36)
        mid = 0.5 * mid + 0.5 * (R - 2.1 * r * flat)
    return dict(each=each, ends=ends, r=r, flat=flat, mid=mid, lay=lay)


def _body_spacing(params):
    """(distance between rings, rings' total face cost per ring)."""
    t, q, kind = params['thickness'], params['detail'], params['type']
    lay = params['twist'] * t
    if kind == 'rope_twisted':
        return lay / (9, 14, 22)[q], int(params['strands']) * (6, 10, 16)[q]
    if kind == 'rope_cablelaid':
        r, _ = _twisted(t / 2.0, int(params['strands']), lay)
        return 2 * r * 3.4 / (7, 10, 16)[q], int(params['strands']) * 3 * (5, 8, 12)[q]
    if kind == 'rope_braided':
        br = _braid(params)
        per = (3, 4, 7)[q] * (0.6 if params['weave'] == 'twill' else 1.0)
        return br['lay'] / (2 * br['each'] * per), 2 * br['each'] * br['ends'] * (4, 6, 10)[q]
    return {
        'cable_smooth':  (t * (0.8, 0.5, 0.3)[q], (8, 14, 24)[q]),
        'cable_twisted': (t * 4.0 / (8, 12, 18)[q], 2 * (8, 12, 18)[q]),
        'cable_conduit': (t * 0.36 / (4, 6, 8)[q], (10, 16, 28)[q]),
        'cable_steel':   (t * 5.5 / (10, 14, 20)[q], 37 * (4, 5, 6)[q]),
    }[kind]


def _link_res(params):
    return ((16, 5), (24, 8), (40, 14))[params['detail']]


def estimate_faces(params):
    if is_chain(params):
        around, sides = _link_res(params)
        return int(params['length'] / chain_dims(params)[1]) * around * sides
    step, per_ring = _body_spacing(params)
    return int(params['length'] / step) * per_ring


def _round_parts(params, path):
    """(arc lengths, [tube arguments]) for every strand of a rope or cable."""
    kind, t = params['type'], params['thickness']
    R, q = t / 2.0, params['detail']
    step, _ = _body_spacing(params)
    p = resample(path, step)
    _, n, b = frames(p)
    s = _arc(p)

    if kind == 'cable_smooth':
        return s, [(p, n, b, R, (8, 14, 24)[q])]

    if kind == 'cable_conduit':
        ribs = 0.5 + 0.5 * np.cos(2 * math.pi * s / (t * 0.36))
        return s, [(p, n, b, R * (0.86 + 0.14 * ribs ** 0.6), (10, 16, 28)[q])]

    hand = -1.0 if params['leftHanded'] else 1.0

    if kind in ('rope_twisted', 'cable_twisted', 'rope_cablelaid'):
        pair = kind == 'cable_twisted'
        strands = 2 if pair else int(params['strands'])
        lay = t * (4.0 if pair else params['twist'])
        r, offset = _twisted(R, strands, lay)
        spin = hand * 2 * math.pi * s / lay
        parts = []
        if strands > 3:                      # a heart strand fills the middle
            parts.append((p, n, b, (offset - r) * 0.98, 8))
        for k in range(strands):
            a = spin + 2 * math.pi * k / strands
            if kind != 'rope_cablelaid':
                parts.append(_strand(p, n, b, a, offset, r, (8, 12, 18)[q] if pair else (6, 10, 16)[q]))
                continue
            # each strand is itself a small 3-strand rope, twisted the other way
            c, cn, cb = _strand_frame(p, n, b, a, offset)
            small_lay = 2 * r * 3.4
            r2, off2 = _twisted(r, 3, small_lay)
            for w in range(3):
                wa = -hand * 2 * math.pi * s / small_lay + w * 2 * math.pi / 3
                parts.append(_strand(c, cn, cb, wa, off2, r2, (5, 8, 12)[q]))
        return s, parts

    if kind == 'rope_braided':
        br = _braid(params)
        each, ends, r, mid, flat = br['each'], br['ends'], br['r'], br['mid'], br['flat']
        spin = hand * 2 * math.pi * s / br['lay']
        cross = spin * each / math.pi        # goes up by 1 at each crossing
        lift = r * flat * 1.08
        if params['weave'] == 'twill':
            over = lambda m: np.clip(math.sqrt(2) * np.cos(math.pi / 2 * (m - 0.5)), -1, 1)
        else:
            over = lambda m: np.cos(math.pi * m)
        sides = (4, 6, 10)[q]
        # core, so nothing shows through the gaps
        parts = [(p, n, b, max(mid - lift - r * flat, R * 0.15) * 0.97, 8)]
        fan = 2 * r * 1.03 / mid / math.cos(math.atan(2 * math.pi * mid / br['lay']))
        for k in range(each):
            for e in range(ends):
                a = 2 * math.pi * k / each + (e - (ends - 1) / 2.0) * fan
                parts.append(_strand(p, n, b, a + spin, mid + lift * over(cross + 2 * k), r, sides, flat))
                parts.append(_strand(p, n, b, a - spin, mid - lift * over(2 * k - cross), r, sides, flat))
        return s, parts

    # steel wire rope: 6 strands of 6 wires round a core, strands laid the
    # opposite way to the wires, as real regular-lay rope is
    lay = t * 5.5
    rs = R / 3.0
    rw = rs / 3.0
    sides = (4, 5, 6)[q]
    parts = [(p, n, b, rs, 8)]
    for k in range(6):
        a = hand * 2 * math.pi * s / lay + k * math.pi / 3
        c, cn, cb = _strand_frame(p, n, b, a, R - rs)
        for w in range(6):
            wa = -hand * 2 * math.pi * s / (lay * 0.7) + w * math.pi / 3
            parts.append(_strand(c, cn, cb, wa, rs - rw, rw, sides))
    return s, parts


def _slice(args, a, b, s):
    """One strand's tube between two rings. Cut ends match exactly."""
    args = list(args)
    for k in range(3):
        args[k] = args[k][a:b + 1]
    if np.ndim(args[3]):
        args[3] = args[3][a:b + 1]
    return tube(*args, start=float(s[a]))


def tie_knots(params, path, fits):
    """Run the rope through its knots.

    Returns strands, each a list of (points, owner): owner is None for plain
    rope or the index of the knot. A reef knot ends one strand and starts
    the next.
    """
    strands, current = [], []
    path = resample(path, params['thickness'] * 0.2)
    s = _arc(path)
    done = 0.0
    for index, f in enumerate(fits):
        if FITTINGS[f['kind']]['group'] != 'knot':
            continue
        knot = KNOTS[f['kind']]
        want = knot['span'] * f['size']
        # ends of the gap: that far apart in a straight line, even on a bend
        lo, hi = want / 2, want
        at = lambda h: _sample(path, s, np.clip([f['s'] - h, f['s'] + h], 0, s[-1]))
        for _ in range(30):
            mid = (lo + hi) / 2
            a, b = at(mid)
            if np.linalg.norm(b - a) < want:
                lo = mid
            else:
                hi = mid
        a, b = at(hi)
        x = _unit(b - a)
        up = np.array([0.0, 1, 0]) if abs(x[1]) < 0.9 else np.array([1.0, 0, 0])
        y = _unit(up - x * up.dot(x))
        z = np.cross(x, y)
        roll = f['roll']
        y, z = y * math.cos(roll) + z * math.sin(roll), z * math.cos(roll) - y * math.sin(roll)
        tied = [(a + b) / 2 + (q * f['size']) @ np.stack([x, y, z]) for q in knot['paths']]
        before = (s > done) & (s < f['s'] - hi - params['thickness'] * 0.1)
        if before.any():
            current.append((path[before], None))
        current.append((tied[0], index))
        if len(tied) > 1:
            strands.append(current)
            current = [(tied[1][::-1], index)]
        done = f['s'] + hi + params['thickness'] * 0.1
    rest = s > done if done else s >= 0
    if rest.sum() > 1:
        current.append((path[rest], None))
    strands.append(current)
    return strands


def _round_mesh(params, path, fits=()):
    """(main Mesh, {fitting index: Mesh}) for a rope or cable with its knots."""
    t = params['thickness']
    main, knots = [], {}
    for pieces in tie_knots(params, path, fits):
        joined = resample(np.concatenate([q for q, _ in pieces]), t * 0.15)
        s = _arc(joined)
        # where each piece ends, in arc length along the joined strand
        marks = [_arc(np.concatenate([q for q, _ in pieces[:k + 1]]))[-1] for k in range(len(pieces))]
        marks = np.array(marks) * (s[-1] / marks[-1])
        if len(pieces) > 1:                 # ease each join, where directions may differ
            w = np.zeros(len(s))
            for m in marks[:-1]:
                w = np.maximum(w, np.clip(1.3 - np.abs(s - m) / t, 0, 1))
            for _ in range(25):
                lap = np.zeros_like(joined)
                lap[1:-1] = joined[:-2] - 2 * joined[1:-1] + joined[2:]
                joined = joined + 0.4 * w[:, None] * lap
        arcs, parts = _round_parts(params, joined)
        marks = marks * (arcs[-1] / marks[-1])
        rings = [0] + [int(np.argmin(np.abs(arcs - m))) for m in marks]
        rings[-1] = len(arcs) - 1
        for (_, owner), a, b in zip(pieces, rings, rings[1:]):
            if b > a:
                into = main if owner is None else knots.setdefault(owner, [])
                into += [_slice(args, a, b, arcs) for args in parts]
    return Mesh.join(main), {k: Mesh.join(v) for k, v in knots.items()}


def _curb_twist(verts, half):
    """A quarter turn end to end, so every link can lie the same way up."""
    a = np.clip(verts[:, 0] / half, -1, 1) * math.pi / 4
    y, z = verts[:, 1], verts[:, 2]
    return np.stack([verts[:, 0], y * np.cos(a) - z * np.sin(a), y * np.sin(a) + z * np.cos(a)], -1)


def link_template(params, dims=None):
    """One link along X, centred, lying in the XY plane."""
    kind = params['type']
    t, pitch, width = dims or chain_dims(params)
    r = t / 2.0
    around, sides = _link_res(params)

    if kind == 'chain_ball':
        m = max(sides, 6)
        a = np.linspace(0, math.pi, m + 1)
        a[0], a[-1] = 0.12, math.pi - 0.12
        x = -r * np.cos(a)
        prof = r * np.sin(a)
        p = np.c_[x, np.zeros(m + 1), np.zeros(m + 1)]
        n = np.tile([0.0, 1.0, 0.0], (m + 1, 1))
        b = np.tile([0.0, 0.0, 1.0], (m + 1, 1))
        rod = np.array([[r * 0.9, 0, 0], [pitch - r * 0.9, 0, 0]])
        return Mesh.join([tube(p, n, b, prof, m + 4), tube(rod, n[:2], b[:2], r * 0.28, 6)])

    # centre of wire at the link's end, with a little play so bends don't bind
    half = (pitch + t * 1.10) / 2.0
    rw = min((width - t) / 2.0, half)
    flat = half - rw
    arc = math.pi * rw
    total = 2 * arc + 4 * flat
    # rings: evenly spread, starting at the middle of one side
    u = np.linspace(0, total, around, endpoint=False)
    c = np.zeros((around, 3))
    tan = np.zeros((around, 3))
    for k, x in enumerate(u):
        if x < flat:
            c[k], tan[k] = (x, -rw, 0), (1, 0, 0)
        elif x < flat + arc:
            a = (x - flat) / rw - math.pi / 2
            c[k] = (flat + rw * math.cos(a), rw * math.sin(a), 0)
            tan[k] = (-math.sin(a), math.cos(a), 0)
        elif x < 3 * flat + arc:
            c[k], tan[k] = (flat - (x - flat - arc), rw, 0), (-1, 0, 0)
        elif x < 3 * flat + 2 * arc:
            a = (x - 3 * flat - arc) / rw + math.pi / 2
            c[k] = (-flat + rw * math.cos(a), rw * math.sin(a), 0)
            tan[k] = (-math.sin(a), math.cos(a), 0)
        else:
            c[k], tan[k] = (-flat + (x - 3 * flat - 2 * arc), -rw, 0), (1, 0, 0)
    z = np.tile([0.0, 0.0, 1.0], (around, 1))
    side = np.cross(z, tan)
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ring = np.cos(a)[None, :, None] * side[:, None] + np.sin(a)[None, :, None] * z[:, None]
    # tan x side = z, so this winding faces outwards
    verts = (c[:, None] + ring * r).reshape(-1, 3)
    conn = _grid(around, sides, True)
    # whole number of repeats round the link, so a tiling texture meets itself
    width = math.pi * t
    repeats = max(1, int(round(total / width)))
    uu, vv = np.meshgrid(np.linspace(0, 1, sides + 1), np.linspace(0, repeats, around + 1))
    link = Mesh(verts, np.full(len(conn) // 4, 4), conn,
                np.stack([uu, vv], -1).reshape(-1, 2), _grid_uv(around + 1, sides + 1),
                [(0, 0, around + 1, sides + 1, np.linspace(0, total, around + 1), width)])

    if kind == 'chain_stud':
        ys = np.array([-rw, -rw * 0.55, 0, rw * 0.55, rw])
        bar = np.c_[np.zeros(5), ys, np.zeros(5)]
        link = Mesh.join([link, tube(bar, np.tile([0.0, 0, 1], (5, 1)), np.tile([1.0, 0, 0], (5, 1)),
                                     r * np.array([0.95, 0.7, 0.6, 0.7, 0.95]), sides)])
    if kind == 'chain_curb':
        link.verts = _curb_twist(link.verts, half)
    return link


def link_matrices(params, path):
    """Position and rotation of every link: (n, 3) centres, (n, 3, 3) axes."""
    t, pitch, _ = chain_dims(params)
    length = float(_arc(path)[-1])
    want = max(1, int(round((length - 2 * t) / pitch)))
    fine = resample(path, pitch / 12.0)
    pts = fine.tolist()
    # walk the path with rigid links: every joint exactly one pitch from the last
    joints = [pts[0]]
    i = 0
    while len(joints) <= want:
        a = joints[-1]
        while i < len(pts) and math.dist(pts[i], a) < pitch:
            i += 1
        if i == len(pts):
            # last link runs straight on past the end of the path
            v = _unit(fine[-1] - fine[-2])
            joints.append((np.asarray(a) + v * pitch).tolist())
            break
        lo, hi = np.asarray(pts[i - 1]), np.asarray(pts[i])
        x, y = 0.0, 1.0
        for _ in range(20):
            m = (x + y) / 2
            if np.linalg.norm(lo + (hi - lo) * m - a) < pitch:
                x = m
            else:
                y = m
        joints.append((lo + (hi - lo) * y).tolist())
    j = np.array(joints)
    c = (j[1:] + j[:-1]) / 2
    ax = _unit(j[1:] - j[:-1])
    if len(c) > 1:
        _, n, _ = frames(c)
    else:
        up = np.array([0.0, 1, 0]) if abs(ax[0][1]) < 0.9 else np.array([1.0, 0, 0])
        n = up[None]
    n = _unit(n - ax * (n * ax).sum(axis=1, keepdims=True))
    b = np.cross(ax, n)
    k = np.arange(len(c))
    step = 0.0 if params['type'] == 'chain_curb' else math.pi / 2
    first = math.pi / 2 if params['type'] == 'chain_curb' else math.pi / 4
    roll = first + k * step
    if params['messy'] > 0:
        rng = np.random.default_rng(int(params['seed']) + 991)
        roll = roll + params['messy'] * 0.35 * wander(k * pitch, pitch * 9, rng)
    y = np.cos(roll)[:, None] * n + np.sin(roll)[:, None] * b
    return c, np.stack([ax, y, np.cross(ax, y)], 1)


def place_links(params, path):
    """(template, centres, axes), with ground links lifted clear of the floor."""
    link = link_template(params)
    c, axes = link_matrices(params, path)
    if params['pattern'] in GROUND_PATTERNS:
        low = (link.verts @ axes[:, :, 1].T).min(axis=0) + c[:, 1]
        c[:, 1] -= np.minimum(low, 0.0)
    return link, c, axes


def build_mesh(params, path, fits=()):
    """Everything but the hook.

    Returns (main Mesh, [(fitting, Mesh)], number of links).
    """
    est = estimate_faces(params)
    if est > MAX_FACES:
        raise RopeGenError('That would be about %.1f million faces. Use a lower detail, '
                           'a shorter length or a thicker size.' % (est / 1e6))
    if is_chain(params):
        link, c, axes = place_links(params, path)
        swapped = link_fittings(params, fits, len(c))
        keep = np.array([k not in swapped for k in range(len(c))])
        extras = [(f, _place(fitting_link(params, f), c[k], axes[k])) for k, f in sorted(swapped.items())]
        if params['pattern'] in GROUND_PATTERNS:
            for _, m in extras:
                m.verts[:, 1] -= min(m.verts[:, 1].min(), 0.0)
        c, axes = c[keep], axes[keep]
        verts = (np.einsum('vi,kij->kvj', link.verts, axes) + c[:, None]).reshape(-1, 3)
        main, links = link.repeated(verts, len(c)), len(c) + len(extras)
        knots = {}
    else:
        main, knots = _round_mesh(params, path, fits)
        extras, links = [], 0
    for k, f in enumerate(fits):
        if k in knots:
            extras.append((f, knots[k]))
        elif FITTINGS[f['kind']]['group'] == 'round':
            extras.append((f, round_fitting(params, path, f)))
    if params['uvMode'] == 'unique':
        pack_uvs(main)
        for _, m in extras:
            pack_uvs(m)
    return main, extras, links


# ── joiners ──────────────────────────────────────────────────────────────────

def _place(mesh, centre, axes):
    mesh.verts = mesh.verts @ axes + centre
    return mesh


def link_fittings(params, fits, count):
    """{link index: fitting} for the links that get replaced."""
    out = {}
    pitch = chain_dims(params)[1]
    for f in fits:
        if FITTINGS[f['kind']]['group'] == 'link':
            k = min(max(int(round(f['s'] / pitch - 0.5)), 0), count - 1)
            out.setdefault(k, f)
    return out


# Outlines of the joiners: (along, radius), in rope thicknesses, left to
# right. They start and finish just clear of the rope, so it runs through.
def _profile(kind):
    lip = 0.53
    if kind == 'tape':
        pts = [(-1.3, lip)]
        for k in range(5):                  # overlapping turns
            x = -1.3 + k * 0.52
            pts += [(x, 0.57), (x + 0.5, 0.545)]
        return [pts + [(1.3, 0.545), (1.3, lip)]]
    if kind == 'sleeve':
        return [[(-2.25, lip), (-2.25, 0.56), (-1.9, 0.57), (-1.5, 0.65), (-1.2, 0.68), (0, 0.67),
                 (1.2, 0.68), (1.5, 0.65), (1.9, 0.57), (2.25, 0.56), (2.25, lip)]]
    if kind == 'ferrule':
        pts = [(-1.2, lip), (-1.2, 0.66), (-1.1, 0.74)]
        for x in (-0.5, 0.5):               # crimped in two places
            pts += [(x - 0.28, 0.74), (x - 0.18, 0.64), (x + 0.18, 0.64), (x + 0.28, 0.74)]
        return [pts + [(1.1, 0.74), (1.2, 0.66), (1.2, lip)]]
    if kind == 'coupling':
        end = [(-1.8, lip), (-1.8, 0.66), (-1.7, 0.74), (-0.66, 0.74), (-0.66, lip)]
        return [end, [(-x, r) for x, r in end[::-1]]]
    if kind == 'plug':
        relief = [(-3.7, lip), (-3.7, 0.60)]
        for k in range(4):                  # bendy ribbed strain relief
            x = -3.6 + k * 0.36
            relief += [(x, 0.60 + 0.04 * k), (x + 0.05, 0.70 + 0.04 * k), (x + 0.2, 0.70 + 0.04 * k),
                       (x + 0.25, 0.60 + 0.04 * k)]
        left = relief + [(-2.15, 0.80), (-1.9, 0.98), (-0.12, 1.02), (-0.06, 0.98), (-0.06, lip)]
        right = [(0.0, lip), (0.0, 1.06), (0.08, 1.12), (0.7, 1.12), (0.8, 1.03), (1.9, 0.98)]
        return [left, right + [(-x, r) for x, r in relief[::-1]]]
    return []


def round_fitting(params, path, f):
    """Something that goes round the rope, following any bend in it."""
    kind, size, q = f['kind'], f['size'], params['detail']
    half = f['half']
    inner = params['thickness'] * 0.53 / size     # the hole never gets smaller than the rope
    s = _arc(path)
    fine = np.linspace(max(f['s'] - half * 1.1, 0), min(f['s'] + half * 1.1, s[-1]), 81)
    p = _sample(path, s, fine)
    t, n, b = frames(p)

    def ring(x):
        """Path and frame at distances x (cm) from the middle."""
        at = np.asarray(x, float) + f['s']
        return tuple(np.stack([np.interp(at, fine, v[:, k]) for k in range(3)], -1) for v in (p, n, b))

    sides = (10, 16, 28)[q]
    if kind == 'whipping':
        wire = 0.05
        turns = int((2 * half / size - 0.1) / (2 * wire * 1.02))
        a = np.linspace(0, turns * 2 * math.pi, turns * (8, 12, 18)[q] + 1)
        x = np.linspace(-half + wire * size, half - wire * size, len(a))
        base = ring(x)
        return tube(*_strand_frame(base[0], _unit(base[1]), _unit(base[2]), a, (inner + wire) * size),
                    wire * size, (4, 6, 8)[q])

    parts = []
    for profile in _profile(kind):
        x = np.array([v[0] for v in profile]) * size
        r = np.maximum([v[1] for v in profile], inner) * size
        parts.append(tube(*ring(x), r, sides, along=_arc(np.c_[x, r, 0 * x]), caps=False))
    if kind == 'coupling':                        # the nut in the middle
        prof = [(-0.6, inner), (-0.6, 0.92), (-0.5, 1.06), (0.5, 1.06), (0.6, 0.92), (0.6, inner)]
        x = np.array([v[0] for v in prof]) * size
        r = np.array([v[1] for v in prof]) * size
        parts.append(tube(*ring(x), r, 6, along=_arc(np.c_[x, r, 0 * x]), caps=False))
    if kind == 'box':
        # a rigid box: straight, whatever the cable does inside it
        mid, ax = ring([0.0])[0][0], _unit(ring([half])[0][0] - ring([-half])[0][0])
        up = np.array([0.0, 1, 0]) if abs(ax[1]) < 0.9 else n[40]      # flat side down
        up = up - ax * up.dot(ax)
        up /= np.linalg.norm(up)
        side = np.cross(ax, up)
        c = 0.22                                  # rounded corners
        corner = np.linspace(0, math.pi / 2, (2, 3, 5)[q])
        outline = []
        for k, (hy, hz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            a = corner + k * math.pi / 2
            outline.append(np.stack([hy * (0.95 - c) + c * np.cos(a), hz * (1.55 - c) + c * np.sin(a)], -1))
        outline = np.concatenate(outline)
        x = np.array([-1.95, -1.85, 0.70, 0.74, 0.78, 1.85, 1.95]) * size
        scale = np.array([0.93, 1.0, 1.0, 0.97, 1.0, 1.0, 0.93]) * size
        parts.append(tube(mid + x[:, None] * ax, np.tile(up, (7, 1)), np.tile(side, (7, 1)), scale,
                          len(outline), outline=outline))
        for way in (-1, 1):                       # cable glands
            prof = [(1.9, 0.9), (2.3, 0.9), (2.36, 0.8), (2.7, 0.74), (2.8, 0.64), (2.8, inner)]
            prof = prof if way > 0 else [(-x, r) for x, r in prof[::-1]]
            x = np.array([v[0] for v in prof]) * size
            r = np.array([v[1] for v in prof]) * size
            parts.append(tube(*ring(x), r, sides, along=_arc(np.c_[x, r, 0 * x]), caps=False))
    return Mesh.join(parts)


def fitting_link(params, f):
    """A quick link or shackle, the size of the link it replaces."""
    t, pitch, width = chain_dims(params)
    r, sides = t / 2.0, (6, 10, 16)[params['detail']]
    half = (pitch + t * 1.10) / 2.0
    rw = min((width - t) / 2.0, half)

    def bar(points, radius, n_sides=sides):
        p = np.asarray(points, float)
        z = np.tile([0.0, 0, 1], (len(p), 1))
        tan = _unit(np.gradient(p, axis=0))
        return tube(p, z, np.cross(tan, z), radius, n_sides)

    if f['kind'] == 'quicklink':
        # same shape as its neighbours, but a stud link loses its bar
        kind = 'chain_short' if params['type'] == 'chain_stud' else params['type']
        plain = link_template(dict(params, type=kind), (t, pitch, width))
        # a screwed sleeve over the opening, on one side
        x = np.array([-0.75, -0.65, 0.65, 0.75]) * t
        nut = tube(np.c_[x, np.full(4, rw), 0 * x], np.tile([0.0, 0, 1], (4, 1)), np.tile([0.0, -1, 0], (4, 1)),
                   np.array([0.72, 0.84, 0.84, 0.72]) * t, 6)
        if params['type'] == 'chain_curb':
            nut.verts = _curb_twist(nut.verts, half)
        return Mesh.join([plain, nut])

    # shackle: a U, with a pin across its open end
    a = np.linspace(-math.pi / 2, math.pi / 2, (9, 13, 21)[params['detail']])
    bow = np.c_[half - rw + rw * np.cos(a), rw * np.sin(a), 0 * a]
    leg = np.linspace(-half, half - rw, 6)[:-1]
    bow = np.concatenate([np.c_[leg, np.full(5, -rw), 0 * leg], bow, np.c_[leg[::-1], np.full(5, rw), 0 * leg]])
    parts = [bar(bow, r)]
    over = rw + 1.15 * t
    for y in (-rw, rw):                           # eyes the pin goes through
        e = np.array([-0.55, -0.45, 0.45, 0.55]) * t + y
        parts.append(bar(np.c_[np.full(4, -half), e, 0 * e], np.array([0.75, 0.88, 0.88, 0.75]) * t))
    parts.append(bar([(-half, -over + 0.3 * t, 0), (-half, 0, 0), (-half, over, 0)], r * 0.92))
    parts.append(bar([(-half, -over, 0), (-half, -over + 0.35 * t, 0)], 0.85 * t, 6))
    mesh = Mesh.join(parts)
    if params['type'] == 'chain_curb':
        mesh.verts = _curb_twist(mesh.verts, half)
    return mesh


def hook_mesh(params):
    """Wall plate, peg and upturned tip, sized to suit the hook settings."""
    r = params['hookDiameter'] / 2.0
    w = max(params['hookWidth'], body_diameter(params)) + r
    sweep = np.linspace(0, math.pi / 2, 10)
    bend = r * 1.6
    x = np.concatenate([[-w / 2 - r], np.linspace(-w / 2, w / 2, 8),
                        w / 2 + bend * np.sin(sweep[1:]), [w / 2 + bend]])
    y = np.concatenate([[0], np.zeros(8), bend * (1 - np.cos(sweep[1:])), [bend + 2.2 * r]])
    p = np.c_[x, y, np.zeros(len(x))]
    _, n, b = frames(p)
    rad = np.full(len(p), r)
    rad[-1] = r * 0.85
    peg = tube(p, n, b, rad, 20)
    plate_x = -w / 2 - r
    q = np.array([[plate_x - r * 0.6, 0, 0], [plate_x, 0, 0]])
    plate = tube(q, np.tile([0.0, 1, 0], (2, 1)), np.tile([0.0, 0, 1], (2, 1)), r * 2.6, 28)
    return Mesh.join([peg, plate])
