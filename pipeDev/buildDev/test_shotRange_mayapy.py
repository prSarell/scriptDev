# Set Range (user, 2026-12-08): the shelf button sets the timeline and the
# render range to the shot's frame range on ShotGrid. ShotGrid is stood in.
# Run: mayapy test_shotRange_mayapy.py
import sys, os, shutil, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("", "../publishDev"):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, sub)))
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import publishTool_api as pub
import publishTool_anim as anim
import shotRange
ok = []
def check(label, cond): ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)
def refuses(*words):
    try:
        shotRange.shot_range()
    except shotRange.RangeError as e:
        return all(w in str(e) for w in words)
    return False

asked = []
def fake_range(film, shot, h_root):
    asked.append((film, shot))
    return (1001, 1081)
anim.shotgrid_shot_range = fake_range
pub.get_root = lambda key: "H:\\" if key == pub.H_DRIVE else ""
dialogs = []
cmds.confirmDialog = lambda **k: dialogs.append(k.get("message"))
cmds.inViewMessage = lambda **k: None

def ranges():
    return (cmds.playbackOptions(query=True, minTime=True),
            cmds.playbackOptions(query=True, maxTime=True),
            cmds.playbackOptions(query=True, animationStartTime=True),
            cmds.playbackOptions(query=True, animationEndTime=True),
            cmds.getAttr("defaultRenderGlobals.startFrame"),
            cmds.getAttr("defaultRenderGlobals.endFrame"))

# Not a pipe shot: refused, nothing changed.
cmds.playbackOptions(minTime=1, maxTime=24, animationStartTime=1, animationEndTime=24)
before = ranges()
check("an unsaved scene is refused: open a shot scene from the pipe", refuses("shot scene"))
check("... the button says so and changes nothing",
      shotRange.run() is None and "shot scene" in dialogs[-1] and ranges() == before)
tmp = tempfile.mkdtemp(prefix="shotRange_")
asset = os.path.join(tmp, "NWF_SHF", "maya", "assets", "prop", "box", "scenes", "model", "x.ma")
try:
    shotRange.shot_range(asset)
    check("an asset scene is refused", False)
except shotRange.RangeError as e:
    check("an asset scene is refused, without asking ShotGrid", "shot scene" in str(e) and not asked)

# A pipe shot: the range from ShotGrid goes on the timeline and Render Settings.
shot = os.path.join(tmp, "NWF_SHF", "maya", "sequences", "SEQ010", "SEQ010_120", "scenes",
                    "anim", "scout", "anim_001.ma")
os.makedirs(os.path.dirname(shot))
cmds.file(rename=shot)
cmds.file(save=True, type="mayaAscii")
check("asks ShotGrid about the scene's shot", shotRange.shot_range() == (1001, 1081, "SEQ010_120")
      and asked[-1] == ("NWF_SHF", "SEQ010_120"))
check("the button sets playback, animation and render range to 1001-1081",
      shotRange.run() == (1001, 1081) and ranges() == (1001, 1081) * 3)
check("pressing it again changes nothing", shotRange.apply(1001, 1081) is False)

# ShotGrid has no range, or the sign-in is missing: refused, with why.
anim.shotgrid_shot_range = lambda film, shot, h: None
check("no range on ShotGrid: refused, naming the shot", refuses("SEQ010_120", "no frame range"))
def not_signed_in(film, shot, h):
    raise pub.PublishError("Sign in to ShotGrid in pipingHot first.")
anim.shotgrid_shot_range = not_signed_in
check("not signed in: pipingHot's message passes through", refuses("pipingHot"))
check("... and the timeline is left alone",
      shotRange.run() is None and ranges() == (1001, 1081) * 3)
pub.get_root = lambda key: ""
check("no H drive set: refused", refuses("H drive"))

cmds.file(new=True, force=True)
shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d passed" % (sum(ok), len(ok)))
