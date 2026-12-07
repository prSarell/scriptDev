"""
Layout Tool: Snap to Surface (mpLayout shelf)
Snap objects onto a surface (user, 2026-12-08: "select a number of objects
(the last in the list being the object that is snapped to) define which
translates or rotates I want the snap applied to define if the snap occurs
in object or world space"; first use: grass clumps onto the ground).

    Select the objects, then the surface (a polygon mesh) last.

For each object, from its pivot:

    Drop down      a ray straight down (the scene's up axis) finds the
                   surface; up too, if the object is below it. A miss is
                   reported and the object left where it is.
    Closest point  the nearest point on the surface.

    Translate X/Y/Z  which axes of the move to the surface are applied.
    Rotate X/Y/Z     tilt the object so its up axis follows the surface
                     normal there, only around the ticked axes.
    World / Object   whether those axes are the world's or each object's
                     own (as it stands before the snap).

One Snap is one undo. The window remembers its settings (optionVars).
snap() does the work and can be called without the window (tests).

Dev launch (Script Editor, Python tab):

    import sys, importlib
    p = r"C:\\Users\\scout\\Documents\\maya\\scriptDev\\pipeDev\\layoutDev"
    if p not in sys.path: sys.path.insert(0, p)
    import layoutTool_snap; importlib.reload(layoutTool_snap); layoutTool_snap.show()
"""

import maya.cmds as cmds
import maya.api.OpenMaya as om

TITLE = "Snap to Surface"
DROP, CLOSEST = "drop", "closest"
WORLD, OBJECT = "world", "object"
AXES = ("x", "y", "z")
UP_AXES = {"+X": (1, 0, 0), "+Y": (0, 1, 0), "+Z": (0, 0, 1),
           "-X": (-1, 0, 0), "-Y": (0, -1, 0), "-Z": (0, 0, -1)}
RAY_REACH = 1.0e6


class SnapError(Exception):
    pass


# ---------------------------------------------------------------------------
# The work
# ---------------------------------------------------------------------------

def _mesh_fn(node):
    shapes = cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True,
                                type="mesh") or []
    if cmds.nodeType(node) == "mesh":
        shapes = [cmds.ls(node, long=True)[0]]
    if not shapes:
        raise SnapError("The last thing selected, %s, isn't a polygon mesh: select the "
                        "objects, then the surface to snap to last." % node)
    return om.MFnMesh(om.MSelectionList().add(shapes[0]).getDagPath(0))


def _world_up():
    return om.MVector(0, 0, 1) if cmds.upAxis(query=True, axis=True) == "z" \
        else om.MVector(0, 1, 0)


def _rotation(obj):
    """The object's world rotation as a quaternion (scale left out)."""
    matrix = om.MMatrix(cmds.xform(obj, query=True, worldSpace=True, matrix=True))
    return om.MTransformationMatrix(matrix).rotation(asQuaternion=True)


def surface_hit(mesh, point, how=DROP):
    """(point, normal) on the mesh for a world point, or None (a drop that
    misses)."""
    if how == CLOSEST:
        hit, normal, _ = mesh.getClosestPointAndNormal(om.MPoint(point), om.MSpace.kWorld)
        return om.MPoint(hit), om.MVector(normal).normal()
    down = -_world_up()
    # Both ways along the ray: the nearest hit, below or above the pivot.
    found = mesh.closestIntersection(om.MFloatPoint(point), om.MFloatVector(down),
                                     om.MSpace.kWorld, RAY_REACH, True)
    if not found or found[2] < 0:                  # a miss
        return None
    hit = found[0]
    normal = mesh.getClosestNormal(om.MPoint(hit), om.MSpace.kWorld)[0]
    return om.MPoint(hit), om.MVector(normal).normal()


def _keep_axes(vector, axes, frame=None):
    """vector with only the ticked axes kept: the world's axes, or those of
    frame (a quaternion: the object's own axes)."""
    v = om.MVector(vector)
    if frame is not None:
        v = v.rotateBy(frame.inverse())
    v = om.MVector(*[c if a in axes else 0.0 for c, a in zip((v.x, v.y, v.z), AXES)])
    return v.rotateBy(frame) if frame is not None else v


def _tilt(obj, normal, up_axis, axes, space):
    """Rotate obj so its up axis turns to the normal, only around the ticked
    axes. Returns True if it turned."""
    current = _rotation(obj)
    up = om.MVector(*UP_AXES[up_axis]).rotateBy(current)
    turn = up.rotateTo(normal)                     # world-space, shortest way round
    if space == OBJECT:
        turn = current * turn * current.inverse()  # the same turn about the object's axes
    euler = turn.asEulerRotation()
    angles = [om.MAngle(v).asDegrees() if a in axes else 0.0
              for v, a in zip((euler.x, euler.y, euler.z), AXES)]
    if not any(abs(a) > 1e-6 for a in angles):
        return False
    cmds.rotate(*angles, obj, relative=True, **({"objectSpace": True} if space == OBJECT
                                               else {"worldSpace": True}))
    return True


def snap(objects, surface, translate=AXES, rotate=(), space=WORLD, how=DROP, up_axis="+Y"):
    """Snap each object's pivot onto the surface. Returns (snapped, problems)."""
    mesh = _mesh_fn(surface)
    snapped, problems = [], []
    for obj in objects:
        name = obj.split("|")[-1]
        # Maya skips a locked or connected channel with only a warning, so
        # check first: a world-space move or turn can need any of the three.
        stuck = [attr for attr, axes in (("translate", translate), ("rotate", rotate)) if axes
                 for a in AXES if not cmds.getAttr("%s.%s%s" % (obj, attr, a.upper()),
                                                   settable=True)]
        if stuck:
            problems.append("%s: %s locked or driven." % (name, ", ".join(stuck)))
            continue
        try:
            pivot = om.MPoint(cmds.xform(obj, query=True, worldSpace=True, rotatePivot=True))
            found = surface_hit(mesh, pivot, how)
            if not found:
                problems.append("%s: no surface straight above or below it." % name)
                continue
            hit, normal = found
            frame = _rotation(obj) if space == OBJECT else None
            if rotate:
                _tilt(obj, normal, up_axis, rotate, space)
            move = _keep_axes(hit - pivot, translate, frame)
            if move.length() > 1e-9:
                cmds.move(move.x, move.y, move.z, obj, relative=True, worldSpace=True)
            snapped.append(name)
        except RuntimeError as e:          # locked or connected channels
            problems.append("%s: %s" % (name, str(e).strip()))
    return snapped, problems


def snap_selection(**options):
    """The selection: objects, then the surface last."""
    selection = cmds.ls(selection=True, long=True, transforms=True) or []
    if len(selection) < 2:
        raise SnapError("Select the objects to snap, then the surface last (at least two "
                        "things).")
    objects, surface = selection[:-1], selection[-1]
    cmds.undoInfo(openChunk=True, chunkName="snapToSurface")
    try:
        result = snap(objects, surface, **options)
        cmds.select(selection, replace=True)        # inside the chunk: one undo
    finally:
        cmds.undoInfo(closeChunk=True)
    return result


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

_window = None
PREFIX = "mpSnapToSurface_"


def _pref(name, default):
    key = PREFIX + name
    return cmds.optionVar(query=key) if cmds.optionVar(exists=key) else default


def _maya_main_window():
    import shiboken6
    from PySide6 import QtWidgets
    import maya.OpenMayaUI as omui
    ptr = omui.MQtUtil.mainWindow()
    return shiboken6.wrapInstance(int(ptr), QtWidgets.QWidget) if ptr else None


def show():
    global _window
    from PySide6 import QtWidgets, QtCore

    class SnapWindow(QtWidgets.QDialog):
        def __init__(self, parent=None):
            super(SnapWindow, self).__init__(parent)
            self.setWindowTitle(TITLE)
            self.setWindowFlags(self.windowFlags() | QtCore.Qt.Tool)
            layout = QtWidgets.QVBoxLayout(self)
            layout.addWidget(QtWidgets.QLabel("Select the objects, then the surface last."))
            form = QtWidgets.QFormLayout()
            self.how = QtWidgets.QComboBox()
            self.how.addItem("Drop down onto it", DROP)
            self.how.addItem("Closest point", CLOSEST)
            self.how.setToolTip("Drop down: a ray straight down from each object's pivot (up "
                                "too, if it's below the surface).\nClosest point: the nearest "
                                "point on the surface.")
            self.how.setCurrentIndex(max(0, self.how.findData(_pref("how", DROP))))
            form.addRow("Find surface", self.how)
            self.boxes = {}
            for kind, default in (("translate", "xyz"), ("rotate", "")):
                row = QtWidgets.QHBoxLayout()
                for a in AXES:
                    box = QtWidgets.QCheckBox(a.upper())
                    box.setChecked(a in _pref(kind, default))
                    row.addWidget(box)
                    self.boxes[(kind, a)] = box
                row.addStretch(1)
                form.addRow(kind.capitalize(), row)
            space_row = QtWidgets.QHBoxLayout()
            self.world = QtWidgets.QRadioButton("World")
            self.object = QtWidgets.QRadioButton("Object")
            (self.object if _pref("space", WORLD) == OBJECT else self.world).setChecked(True)
            space_row.addWidget(self.world)
            space_row.addWidget(self.object)
            space_row.addStretch(1)
            form.addRow("Space", space_row)
            self.up = QtWidgets.QComboBox()
            self.up.addItems(list(UP_AXES))
            self.up.setCurrentText(_pref("up", "+Y"))
            self.up.setToolTip("The object's own axis that points up: Rotate turns it to "
                               "the surface's normal.")
            form.addRow("Object up axis", self.up)
            layout.addLayout(form)
            go = QtWidgets.QPushButton("Snap")
            go.clicked.connect(self.run)
            layout.addWidget(go)
            self.status = QtWidgets.QLabel("")
            self.status.setWordWrap(True)
            layout.addWidget(self.status)

        def options(self):
            pick = lambda kind: "".join(a for a in AXES if self.boxes[(kind, a)].isChecked())
            return {"translate": pick("translate"), "rotate": pick("rotate"),
                    "space": OBJECT if self.object.isChecked() else WORLD,
                    "how": self.how.currentData(), "up_axis": self.up.currentText()}

        def run(self):
            options = self.options()
            for name, key in (("translate", "translate"), ("rotate", "rotate"),
                              ("space", "space"), ("how", "how"), ("up", "up_axis")):
                cmds.optionVar(stringValue=(PREFIX + name, options[key]))
            if not options["translate"] and not options["rotate"]:
                return self.status.setText("Tick at least one Translate or Rotate axis.")
            try:
                snapped, problems = snap_selection(**options)
            except SnapError as e:
                return self.status.setText(str(e))
            text = "Snapped %d object(s)." % len(snapped)
            if problems:
                text += "\nNot snapped:\n" + "\n".join(problems[:10]) + (
                    "\n...and %d more" % (len(problems) - 10) if len(problems) > 10 else "")
            self.status.setText(text)

    if _window is not None:
        try:
            _window.close()
            _window.deleteLater()
        except RuntimeError:
            pass
    _window = SnapWindow(_maya_main_window())
    _window.show()
    return _window


def run():
    """The shelf button."""
    return show()
