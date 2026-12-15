"""
make_icon_panels.py: generates icons/iconModelPanels.png (256x256, rounded
corners), in the style of the other mpModel icons: the shelf's orange, white
riveted plates round a strip of windows, and the label PANELS.
Run with: mayapy make_icon_panels.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

SIZE = 256
COLOUR = QtGui.QColor("#d9822b")
WHITE = QtGui.QColor("white")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "iconModelPanels.png")

image = QtGui.QImage(SIZE, SIZE, QtGui.QImage.Format_ARGB32)
image.fill(QtCore.Qt.transparent)
p = QtGui.QPainter(image)
p.setRenderHint(QtGui.QPainter.Antialiasing)
p.setPen(QtCore.Qt.NoPen)
p.setBrush(COLOUR)
p.drawRoundedRect(0, 0, SIZE, SIZE, 30, 30)

# Riveted plates in staggered rows, one lifting at the corner, and a window.
P = QtCore.QPointF
R = QtCore.QRectF
p.setBrush(WHITE)
for x, y, w, h in ((26, 26, 96, 48), (130, 26, 100, 48), (26, 82, 56, 48), (26, 138, 96, 48)):
    p.drawRoundedRect(R(x, y, w, h), 5, 5)
peel = QtGui.QPainterPath(P(130, 138))
for q in (P(230, 138), P(230, 164), P(204, 186), P(130, 186)):
    peel.lineTo(q)
p.drawPath(peel)
p.setBrush(QtGui.QColor("#f6d3ab"))
p.drawPolygon(QtGui.QPolygonF([P(230, 164), P(204, 186), P(203, 161)]))
p.setBrush(WHITE)
p.drawRoundedRect(R(90, 82, 140, 48), 5, 5)
p.setBrush(COLOUR)
for k in range(4):
    p.drawRect(R(98 + k * 32, 90, 27, 32))
for x, y, w, h in ((26, 26, 96, 48), (130, 26, 100, 48), (26, 82, 56, 48), (26, 138, 96, 48), (130, 138, 70, 48)):
    for cx in (x + 9, x + w - 9):
        for cy in (y + 9, y + h - 9):
            p.drawEllipse(P(cx, cy), 3.6, 3.6)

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
p.drawText(QtCore.QRectF(0, 190, SIZE, 52), QtCore.Qt.AlignCenter, "PANELS")
p.end()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
image.save(OUT)
print("Saved: %s" % OUT)
