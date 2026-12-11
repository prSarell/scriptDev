# Snap to Surface (user, 2026-12-08): objects onto the last-selected mesh,
# chosen translate / rotate axes, world or object space. First use: grass
# clumps onto the ground.
# Run: mayapy test_layoutSnap_mayapy.py
import sys, os, math, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import maya.api.OpenMaya as om
import layoutTool_snap as snap

ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)
close = lambda a, b, tol=1e-3: all(abs(x - y) < tol for x, y in zip(a, b))
TILT = 20.0
NORMAL = (-math.sin(math.radians(TILT)), math.cos(math.radians(TILT)), 0.0)
plane_y = lambda x: x * math.tan(math.radians(TILT))     # the ground's height at x

def ground():
    g = cmds.polyPlane(name="ground", width=20, height=20, subdivisionsX=4, subdivisionsY=4)[0]
    cmds.setAttr(g + ".rotateZ", TILT)
    return g

def thing(name, pos, rot=(0, 0, 0)):
    n = cmds.polyCube(name=name)[0]
    cmds.xform(n, worldSpace=True, translation=pos, rotation=rot)
    return n

def pivot(n):
    return cmds.xform(n, query=True, worldSpace=True, rotatePivot=True)

def up_of(n, axis=(0, 1, 0)):
    m = om.MMatrix(cmds.xform(n, query=True, worldSpace=True, matrix=True))
    v = om.MVector(*axis) * m
    return tuple(v.normal())

g = ground()

# --- drop down, translate only --------------------------------------------
a = thing("a", (3, 8, 1))
b = thing("b", (-4, -6, 2))           # under the ground
done, problems = snap.snap([a, b], g, translate="y")
check("drop, world Y only: X and Z stay, Y lands on the ground",
      close(pivot(a), (3, plane_y(3), 1)) and close(pivot(b), (-4, plane_y(-4), 2))
      and len(done) == 2 and not problems)
check("... rotation untouched", close(cmds.getAttr(a + ".rotate")[0], (0, 0, 0)))
off = thing("off", (40, 5, 0))
done, problems = snap.snap([off], g, translate="xyz")
check("drop that misses the ground: reported, left where it is",
      not done and off in problems[0] and close(pivot(off), (40, 5, 0)))

# --- rotate: world axes -----------------------------------------------------
c = thing("c", (2, 5, 0))
snap.snap([c], g, translate="xyz", rotate="xyz")
check("rotate X Y Z, world: the object's up follows the ground's normal",
      close(up_of(c), NORMAL) and close(pivot(c), (2, plane_y(2), 0)))
d = thing("d", (0, 5, 0))
snap.snap([d], g, translate="", rotate="x")
check("world X only: the ground tilts about Z, so no turn (and no move)",
      close(up_of(d), (0, 1, 0)) and close(pivot(d), (0, 5, 0)))
snap.snap([d], g, translate="", rotate="z")
check("world Z only: up follows the normal", close(up_of(d), NORMAL))

# --- object space -------------------------------------------------------------
# Yawed 90: the object's X axis is world -Z, so the ground's tilt (about
# world Z) is about the object's own X.
e = thing("e", (1, 5, 0), (0, 90, 0))
snap.snap([e], g, translate="", rotate="z", space="object")
check("object space, Z only on a yawed object: no turn", close(up_of(e), (0, 1, 0)))
snap.snap([e], g, translate="", rotate="x", space="object")
check("object space, X only: up follows the normal", close(up_of(e), NORMAL))
# Lying on its side (rx 90): its own Y is world Z, its own Z is world -Y.
f = thing("f", (0, 5, 0), (90, 0, 0))
snap.snap([f], g, translate="y", space="object")
check("object space translate Y (world Z here): doesn't move down", close(pivot(f), (0, 5, 0)))
snap.snap([f], g, translate="z", space="object")
check("object space translate Z (world -Y here): lands on the ground", close(pivot(f), (0, 0, 0)))

# --- closest point, up axis ---------------------------------------------------
cmds.delete(g)
flat = cmds.polyPlane(name="flat", width=10, height=10)[0]
h = thing("h", (8, 3, 0))
snap.snap([h], flat, how="closest")
check("closest point: off the edge, it goes to the nearest edge", close(pivot(h), (5, 0, 0)))
z_up = thing("zUp", (0, 2, 0), (-90, 0, 0))      # its +Z points up
cmds.setAttr(flat + ".rotateX", 15)
snap.snap([z_up], flat, rotate="xyz", up_axis="+Z")
check("up axis +Z: the object's +Z follows the normal",
      close(up_of(z_up, (0, 0, 1)), up_of(flat)))

# --- the selection, undo, refusals ----------------------------------------------
cmds.setAttr(flat + ".rotateX", 0)
cmds.undoInfo(state=True, infinity=True)
grass = [thing("grass%d" % i, (random.uniform(-4, 4), random.uniform(1, 6), random.uniform(-4, 4)))
         for i in range(12)]
before = [pivot(n) for n in grass]
cmds.select(grass + [flat], replace=True)
done, problems = snap.snap_selection(translate="y", rotate="xz")
check("selection: twelve grass clumps onto the last-selected ground",
      len(done) == 12 and all(abs(pivot(n)[1]) < 1e-3 for n in grass))
cmds.undo()
check("one undo puts them all back", all(close(pivot(n), p) for n, p in zip(grass, before)))
cmds.select(grass[0], replace=True)
try:
    snap.snap_selection()
    check("one thing selected: refused", False)
except snap.SnapError as e:
    check("one thing selected: refused, saying select the surface last", "last" in str(e))
loc = cmds.spaceLocator()[0]
try:
    snap.snap(grass[:1], loc)
    check("a surface that isn't a mesh: refused", False)
except snap.SnapError as e:
    check("a surface that isn't a mesh: refused, naming it", loc in str(e))
cmds.setAttr(grass[1] + ".ty", lock=True)
done, problems = snap.snap(grass[1:2], flat, translate="y")
check("a locked channel: reported, not snapped", not done and grass[1] in problems[0])

print("%d/%d passed" % (sum(ok), len(ok)))
