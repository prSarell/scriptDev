"""
Set Range: set the open shot's timeline and render range to its frame range
on ShotGrid (user, 2026-12-08: "a set frame range button that sets the
shots frame range to the range defined in shotgrid", on the mpAnim,
mpLayout and mpLighting shelves; "range and time line").

The range is the pipe's shot range everywhere else (caches, renderSub,
Build): the shot's own frames in the edit on ShotGrid (spec 4q; an edit
published before 2026-12-14 gives only a length, from frame 1001)
(publishTool_anim.shotgrid_shot_range). It sets:

    the timeline      playback and animation start/end
    the render range  Render Settings' start/end frame

Needs a scene saved in a pipe shot (<film>\\maya\\sequences\\<SEQ>\\<SHOT>\\)
and the ShotGrid sign-in from pipingHot, like every pipe tool.
"""

import maya.cmds as cmds

TITLE = "Set Range"


class RangeError(Exception):
    pass


def shot_range(scene=None):
    """(start, end, shot name) for the open scene's shot from ShotGrid, or
    RangeError saying why not."""
    try:
        import publishTool_api as pub
        import publishTool_anim as anim
    except ImportError:
        raise RangeError("Set Range needs the pipe tools (mpPipe) installed.")
    scene = scene if scene is not None else cmds.file(query=True, sceneName=True)
    place = pub.pipe_place(scene)
    if not place or place["kind"] != "shot":
        raise RangeError("Open a shot scene from the pipe first (one saved in a shot "
                         "folder: <film>\\maya\\sequences\\<SEQ>\\<SHOT>\\), so Set Range "
                         "knows which shot to ask ShotGrid about.")
    h_root = pub.resolve_root(pub.get_root(pub.H_DRIVE))
    if not h_root:
        raise RangeError("The H drive isn't set: set it in Publish or Build first.")
    try:
        found = anim.shotgrid_shot_range(place["film"], place["name"], h_root)
    except pub.PublishError as e:
        raise RangeError(str(e))
    if not found:
        raise RangeError("ShotGrid has no frame range for %s yet (it isn't in an edit, "
                         "and the shot has no cut in/out).\nAsk your teacher to load the "
                         "edit in pipingHot." % place["name"])
    return int(found[0]), int(found[1]), place["name"]


def apply(start, end):
    """Timeline and render range to start-end. Returns True if anything
    changed."""
    globals_ = "defaultRenderGlobals"
    before = (cmds.playbackOptions(query=True, minTime=True),
              cmds.playbackOptions(query=True, maxTime=True),
              cmds.playbackOptions(query=True, animationStartTime=True),
              cmds.playbackOptions(query=True, animationEndTime=True),
              cmds.getAttr(globals_ + ".startFrame"), cmds.getAttr(globals_ + ".endFrame"))
    cmds.playbackOptions(minTime=start, maxTime=end,
                         animationStartTime=start, animationEndTime=end)
    cmds.setAttr(globals_ + ".startFrame", start)
    cmds.setAttr(globals_ + ".endFrame", end)
    return before != (start, end) * 3


def run():
    """The shelf button."""
    try:
        start, end, shot = shot_range()
    except RangeError as e:
        cmds.confirmDialog(title=TITLE, message=str(e), button=["OK"])
        return None
    changed = apply(start, end)
    text = "%s: %d-%d (%d frames) from ShotGrid%s" % (
        shot, start, end, end - start + 1, "" if changed else ", already set")
    print("%s: %s" % (TITLE, text))
    cmds.inViewMessage(assistMessage="Timeline and render range set. " + text,
                       position="topCenter", fade=True, fadeStayTime=3000)
    return start, end
