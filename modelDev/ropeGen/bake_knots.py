"""bake_knots -- ties and tightens the knots, and writes ropeGen_knots.py.

    mayapy modelDev/ropeGen/bake_knots.py

Only needed when adding or changing a knot; the tool itself just reads the
result. Each knot starts as a loose mathematical curve with the right
crossings. Its ends are then pulled apart, with the rope unable to pass
through itself or bend too sharply, until it jams: the same as tying one.
Rope diameter is 1 throughout, and the rope runs along X.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ropeGen_core as core

STEP = 0.2          # spacing of points along the rope
BEND = 0.85         # tightest bend radius
NEAR = 1.4          # closer than this along the rope, touching is just bending


def _even(p):
    return core.resample(np.asarray(p, float), STEP)


def _opened(curve, scale, depth=1.0):
    """Open a closed knot at its outermost point and lead the ends off along X.

    Each end turns back over its own side, so the two never cross each other.
    """
    t = np.linspace(0, 2 * math.pi, 1600)
    p = curve(t) * [scale, scale, scale * depth]
    p = np.stack([p[:, 1], p[:, 0], p[:, 2]], -1)      # outermost point is now at the top
    i, j = 0, len(p) - 1
    while abs(p[i, 0]) < 2.2:
        i += 1
    while abs(p[j, 0]) < 2.2:
        j -= 1
    p = p[i:j + 1]

    def lead(q):
        side = 1.0 if q[0] > 0 else -1.0
        y, z = q[1], q[2]
        return [[side * x, y + h, z] for x, h in ((16, 3.4), (12, 3.4), (8, 3.4), (4, 3.4), (2.2, 3.2),
                                                  (1.1, 2.4), (0.9, 1.4), (1.3, 0.6))]
    return _even(np.concatenate([lead(p[0]), p[::6], lead(p[-1])[::-1]]))


def torus(q):
    return lambda t: np.stack([(2 + np.cos(q * t)) * np.cos(2 * t), (2 + np.cos(q * t)) * np.sin(2 * t),
                               np.sin(q * t)], -1)


def figure_eight(t):
    return np.stack([(2 + np.cos(2 * t)) * np.cos(3 * t), (2 + np.cos(2 * t)) * np.sin(3 * t),
                     np.sin(4 * t)], -1)


def reef():
    """Two hooked bights. Standing ends on the axis, short tails beside them.

    Each rope goes under, over, under the other, round, and back the same way.
    """
    def half(flip):
        side = [(-16.0, 1.6, 0.0), (-9.0, 1.6, 0.4), (-4.5, 1.5, 1.2), (0.0, 3.0, -1.2), (3.2, 4.0, 0.6)]
        pts = [(x, -w, z) for x, w, z in side] + [(5.2, -2.2, 1.2), (5.6, 0.0, 1.2), (5.2, 2.2, 1.2)]
        pts += [(x, w, z) for x, w, z in side[:0:-1]] + [(-14.0, 3.0, 0.2)]
        p = np.array(pts, float)
        if flip:
            p = p * [-1, 1, -1]
        return _even(p)
    return [half(False), half(True)]


def tighten(strands, held, limit=6000):
    """Shorten the rope a little at a time until it can't get any shorter.

    strands: list of paths. held: (strand, end 0 or -1) that stay put, apart
    from easing onto the axis; other ends are loose.
    """
    history = []
    for step in range(limit + 60):
        settling = step >= limit              # finish with no tension, just clearance
        p = np.concatenate(strands)
        n = len(p)
        which = np.concatenate([np.full(len(s), k) for k, s in enumerate(strands)])
        start = np.cumsum([0] + [len(s) for s in strands])
        rest = np.concatenate([np.linalg.norm(np.diff(s, axis=0), axis=1) for s in strands]).mean()
        if not settling:
            rest *= 0.996
        i, j = np.triu_indices(n, 1)
        near = ((p[i] - p[j]) ** 2).sum(axis=1) < 1.6 ** 2
        i, j = i[near], j[near]
        ok = (which[i] != which[j]) | ((j - i) * STEP > NEAR)
        i, j = i[ok], j[ok]
        joined = np.flatnonzero(which[1:] == which[:-1])
        edges = [joined[joined % 2 == k] for k in (0, 1)]
        k = int(round(1.2 / STEP))
        span = np.flatnonzero(which[k:] == which[:-k])
        chord = 2 * BEND * math.sin(1.2 / (2 * BEND))
        mid = np.flatnonzero(which[2:] == which[:-2]) + 1
        ends = [start[s] if e == 0 else start[s + 1] - 1 for s, e in held]
        # the rope's own ends ease onto the axis; a reef's tails, beside them
        anchors = p[ends].copy()
        for a, (_, e) in zip(anchors, held):
            beside = 1.7 * np.sign(a[1]) if len(strands) > 1 and e == -1 else 0.0
            a[1] += (beside - a[1]) * 0.01
            a[2] *= 0.99
        before = p.copy()
        for _ in range(12):
            lap = np.zeros_like(p)
            lap[mid] = p[mid - 1] - 2 * p[mid] + p[mid + 1]
            p += 0.10 * lap
            v = p[span + k] - p[span]
            dist = np.linalg.norm(v, axis=1, keepdims=True)
            c = v * (0.25 * np.maximum(chord - dist, 0) / np.maximum(dist, 1e-9))
            np.add.at(p, span + k, c)
            np.add.at(p, span, -c)
            for e in edges:
                v = p[e + 1] - p[e]
                dist = np.linalg.norm(v, axis=1, keepdims=True)
                c = v * (0.5 * (dist - rest) / np.maximum(dist, 1e-9))
                p[e] += c
                p[e + 1] -= c
            v = p[i] - p[j]
            d2 = (v * v).sum(axis=1)
            hit = d2 < 1.04 ** 2
            if hit.any():
                dist = np.sqrt(d2[hit])
                c = v[hit] * (0.5 * (1.04 - dist) / np.maximum(dist, 1e-6))[:, None]
                idx = np.concatenate([i[hit], j[hit]])
                cnt = np.maximum(np.bincount(idx, minlength=n), 1)
                for a in range(3):
                    p[:, a] += 1.4 * np.bincount(idx, np.concatenate([c[:, a], -c[:, a]]), n) / cnt
            p[ends] = anchors
        assert np.abs(p - before).max() < 0.45, 'moved too fast: it may have passed through itself'
        strands = [_even(p[start[s]:start[s + 1]]) for s in range(len(strands))]
        length = sum(core._arc(s)[-1] for s in strands)
        history.append(length)
        if not settling and step > 600 and history[-100] - length < 0.05:
            return tighten_finish(strands, held, tighten), step
    return strands, step


def tighten_finish(strands, held, solver):
    return solver(strands, held, limit=0)[0]


def clearance(strands):
    """Smallest gap between passes, in diameters (1 = just touching)."""
    fine = [core.resample(s, 0.05) for s in strands]
    p = np.concatenate(fine)
    which = np.concatenate([np.full(len(s), k) for k, s in enumerate(fine)])
    i, j = np.triu_indices(len(p), 1)
    ok = (which[i] != which[j]) | ((j - i) * 0.05 > NEAR)
    return float(np.linalg.norm(p[i[ok]] - p[j[ok]], axis=1).min())


def trimmed(strands):
    """Cut off the straight leads and centre the knot, its ends on the X axis."""
    p = np.concatenate(strands)
    which = np.concatenate([np.full(len(s), k) for k, s in enumerate(strands)])
    i, j = np.triu_indices(len(p), 1)
    ok = ((which[i] != which[j]) | ((j - i) * STEP > NEAR)) & (((p[i] - p[j]) ** 2).sum(axis=1) < 1.12 ** 2)
    busy = np.unique(np.concatenate([i[ok], j[ok]]))      # where it touches itself
    lead = int(round(1.0 / STEP))
    first = max(busy.min() - lead, 0)
    last = min(busy.max() + lead, len(p) - 1)
    if len(strands) == 1:
        a, b = p[first], p[last]
        out = [strands[0][first:last + 1]]
    else:
        # two ropes: standing ends are the first point of each
        second = len(strands[0])
        first = max(busy[busy < second].min() - lead, 0)
        last = max(busy[busy >= second].min() - second - lead, 0)
        tail = int(round(1.6 / STEP))
        out = [strands[0][first:busy[busy < second].max() + tail],
               strands[1][last:busy[busy >= second].max() - second + tail]]
        a, b = out[0][0], out[1][0]
    x = (b - a) / np.linalg.norm(b - a)
    middle = np.concatenate(out).mean(axis=0) - (a + b) / 2
    y = middle - x * middle.dot(x)
    y = y / np.linalg.norm(y) if np.linalg.norm(y) > 0.05 else np.cross([0, 0, 1.0], x)
    y /= np.linalg.norm(y)
    turn = np.stack([x, y, np.cross(x, y)])
    return [(s - (a + b) / 2) @ turn.T for s in out], float(np.linalg.norm(b - a))


KNOTS = [
    ('overhand', lambda: [_opened(torus(3), 2.6, 1.3)]),
    ('double', lambda: [_opened(torus(5), 3.4, 1.3)]),
    ('barrel', lambda: [_opened(torus(7), 4.2, 1.3)]),
    ('eight', lambda: [_opened(figure_eight, 3.6, 1.2)]),
    ('reef', reef),
]


def main():
    lines = ['"""ropeGen_knots -- tightened knot shapes. Written by bake_knots.py: do not edit.',
             '', 'Rope diameter is 1, running along X, centred on the origin.',
             'span: length of rope-line taken up; paths: the rope\'s centreline inside it.', '"""', '', 'KNOTS = {']
    for name, make in KNOTS:
        loose = make()
        print(name, 'loose clearance %.2f, length %.1f' % (clearance(loose), sum(core._arc(s)[-1] for s in loose)))
        out, moved = tighten(loose, [(0, 0), (0, -1)] if len(loose) == 1 else [(0, 0), (1, 0), (0, -1), (1, -1)])
        out, span = trimmed(out)
        p = np.concatenate(out)
        print('   %d steps, clearance %.3f, span %.2f, radius %.2f, rope used %.1f' % (
            moved, clearance(out), span, np.hypot(p[:, 1], p[:, 2]).max() + 0.5, sum(core._arc(s)[-1] for s in out)))
        lines.append("    %r: dict(span=%.4f, paths=[" % (name, span))
        for s in out:
            lines.append('        [' + ',\n         '.join(
                ', '.join('(%.3f, %.3f, %.3f)' % tuple(q) for q in s[a:a + 4]) for a in range(0, len(s), 4)) + '],')
        lines.append('    ]),')
    lines += ['}', '']
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ropeGen_knots.py'), 'w') as f:
        f.write('\n'.join(lines))


if __name__ == '__main__':
    main()
