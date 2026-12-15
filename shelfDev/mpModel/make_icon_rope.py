"""
make_icon_rope.py: generates icons/iconModelRope.png (256x256, rounded
corners), in the style of the other mpModel icons: the shelf's orange, a
white coil of rope with a loose end, and the label ROPE.
Run with: mayapy make_icon_rope.py
"""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

SIZE = 256
COLOUR = QtGui.QColor("#d9822b")
WHITE = QtGui.QColor("white")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "iconModelRope.png")

image = QtGui.QImage(SIZE, SIZE, QtGui.QImage.Format_ARGB32)
image.fill(QtCore.Qt.transparent)
p = QtGui.QPainter(image)
p.setRenderHint(QtGui.QPainter.Antialiasing)
p.setPen(QtCore.Qt.NoPen)
p.setBrush(COLOUR)
p.drawRoundedRect(0, 0, SIZE, SIZE, 30, 30)

# A spiral coil seen from a little above, its outer end trailing off.
P = QtCore.QPointF
points = []
for i in range(361):
    a = i / 360.0 * 2.5 * 2 * math.pi
    r = 30 + 64 * i / 360.0
    points.append(P(118 + r * math.cos(a + math.pi / 2 - 5 * math.pi),
                    100 + 0.8 * r * math.sin(a + math.pi / 2 - 5 * math.pi)))
path = QtGui.QPainterPath(points[0])
for q in points[1:]:
    path.lineTo(q)
if points[-1].y() > 100:        # ends at the bottom: run off to the right
    path.cubicTo(P(90, 175) if points[-1].x() > points[-2].x() else points[-1],
                 P(190, 178), P(226, 160))
p.setBrush(QtCore.Qt.NoBrush)
p.setPen(QtGui.QPen(WHITE, 19, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
p.drawPath(path)

# Slanted nicks along it, so it reads as twisted rope.
p.setPen(QtGui.QPen(COLOUR, 4, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
length = path.length()
for k in range(1, int(length / 17)):
    t = path.percentAtLength(k * 17)
    c = path.pointAtPercent(t)
    a = math.radians(-path.angleAtPercent(t)) + math.radians(55)
    d = P(math.cos(a) * 9, math.sin(a) * 9)
    p.drawLine(c - d, c + d)

# Offscreen Qt has no system fonts: load Arial Bold (Windows, else Mac).
fonts = [os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", "arialbd.ttf"),
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
family = []
for font_file in fonts:
    if os.path.isfile(font_file):
        family = QtGui.QFontDatabase.applicationFontFamilies(
            QtGui.QFontDatabase.addApplicationFont(font_file))
        break
font = QtGui.QFont(family[0] if family else "Arial", 1, QtGui.QFont.Bold)
font.setPixelSize(44)
p.setFont(font)
p.setPen(WHITE)
p.drawText(QtCore.QRectF(0, 190, SIZE, 52), QtCore.Qt.AlignCenter, "ROPE")
p.end()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
image.save(OUT)
print("Saved: %s" % OUT)
