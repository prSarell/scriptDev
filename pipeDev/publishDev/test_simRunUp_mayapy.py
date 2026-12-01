# A simulation is played up from its start frame before its cache is
# exported (user, 2026-12-01: the FX dress "just snaps into position at
# frame 1001 and explodes"; its nucleus started at 971, the export jumped to
# 1001). A cloth plane falling from frame 990: exported from 1001 with the
# run-up it has already fallen; without it, it's back at its start.
# Run: mayapy test_simRunUp_mayapy.py
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import maya.mel as mel
cmds.loadPlugin("mayaUsdPlugin", quiet=True)
import publishTool_anim as anim
from pxr import Usd, UsdGeom

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

plane = cmds.polyPlane(name="sheet", w=2, h=2, sx=6, sy=6)[0]
cmds.move(0, 5, 0, plane)
cmds.select(plane)
mel.eval("createNCloth 0;")
nucleus = cmds.ls(type="nucleus")[0]
cmds.setAttr(nucleus + ".startFrame", 990)
cmds.playbackOptions(minTime=990, maxTime=1005)
item = anim.classify([plane])[0]
check("the cloth's start frame is found (990)", anim.sim_start(item) == 990)
check("a plain prop has none", anim.sim_start(anim.classify([cmds.polyCube(name="box")[0]])[0])
      is None)

base = tempfile.mkdtemp(prefix="runup_")


def first_frame_low_y(path, run):
    cmds.currentTime(990, update=True)
    if run:
        played = anim.run_up(item, 1001)
    else:
        played = 0
        cmds.currentTime(1001, update=True)     # what the export did before: jump
    anim.export_usd_cache(item, path, 1001, 1003)
    stage = Usd.Stage.Open(path.replace("\\", "/"))
    mesh = [UsdGeom.Mesh(p) for p in stage.Traverse() if p.GetTypeName() == "Mesh"][0]
    points = mesh.GetPointsAttr().Get(1001)
    xform = UsdGeom.Xformable(mesh.GetPrim()).ComputeLocalToWorldTransform(1001)
    return played, min(xform.Transform(p)[1] for p in points)


# The truth: the sim played frame by frame from 990 to 1001.
cloth = [m for m in cmds.ls(type="mesh", long=True) if "outputCloth" in m][0]
cmds.currentTime(990, update=True)
for f in range(990, 1002):
    cmds.currentTime(f, update=True)
    cmds.getAttr(cloth + ".boundingBoxMin")
truth = cmds.exactWorldBoundingBox(cloth)[1]
played, with_run = first_frame_low_y(os.path.join(base, "with.usd"), True)
_, jumped = first_frame_low_y(os.path.join(base, "jumped.usd"), False)
print("    first-frame height: played %.3f, run up %.3f, jumped %.3f" % (truth, with_run, jumped))
check("run-up plays 990-1000 (11 frames)", played == 11)
check("with the run-up the cloth has already fallen at 1001", with_run < 4.9)
check("... exactly where the sim played frame by frame gets it", abs(with_run - truth) < 0.01)
check("... jumping straight to 1001 doesn't (the explosion)", abs(jumped - truth) > 0.05)

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.stdout.flush()
os._exit(0 if all(ok) else 1)
