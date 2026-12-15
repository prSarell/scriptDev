"""
shelfOrder.py: the pipe's shelves left to right in the order the work
flows (user, 2026-12-10: "ordered left to right according the pipe work
flow"): mpPipe, mpModel, mpRig, mpLayout, mpAnim, mpFX, mpLighting.

mpToolSet's installer (mpAnim, mpRig, mpFX) and mpPipe's (mpPipe, mpModel,
mpLayout, mpLighting) each delete and rebuild their own shelves, so
whichever ran last put its shelves at the end. So this runs at the end of
mpPipe's install and at every Maya startup (mpPipe's userSetup block).

Maya's own shelves and any others keep their place and order, first; the
pipe's that are installed follow, in ORDER. Maya keeps the shelf order in
the numbered shelfName/shelfFile/... prefs, so those are rewritten to
match the tabs, or the old order would come back next time Maya opens.

    import shelfOrder; shelfOrder.order()
"""

import maya.cmds as cmds
import maya.mel as mel

ORDER = ["mpPipe", "mpModel", "mpRig", "mpLayout", "mpAnim", "mpFX", "mpLighting"]
# The numbered prefs Maya keeps per shelf (initShelf.mel): name first.
PREFS = ("shelfName", "shelfFile", "shelfAlign", "shelfLoad", "shelfVersion")


def wanted(tabs):
    """The tab order to have: every other shelf where it is, then the
    pipe's in ORDER."""
    ours = [t for t in ORDER if t in tabs]
    return [t for t in tabs if t not in ORDER] + ours


def _prefs():
    """{shelf name: {pref: value}} from the numbered shelf prefs."""
    found = {}
    for i in range(1, (cmds.optionVar(q="numShelves") or 0) + 1):
        name = cmds.optionVar(q="shelfName%d" % i)
        if not name:
            continue
        found[name] = {p: cmds.optionVar(q="%s%d" % (p, i)) for p in PREFS
                       if cmds.optionVar(exists="%s%d" % (p, i))}
    return found


def write_prefs(order):
    """Renumber the shelf prefs to follow order (shelf names). Only when
    every shelf in order has its prefs: otherwise Maya's own are left as
    they are. Returns True if rewritten."""
    found = _prefs()
    if any(name not in found for name in order) or len(order) != len(found):
        return False
    for i, name in enumerate(order, 1):
        for p in PREFS:
            cmds.optionVar(remove="%s%d" % (p, i))
            if p not in found[name]:
                continue
            value = found[name][p]
            if isinstance(value, int):
                cmds.optionVar(intValue=("%s%d" % (p, i), value))
            else:
                cmds.optionVar(stringValue=("%s%d" % (p, i), value))
    return True


def order():
    """Put the shelf tabs (and Maya's shelf prefs) in the pipe's order.
    Nothing in batch Maya. Returns True if anything moved."""
    if cmds.about(batch=True):
        return False
    try:
        top = mel.eval("$tmpVar=$gShelfTopLevel")
    except RuntimeError:
        return False
    if not top or not cmds.shelfTabLayout(top, exists=True):
        return False
    tabs = cmds.shelfTabLayout(top, q=True, childArray=True) or []
    goal = wanted(tabs)
    moved = goal != tabs
    if moved:
        selected = cmds.shelfTabLayout(top, q=True, selectTab=True)
        for to, name in enumerate(goal, 1):
            now = (cmds.shelfTabLayout(top, q=True, childArray=True) or []).index(name) + 1
            if now != to:
                cmds.shelfTabLayout(top, edit=True, moveTab=(now, to))
        if selected:
            cmds.shelfTabLayout(top, edit=True, selectTab=selected)
    write_prefs(goal)
    return moved
