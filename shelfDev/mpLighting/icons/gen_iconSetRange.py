"""Run once in mayapy (or Maya) to generate iconSetRange.png: a timeline
with the shot's range bracketed and a ShotGrid-blue range bar, for Set Range
(pipeDev/buildDev/shotRange.py). 256x256, rounded corners. The same icon is
on the mpLayout and mpAnim shelves: it's copied into their icons folders."""
import os
import shutil
from PySide6 import QtGui, QtCore


def gen():
    scale = 4  # 64px design scaled up to the standard 256x256 shelf icon size
    size = 64 * scale
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    s = lambda v: v * scale

    # dark rounded background (matches the other pipe icons)
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(40, 38, 50))
    p.drawRoundedRect(0, 0, size, size, s(10), s(10))

    # the range bar (from ShotGrid), above the timeline
    blue = QtGui.QColor(95, 168, 255)
    p.setBrush(blue)
    p.drawRoundedRect(QtCore.QRectF(s(17), s(17), s(30), s(10)), s(3), s(3))

    # timeline track with frame ticks
    p.setBrush(QtGui.QColor(70, 68, 84))
    p.drawRoundedRect(QtCore.QRectF(s(7), s(36), s(50), s(8)), s(2), s(2))
    p.setPen(QtGui.QPen(QtGui.QColor(130, 128, 146), s(1)))
    for i in range(11):
        x = s(9 + i * 4.6)
        p.drawLine(QtCore.QPointF(x, s(46.5)), QtCore.QPointF(x, s(49 if i % 5 else 51)))

    # brackets at the range's ends, down onto the timeline
    p.setPen(QtGui.QPen(QtGui.QColor(240, 176, 64), s(2.6), QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    for x, d in ((17, 1), (47, -1)):
        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(s(x + 3 * d), s(31)),
                                        QtCore.QPointF(s(x), s(31)),
                                        QtCore.QPointF(s(x), s(49)),
                                        QtCore.QPointF(s(x + 3 * d), s(49))]))
    p.end()

    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "iconSetRange.png")
    img.save(out)
    for shelf in ("mpLayout", "mpAnim"):
        shutil.copyfile(out, os.path.join(here, "..", "..", shelf, "icons", "iconSetRange.png"))
    return out


if __name__ == "__main__":
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    print(gen())
