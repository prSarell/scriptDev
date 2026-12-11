# Shelves in work-flow order (user, 2026-12-10). The tabs themselves need GUI
# Maya (hand test); this covers the order and Maya's numbered shelf prefs.
# Run: mayapy test_shelfOrder_mayapy.py
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import shelfOrder as so
ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

check("Maya's shelves keep their place, the pipe's follow in work-flow order",
      so.wanted(["Curves", "mpAnim", "Polygons", "mpRig", "mpLayout", "mpModel", "mpPipe",
                 "mpFX", "mpLighting", "XGen"])
      == ["Curves", "Polygons", "XGen", "mpPipe", "mpModel", "mpRig", "mpLayout", "mpAnim",
          "mpFX", "mpLighting"])
check("only the pipe's shelves that are installed (no mpToolSet: no mpRig, mpAnim, mpFX)",
      so.wanted(["mpLighting", "Rigging", "mpPipe"]) == ["Rigging", "mpPipe", "mpLighting"])
check("already in order: unchanged", so.wanted(["FX", "mpPipe", "mpAnim"]) == ["FX", "mpPipe", "mpAnim"])
check("batch Maya: nothing to order", so.order() is False)

# Maya's numbered shelf prefs follow the new order (or the old one comes back
# next time Maya opens). Whatever this mayapy has is put back afterwards.
keys = ["numShelves"] + ["%s%d" % (p, i) for p in so.PREFS for i in range(1, 6)]
saved = {k: cmds.optionVar(q=k) for k in keys if cmds.optionVar(exists=k)}
try:
    for k in keys:
        cmds.optionVar(remove=k)
    shelves = [("Curves", "shelf_Curves", 1, "2027"), ("mpAnim", "shelf_mpAnim", 1, None),
               ("mpPipe", "shelf_mpPipe", 0, None)]
    for i, (name, f, load, version) in enumerate(shelves, 1):
        cmds.optionVar(stringValue=("shelfName%d" % i, name))
        cmds.optionVar(stringValue=("shelfFile%d" % i, f))
        cmds.optionVar(stringValue=("shelfAlign%d" % i, "left"))
        cmds.optionVar(intValue=("shelfLoad%d" % i, load))
        if version:
            cmds.optionVar(stringValue=("shelfVersion%d" % i, version))
    cmds.optionVar(intValue=("numShelves", 3))
    check("prefs renumbered to the new order", so.write_prefs(["Curves", "mpPipe", "mpAnim"]))
    check("... each shelf keeps its own file, load flag and version",
          [cmds.optionVar(q="shelfName%d" % i) for i in (1, 2, 3)] == ["Curves", "mpPipe", "mpAnim"]
          and [cmds.optionVar(q="shelfFile%d" % i) for i in (1, 2, 3)]
          == ["shelf_Curves", "shelf_mpPipe", "shelf_mpAnim"]
          and [cmds.optionVar(q="shelfLoad%d" % i) for i in (1, 2, 3)] == [1, 0, 1]
          and cmds.optionVar(q="shelfVersion1") == "2027"
          and not cmds.optionVar(exists="shelfVersion2") and not cmds.optionVar(exists="shelfVersion3"))
    check("a shelf with no prefs: Maya's prefs are left alone",
          not so.write_prefs(["Curves", "mpPipe", "mpAnim", "mpNew"])
          and cmds.optionVar(q="shelfName2") == "mpPipe")
finally:
    for k in keys:
        cmds.optionVar(remove=k)
    for k, v in saved.items():
        cmds.optionVar(**({"intValue": (k, v)} if isinstance(v, int) else {"stringValue": (k, v)}))

print("\n%d/%d passed" % (sum(ok), len(ok)))
