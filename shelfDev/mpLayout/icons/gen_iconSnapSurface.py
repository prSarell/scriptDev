"""Run once in mayapy (or Maya) to generate iconSnapSurface.png: a grass
clump dropping onto a sloped ground, for Snap to Surface
(pipeDev/layoutDev/layoutTool_snap.py). 256x256, rounded corners."""
import os
from PySide6 import QtGui, QtCore


def gen():
    scale = 4  # 64px design scaled up to the standard 256x256 shelf icon size
    size = 64 * scale
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    s = lambda v: v * scale
    pt = lambda x, y: QtCore.QPointF(s(x), s(y))

    # dark rounded background (matches the other pipe icons)
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(40, 38, 50))
    p.drawRoundedRect(0, 0, size, size, s(10), s(10))

    # sloped ground
    p.setBrush(QtGui.QColor(120, 92, 64))
    p.drawPolygon(QtGui.QPolygonF([pt(6, 50), pt(58, 38), pt(58, 58), pt(6, 58)]))
    p.setPen(QtGui.QPen(QtGui.QColor(160, 124, 84), s(1.6)))
    p.drawLine(pt(6, 50), pt(58, 38))

    # the clump, tilted to the slope, its base on the ground
    green = QtGui.QColor(98, 195, 112)
    p.setPen(QtGui.QPen(green, s(2.4), QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap))
    p.save()
    p.translate(pt(38, 42.5))
    p.rotate(-13)
    for dx, tip_x, tip_y in ((-4, -9, -16), (-1.5, -3, -20), (1, 2, -21), (3.5, 8, -16),
                             (0, 0, -15)):
        path = QtGui.QPainterPath(pt(dx, 0))
        path.quadTo(pt(dx * 0.6, tip_y * 0.6), pt(tip_x, tip_y))
        p.drawPath(path)
    p.restore()

    # drop arrow, above the left of the ground
    blue = QtGui.QColor(95, 168, 255)
    p.setPen(QtGui.QPen(blue, s(2.6), QtCore.Qt.PenStyle.DashLine, QtCore.Qt.PenCapStyle.RoundCap))
    p.drawLine(pt(17, 10), pt(17, 36))
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(blue)
    p.drawPolygon(QtGui.QPolygonF([pt(11.5, 35), pt(22.5, 35), pt(17, 43)]))
    p.end()

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iconSnapSurface.png")
    img.save(out)
    return out


if __name__ == "__main__":
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    print(gen())
