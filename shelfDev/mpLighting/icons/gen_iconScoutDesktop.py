"""Run once in mayapy (or Maya) to generate iconScoutDesktop.png: Scout's
desktop icon (user, 2026-12-10: "RMIT logo colors. blue back ground with a
red fleur-de-lis"). RMIT Blue background, an RMIT Red fleur-de-lis.
256x256, rounded corners. The mpPipe installer makes the desktop
shortcut's .ico from it (pipelineInstaller/install.py, _scout_shortcut);
the shelf button keeps iconScout.png."""
import os
from PySide6 import QtGui, QtCore

RMIT_BLUE = QtGui.QColor("#000054")
RMIT_RED = QtGui.QColor("#E60028")


def _half():
    """The left half of the fleur-de-lis (side petal + foot), in a 64 grid
    centred on x=32; the right half is its mirror."""
    path = QtGui.QPainterPath()
    # side petal: rises from the band, sweeps out and curls back down
    path.moveTo(31, 37)
    path.cubicTo(29, 27, 22, 19, 14, 20)
    path.cubicTo(6, 21, 4, 32, 11, 36)
    path.cubicTo(10, 31, 13, 28.5, 17, 30)
    path.cubicTo(21, 31.5, 24, 34, 25, 37)
    path.closeSubpath()
    # foot: below the band, curling outward
    path.moveTo(31, 42)
    path.cubicTo(30, 48, 24, 53, 17, 52)
    path.cubicTo(14, 52, 12, 49, 14, 46.5)
    path.cubicTo(17, 49, 22, 47, 25, 42)
    path.closeSubpath()
    return path


def gen():
    scale = 4  # 64px design scaled up to 256x256
    size = 64 * scale
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.setPen(QtCore.Qt.PenStyle.NoPen)

    p.setBrush(RMIT_BLUE)
    p.drawRoundedRect(0, 0, size, size, 40, 40)

    p.scale(scale, scale)
    p.translate(0, 1)                    # sit the flower in the middle of the square
    shape = QtGui.QPainterPath()
    # centre petal: a tall pointed leaf
    shape.moveTo(32, 6)
    shape.cubicTo(39, 14, 40, 28, 34.5, 37)
    shape.lineTo(29.5, 37)
    shape.cubicTo(24, 28, 25, 14, 32, 6)
    shape.closeSubpath()
    # centre point below the band
    shape.moveTo(30, 42)
    shape.lineTo(34, 42)
    shape.lineTo(32, 54)
    shape.closeSubpath()
    half = _half()
    shape.addPath(half)
    shape.addPath(QtGui.QTransform(-1, 0, 0, 1, 64, 0).map(half))
    # the band that ties it together
    shape.addRoundedRect(QtCore.QRectF(18, 36.5, 28, 6), 2, 2)
    shape.setFillRule(QtCore.Qt.FillRule.WindingFill)
    p.setBrush(RMIT_RED)
    p.drawPath(shape.simplified())
    p.end()

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iconScoutDesktop.png")
    img.save(out)
    return out


if __name__ == "__main__":
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    print(gen())
