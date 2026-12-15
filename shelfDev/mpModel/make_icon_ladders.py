"""
make_icon_ladders.py: generates icons/iconModelLadders.png (256x256, rounded
corners), in the style of the other mpModel icons: the shelf's orange, a
ladder and scaffolding in white, and the label LADDERS.
Run with: mayapy make_icon_ladders.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

SIZE = 256
COLOUR = QtGui.QColor("#d9822b")
WHITE = QtGui.QColor("white")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "iconModelLadders.png")

image = QtGui.QImage(SIZE, SIZE, QtGui.QImage.Format_ARGB32)
image.fill(QtCore.Qt.transparent)
p = QtGui.QPainter(image)
p.setRenderHint(QtGui.QPainter.Antialiasing)
p.setPen(QtCore.Qt.NoPen)
p.setBrush(COLOUR)
p.drawRoundedRect(0, 0, SIZE, SIZE, 30, 30)

# A ladder, beside a bay of scaffolding.
P = QtCore.QPointF


def lines(width, pairs):
    p.setPen(QtGui.QPen(WHITE, width, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
    for a, b in pairs:
        p.drawLine(P(*a), P(*b))


lines(11, [((44, 30), (44, 184)), ((92, 30), (92, 184))])
lines(8, [((44, y), (92, y)) for y in range(48, 180, 24)])
lines(9, [((128, 30), (128, 184)), ((212, 30), (212, 184))])
lines(12, [((118, 82), (222, 82)), ((118, 138), (222, 138))])
lines(6, [((128, 44), (212, 44)), ((128, 62), (212, 62)), ((128, 100), (212, 100)), ((132, 180), (208, 144)), ((132, 144), (208, 180))])
p.setPen(QtCore.Qt.NoPen)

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
font.setPixelSize(42)
p.setFont(font)
p.setPen(WHITE)
p.drawText(QtCore.QRectF(0, 190, SIZE, 52), QtCore.Qt.AlignCenter, "LADDERS")
p.end()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
image.save(OUT)
print("Saved: %s" % OUT)
