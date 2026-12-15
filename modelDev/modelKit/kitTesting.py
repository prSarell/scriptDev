"""kitTesting -- starts Maya headless and holds the checks the procedural tools share. Not shipped."""
import os
import sys
import time
import traceback

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.dont_write_bytecode = True
from PySide6 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds
import numpy as np

MODEL_DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(MODEL_DEV, d) for d in ('modelKit', 'panelGen', 'frameGen')]
jobs, results = {}, []


def _script_job(**k):                        # Maya only sends events with its own window open
    if 'event' in k:
        key = max(jobs or [0]) + 1
        jobs[key] = k['event']
        return key
    if 'exists' in k:
        return k['exists'] in jobs
    jobs.pop(k['kill'], None)


cmds.scriptJob = _script_job


def check(name, ok, note=''):
    results.append(bool(ok))
    print('%s  %s  %s' % ('PASS' if ok else 'FAIL', name, note))
    sys.stdout.flush()


def select(*nodes):
    cmds.select(*nodes) if nodes else cmds.select(clear=True)
    for name, job in list(jobs.values()):
        if name == 'SelectionChanged':
            job()


def wait(seconds=1.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def facets(faces, name='shape'):
    made = [cmds.polyCreateFacet(p=[tuple(map(float, q)) for q in f], ch=False)[0] for f in faces]
    node = cmds.polyUnite(made, ch=False, name=name)[0] if len(made) > 1 else made[0]
    cmds.polyMergeVertex(node, d=0.001, ch=False)
    return cmds.ls(node, long=True)[0]


def uprights(plan, h, name='shape'):
    """A solid from an outline of (x, z) points, going clockwise seen from above."""
    n = len(plan)
    out = [[(*plan[i][:1], 0, plan[i][1]), (plan[(i + 1) % n][0], 0, plan[(i + 1) % n][1]),
            (plan[(i + 1) % n][0], h, plan[(i + 1) % n][1]), (plan[i][0], h, plan[i][1])] for i in range(n)]
    return facets(out + [[(x, h, z) for x, z in plan], [(x, 0, z) for x, z in plan][::-1]], name)


def uv_trouble(meshes):
    """(shells, pairs whose boxes overlap, faces turned over) for some meshes sharing one UV space."""
    import panelGen_core
    from panelGen_surface import components, cross2
    m = panelGen_core.join(meshes)
    start = np.cumsum(m.counts) - m.counts
    shell = components(len(m.uvs), m.uv_conn, np.repeat(m.uv_conn[start], m.counts))
    n = shell.max() + 1
    lo, hi = np.full((n, 2), np.inf), np.full((n, 2), -np.inf)
    np.minimum.at(lo, shell, m.uvs)
    np.maximum.at(hi, shell, m.uvs)
    order = np.argsort(lo[:, 1])
    lo, hi = lo[order], hi[order]
    hits = 0
    for i in range(n):
        j = slice(i + 1, np.searchsorted(lo[:, 1], hi[i, 1] - 1e-7))
        hits += int(((lo[j, 0] < hi[i, 0] - 1e-7) & (hi[j, 0] > lo[i, 0] + 1e-7)).sum())
    after = np.arange(len(m.uv_conn)) + 1
    after[start + m.counts - 1] = start
    area = np.add.reduceat(cross2(m.uvs[m.uv_conn], m.uvs[m.uv_conn[after]]), start)
    return n, hits, int((area < -1e-12).sum())


def open_edges(m):
    """Edges with a face on one side only, or facing the wrong way: none, in solid pieces."""
    start = np.cumsum(m.counts) - m.counts
    after = np.arange(len(m.conn)) + 1
    after[start + m.counts - 1] = start
    a, b = m.conn.astype(np.int64), m.conn[after].astype(np.int64)
    n = len(m.verts)
    return len(np.setxor1d(a * n + b, b * n + a)) + len(a) - len(np.unique(a * n + b))


def volume(m):
    """Positive if its faces point outwards."""
    start = np.cumsum(m.counts) - m.counts
    first = np.repeat(m.conn[start], m.counts)
    after = np.arange(len(m.conn)) + 1
    after[start + m.counts - 1] = start
    v = m.verts - m.verts.mean(0)
    return np.einsum('ij,ij->i', v[first], np.cross(v[m.conn], v[m.conn[after]])).sum() / 6


def run(*tests):
    for test in tests:
        if sys.argv[1:] and test.__name__ not in sys.argv[1:]:
            continue
        try:
            test()
        except Exception:
            check(test.__name__ + ' ran', False, traceback.format_exc())
    print('%d/%d passed' % (sum(results), len(results)))
    sys.stdout.flush()
    os._exit(0 if all(results) else 1)
