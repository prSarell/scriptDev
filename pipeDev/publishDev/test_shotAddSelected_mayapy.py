# The Publish window's picker row (user, 2026-10-22). In a shot scene, +
# with Layout/Animation sorts each selected thing (camera / published
# asset / made in the shot), and one Publish click = ONE animation publish
# with every ticked item, carrying the camera of the same stage (one movie,
# 2026-10-28); a camera on its own still publishes by itself. In an asset
# scene, + adds the picked asset. Runs the real window offscreen.
# Run: mayapy test_shotAddSelected_mayapy.py
import sys, os, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PySide6 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
import publishTool_api as api
import publishTool_camera as cam
import publishTool_anim as anim
import publishTool_ui as ui

ok = []
def check(label, cond):
    ok.append(bool(cond)); print("PASS" if cond else "FAIL", label)

base = tempfile.mkdtemp(prefix="shotadd_")
H, SC = os.path.join(base, "H"), os.path.join(base, "scratch")
shot_rel = ["NWF_SHF", "maya", "sequences", "EAP_010", "EAP_010_010"]
os.makedirs(os.path.join(H, *shot_rel, "scenes"))
os.makedirs(os.path.join(SC, *shot_rel, "scenes"))
api.who = lambda: "scout"
api.artist_name = lambda l: ""
api.get_root = lambda key: H if key == api.H_DRIVE else SC
api.follow_open_scene = lambda *a: None
api.check_script_nodes = lambda: None

cmds.polyCube(name="backPack_geo")
model = os.path.join(base, "backpack_scout_model_v008.ma")
api.export_model_to_h_drive([], {"dest": model, "h_folder": base, "ext": ".ma", "asset": "backpack",
                                 "asset_type": "prop", "code": "model", "version": 8, "login": "scout",
                                 "sg_asset": {"id": 1577}}, "work.ma")
cmds.file(new=True, force=True)
cmds.file(model, reference=True, namespace="backpack")
cmds.setKeyframe("backpack:backPack_geo.tx", time=1, value=0)
cmds.polySphere(name="ball")
cmds.setKeyframe("ball.ty", time=1, value=0)
cmds.setKeyframe("ball.ty", time=10, value=3)
cmds.rename(cmds.camera()[0], "camera1")
scene = os.path.join(SC, *shot_rel, "scenes", "anim_001.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii")

parent = QtWidgets.QWidget()
w = ui.PublishToolUI(parent)
w.refresh()
p = w.picker
check("shot scene: picker starts on Animation for this shot",
      (p.film(), p.department(), p.kind(), p.group(), p.name())
      == ("NWF_SHF", "anim", "shot", "EAP_010", "EAP_010_010")
      and p.kind_combo.currentText() == "Shot" and p.kind_combo.isEnabled())
def dept_list():
    model = p.dept_combo.model()
    return [(model.item(i).text(), model.item(i).isEnabled()) for i in range(model.rowCount())]
# The pipe's department list, LOCKED (user, 2026-10-30), whatever Asset or
# Shot says. No Environment; Lighting can't publish yet (FX can, 2026-12-01).
LOCKED = [("Modeling", True), ("Rigging", True), ("Creature", True), ("LookDev", True),
          ("Layout", True), ("Animation", True), ("FX", True),
          ("Lighting (coming soon)", False)]
check("Shot: Department is the locked list", dept_list() == LOCKED)
p.kind_combo.setCurrentIndex(p.kind_combo.findData("asset"))
check("picking Asset: the same list, Animation kept",
      dept_list() == LOCKED and p.department() == "anim"
      and p.group_combo.toolTip() == "Asset type" and p.name_combo.toolTip() == "Asset")
w._add_row()
check("Animation with Asset picked: + says pick Shot", not w._rows
      and "pick Shot" in w.status._text)
p.kind_combo.setCurrentIndex(p.kind_combo.findData("shot"))
p.set_current(code="model")
cmds.select("ball", replace=True)
w._add_row()
check("Modeling with Shot picked: + says pick Asset", not w._rows
      and "pick Asset" in w.status._text)
p.set_current(code="model", group="prop", kind="asset")
w._add_row()
check("a prop's Modeling in a shot scene is refused", not w._rows
      and "published from an asset's scene" in w.status._text)
p.set_current(code=anim.ANIM_CODE, group="EAP_010", name="EAP_010_010", kind="shot")

# One click, a mixed selection (geo inside the backpack, the ball, the camera).
cmds.select(["backpack:backPack_geo", "ball", "camera1"], replace=True)
w._add_row()
rows = [(r["asset"], r["code"]) for r in w._rows]
check("one click adds all three, each sorted", sorted(rows) == sorted(
    [("backpack", "anim"), ("ball", "anim"), ("EAP_010_010", "cam")]))
types = dict((w.table.item(i, 0).text(), w.table.item(i, 1).text()) for i in range(w.table.rowCount()))
check("list says what each is", types == {"backpack": "model v008", "ball": "made in the shot",
                                          "EAP_010_010": "camera"})
publishes = dict((w.table.item(i, 0).text(), w.table.item(i, 4).text()) for i in range(w.table.rowCount()))
check("list says where each goes", publishes["ball"] == "EAP_010_010_scout_ball_anim_v001.ma  + map")
cmds.select("backpack:backpack_model_GRP", replace=True)
w._add_row()
check("adding the same thing again doesn't duplicate it", len(w._rows) == 3)

# Publish: the animation items and the camera as ONE publish.
calls = []
cam.publish_camera = lambda *a, **k: (calls.append(("cam", k["camera"])), {
    "version": 1, "login": "scout", "sg_error": None, "sg_shot": {"code": "EAP_010_010"},
    "movie_warning": None})[1]
anim.publish_anim = lambda *a, **k: (calls.append((k["publish_for"], sorted(k["objects"]),
                                                    k.get("camera"), k.get("caches"),
                                                    k.get("camera_outputs"), k.get("roll"))), {
    "version": 1, "login": "scout", "sg_error": None, "sg_shot": {"code": "EAP_010_010"},
    "movie_warning": None, "stage": "blocking"})[1]
# No cache format ticked: Publish asks first (user, 2026-12-01).
asked, answer = [], [False]
w._ask_publish_without_caches = lambda: (asked.append(1), answer[0])[1]
w._publish()
check("no cache format ticked: Publish asks, and Cancel publishes nothing",
      asked == [1] and calls == [] and "Not published" in w.status._text)
answer[0] = True
w._publish()
check("ONE animation publish with both items and the camera: no camera publish of its own",
      [c[0] for c in calls] == ["anim"] and calls[0][1] == ["backpack:backpack_model_GRP", "ball"]
      and calls[0][2].split("|")[-1] == "camera1")

# Untick the ball: only ticked rows publish.
row = [i for i, r in enumerate(w._rows) if r["asset"] == "ball"][0]
w.table.item(row, 0).setCheckState(ui.QtCore.Qt.Unchecked)
app.processEvents()
calls[:] = []
w._publish()
check("an unticked row isn't published", [c[1] for c in calls if c[0] == "anim"]
      == [["backpack:backpack_model_GRP"]])
check("no cache ticked: no caches asked for", calls[0][3] == [])

# The row's cache ticks reach the publish (2026-11-25: they were dropped).
row = [i for i, r in enumerate(w._rows) if r["asset"] == "backpack"][0]
for key in ("abc", "fbx"):
    w.table.item(row, ui.OUTPUT_COLUMN + ui.outputs.FORMAT_KEYS.index(key)).setCheckState(
        ui.QtCore.Qt.Checked)
app.processEvents()
calls[:] = []
w._publish()
check("a cache format ticked: Publish doesn't ask", len(asked) == 3)
check("ABC and FBX ticked on the row: the publish makes ABC and FBX caches",
      [c[3] for c in calls if c[0] == "anim"] == [["abc", "fbx"]])
check("no camera format ticked: none asked for", calls[0][4] == [])

# The Camera row ticks the camera for other software (user, 2026-11-26).
row = [i for i, r in enumerate(w._rows) if r["code"] == cam.CAM_CODE][0]
obj_col = ui.OUTPUT_COLUMN + ui.outputs.FORMAT_KEYS.index("obj")
check("Camera row: ABC, USD, FBX tickable, OBJ not",
      all(w.table.item(row, ui.OUTPUT_COLUMN + ui.outputs.FORMAT_KEYS.index(k)).flags()
          & ui.QtCore.Qt.ItemIsUserCheckable for k in ("abc", "usd", "fbx"))
      and not w.table.item(row, obj_col).flags() & ui.QtCore.Qt.ItemIsUserCheckable)
for key in ("usd", "fbx"):
    w.table.item(row, ui.OUTPUT_COLUMN + ui.outputs.FORMAT_KEYS.index(key)).setCheckState(
        ui.QtCore.Qt.Checked)
app.processEvents()
text = w.table.item(row, 4).text()
print("    tooltip:", w.table.item(row, 4).toolTip())
check("Camera row says it publishes USD + FBX too: " + text, text.endswith("+ keys  + USD + FBX")
      and "cache\\usd\\anim\\scout\\EAP_010_010_scout_cam_v001.usd" in w.table.item(row, 4).toolTip())
calls[:] = []
w._publish()
check("the camera's ticks reach the publish it goes out with",
      [c[4] for c in calls if c[0] == "anim"] == [["usd", "fbx"]])

# A real mouse click anywhere in a format's cell ticks it (user 2026-12-08:
# the Camera row's USD "is just not displaying": only the small box at the
# cell's left edge took the click).
from PySide6 import QtCore as _qc, QtGui as _qg
w.resize(1300, 500); w.show(); app.processEvents()
def click_cell(r, key, where):
    import time
    time.sleep(0.6); app.processEvents()           # not a double-click
    rect = w.table.visualRect(w.table.model().index(
        r, ui.OUTPUT_COLUMN + ui.outputs.FORMAT_KEYS.index(key)))
    pt = rect.center() if where == "middle" else _qc.QPoint(rect.left() + 10, rect.center().y())
    port = w.table.viewport()
    for kind in (_qc.QEvent.MouseButtonPress, _qc.QEvent.MouseButtonRelease):
        QtWidgets.QApplication.sendEvent(port, _qg.QMouseEvent(
            kind, _qc.QPointF(pt), _qc.QPointF(port.mapToGlobal(pt)), _qc.Qt.LeftButton,
            _qc.Qt.LeftButton if kind == _qc.QEvent.MouseButtonPress else _qc.Qt.NoButton,
            _qc.Qt.NoModifier))
    app.processEvents()
    return "abc" in w._rows[r].get("outputs", [])
check("Camera row: a click in the middle of ABC ticks it, again unticks it; the box itself too",
      [click_cell(row, "abc", where) for where in ("middle", "middle", "box", "box")]
      == [True, False, True, False])

# Cache all as: one tick for a format on every Animation row (2026-12-01).
w.table.item([i for i, r in enumerate(w._rows) if r["asset"] == "ball"][0], 0).setCheckState(
    ui.QtCore.Qt.Checked)
app.processEvents()
check("Cache all as: ABC partly ticked (only the backpack has it)",
      w.cache_all["abc"].checkState() == ui.QtCore.Qt.PartiallyChecked
      and w.cache_all["usd"].checkState() == ui.QtCore.Qt.Unchecked)
w.cache_all["usd"].click()
anim_rows = [r for r in w._rows if ui._is_anim_cache_row(r)]
check("Cache all as USD: every Animation row gets USD, the camera row doesn't",
      all("usd" in r["outputs"] for r in anim_rows)
      and w.cache_all["usd"].checkState() == ui.QtCore.Qt.Checked
      and [r.get("outputs") for r in w._rows if r["code"] == cam.CAM_CODE] == [["usd", "fbx"]])
w.cache_all["usd"].click()
check("... and unticking it takes USD off them all",
      not any("usd" in r["outputs"] for r in anim_rows))

# Preroll / post-roll (2026-12-01): off by default, frames when ticked.
calls[:] = []
w._publish()
check("preroll / post-roll off: (0, 0)", [c[5] for c in calls if c[0] == "anim"] == [(0, 0)])
cmds.playbackOptions(minTime=1001, maxTime=1100)
w._render_table()
check("preroll can reach back to frame 1 (1000 frames from 1001)",
      w.roll_spin["pre"].maximum() == 1000 and w.roll_chk["pre"].isEnabled()
      and not w.roll_spin["pre"].isEnabled())
w.roll_chk["pre"].setChecked(True)
w.roll_spin["pre"].setValue(1000)
w.roll_chk["post"].setChecked(True)
w.roll_spin["post"].setValue(12)
calls[:] = []
w._publish()
check("preroll 1000 and post-roll 12 reach the publish",
      [c[5] for c in calls if c[0] == "anim"] == [(1000, 12)])
# Show Preroll Range (2026-12-01): the timeline widens, the shot's range is
# kept in the scene, and Publish puts it back before publishing.
w.roll_spin["pre"].setValue(30)
w.roll_view_btn.click()
check("Show Preroll Range: timeline 971-1112, the shot's range kept, button flips",
      (cmds.playbackOptions(query=True, minTime=True),
       cmds.playbackOptions(query=True, maxTime=True)) == (971, 1112)
      and anim.saved_shot_range() == (1001, 1100)
      and w.roll_view_btn.isChecked() and w.roll_view_btn.text() == "Show Shot Range")
w._render_table()
check("... preroll still reaches back to frame 1 from the shot's start",
      w.roll_spin["pre"].maximum() == 1000)
w.roll_view_btn.click()
check("Show Shot Range: back to 1001-1100, nothing kept",
      (cmds.playbackOptions(query=True, minTime=True),
       cmds.playbackOptions(query=True, maxTime=True)) == (1001, 1100)
      and anim.saved_shot_range() is None and w.roll_view_btn.text() == "Show Preroll Range")
w.roll_view_btn.click()
starts = []
anim.publish_anim, real_pa = (lambda *a, **k: (starts.append(
    cmds.playbackOptions(query=True, minTime=True)), {
    "version": 1, "login": "scout", "sg_error": None, "sg_shot": {"code": "EAP_010_010"},
    "movie_warning": None, "stage": "blocking"})[1]), anim.publish_anim
w._publish()
anim.publish_anim = real_pa
check("Publish in the preroll view: the timeline goes back to the shot first",
      starts == [1001] and anim.saved_shot_range() is None
      and not w.roll_view_btn.isChecked())
# The timeline set back by hand after Show Preroll Range (user 2026-12-03:
# the camera was published with the preroll anyway): the timeline wins.
w.roll_view_btn.click()
cmds.playbackOptions(minTime=1005, maxTime=1090)
w._sync_roll_view()
check("timeline changed by hand in the preroll view: the kept range is dropped",
      anim.saved_shot_range() is None and not w.roll_view_btn.isChecked()
      and not cmds.fileInfo(anim.SHOT_RANGE_INFO, query=True))
starts = []
anim.publish_anim, real_pa = (lambda *a, **k: (starts.append((
    cmds.playbackOptions(query=True, minTime=True), cmds.playbackOptions(query=True, maxTime=True))), {
    "version": 1, "login": "scout", "sg_error": None, "sg_shot": {"code": "EAP_010_010"},
    "movie_warning": None, "stage": "blocking"})[1]), anim.publish_anim
w._publish()
anim.publish_anim = real_pa
check("... and Publish uses the timeline as set (1005-1090), not the preroll range",
      starts == [(1005, 1090)])
cmds.fileInfo(anim.SHOT_RANGE_INFO, "971 1112")     # kept the old way, now stale
check("a range kept the old way that's wider than the timeline is stale too",
      anim.saved_shot_range() is None)
cmds.playbackOptions(minTime=1001, maxTime=1100)
w.roll_chk["pre"].setChecked(False)
w.roll_chk["post"].setChecked(False)
# FX rows start with Animation's roll from the ShotGrid Shot (2026-12-01).
real_roll = anim.animation_roll
anim.animation_roll = lambda film, shot, h: (30, 10)
saved_for = [r.get("publish_for") for r in w._rows]
for r in w._rows:
    if r["code"] == anim.ANIM_CODE:
        r["publish_for"] = anim.FX_CODE
w._roll_shot = None
w._render_table()
check("FX rows: Preroll 30 / Post-roll 10 ticked, Animation's from ShotGrid",
      w.roll_chk["pre"].isChecked() and w.roll_spin["pre"].value() == 30
      and w.roll_chk["post"].isChecked() and w.roll_spin["post"].value() == 10
      and "Animation's" in w.status._text)
w.roll_spin["pre"].setValue(12)
w._render_table()
check("... and the artist's change sticks (not reset on the next refresh)",
      w.roll_spin["pre"].value() == 12)
for r, was in zip(w._rows, saved_for):
    r["publish_for"] = was
anim.animation_roll = real_roll
w.roll_chk["pre"].setChecked(False)
w.roll_chk["post"].setChecked(False)
cmds.playbackOptions(minTime=1, maxTime=10)

# Take them off and add them again for Layout: Layout publish.
w.table.selectAll()
w._remove_rows()
check("- takes the highlighted rows off", not w._rows)
p.set_current(code=anim.LAYOUT_CODE)
cmds.select(["backpack:backPack_geo", "ball", "camera1"], replace=True)
w._add_row()
depts = dict((w.table.item(i, 0).text(), w.table.item(i, 2).text()) for i in range(w.table.rowCount()))
publishes = dict((w.table.item(i, 0).text(), w.table.item(i, 4).text()) for i in range(w.table.rowCount()))
check("Layout picked: list says Layout and layout file names",
      depts["ball"] == "Layout" and publishes["ball"] == "EAP_010_010_scout_ball_layout_v001.ma  + map")
calls[:] = []
w._publish()
check("Layout publish gets publish_for=layout", [c[0] for c in calls if c[0] != "cam"] == ["layout"])

# Asset scenes: the picker starts on the scene's asset, + adds it.
cmds.file(new=True, force=True)
os.makedirs(os.path.join(H, "NWF_SHF", "maya", "assets", "prop", "backpack"))
asset_scene = os.path.join(SC, "NWF_SHF", "maya", "assets", "prop", "backpack", "scenes",
                           "backpack_rig_work.ma")
os.makedirs(os.path.dirname(asset_scene))
cmds.file(rename=asset_scene)
cmds.file(save=True, type="mayaAscii")
w.refresh()
check("asset scene: picker on Rigging (from the file name), prop, backpack",
      (p.department(), p.kind(), p.group(), p.name()) == ("rig", "asset", "prop", "backpack")
      and w.objects_btn.isVisibleTo(w))
p.set_current(code=anim.ANIM_CODE, group="EAP_010", name="EAP_010_010", kind="shot")
w._rows[:] = []
w._add_row()
check("a shot department from an asset scene is refused", not w._rows
      and "open one of its scenes first" in w.status._text)
p.set_current(code="model", group="prop", name="backpack", kind="asset")
cmds.polyCube(name="box")
cmds.select("box", replace=True)
w._add_row()
check("+ adds the asset with the selection", [(r["asset"], r["code"], r["objects"])
                                                for r in w._rows] == [("backpack", "model", ["box"])])

# Bringing the window forward doesn't re-read H unless the scene changed
# (user 2026-12-08: moving Publish froze the machine; on Google Drive each
# re-read took ~6 s on Maya's thread). Refresh does.
reads = []
_real_assets, _real_shots = api.list_h_assets, api.list_shots
api.list_h_assets = lambda *a: (reads.append("assets"), _real_assets(*a))[1]
api.list_shots = lambda *a: (reads.append("shots"), _real_shots(*a))[1]
w.refresh(); reads[:] = []
for _ in range(5):
    w._on_activated()
check("activated five times, same scene: H isn't read", reads == [])
[b for b in w.findChildren(QtWidgets.QPushButton) if b.text() == "Refresh"][0].click()
check("Refresh re-reads H", reads != [])
reads[:] = []
cmds.file(rename=os.path.join(SC, *shot_rel, "scenes", "anim_002.ma"))
cmds.file(save=True, type="mayaAscii")
w._on_activated()
check("activated with another scene open: a full refresh, H read", reads != []
      and "anim_002" in w.scene_lbl.text())
api.list_h_assets, api.list_shots = _real_assets, _real_shots
print("%d/%d passed" % (sum(ok), len(ok)))
