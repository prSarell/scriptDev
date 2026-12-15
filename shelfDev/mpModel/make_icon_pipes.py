"""
make_icon_pipes.py: generates icons/iconModelPipes.png (256x256, rounded
corners), in the style of the other mpModel icons: the shelf's orange, pipes
round a bend in white, and the label PIPES.
Run with: mayapy make_icon_pipes.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

SIZE = 256
COLOUR = QtGui.QColor("#d9822b")
WHITE = QtGui.QColor("white")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "iconModelPipes.png")

image = QtGui.QImage(SIZE, SIZE, QtGui.QImage.Format_ARGB32)
image.fill(QtCore.Qt.transparent)
p = QtGui.QPainter(image)
p.setRenderHint(QtGui.QPainter.Antialiasing)
p.setPen(QtCore.Qt.NoPen)
p.setBrush(COLOUR)
p.drawRoundedRect(0, 0, SIZE, SIZE, 30, 30)

# Three pipes side by side round a bend, with flanges and a valve wheel.
P = QtCore.QPointF
p.setBrush(QtCore.Qt.NoBrush)
for r in (24, 58, 92):                  # all bending about the same centre
    path = QtGui.QPainterPath(P(24, 84 + r))
    path.lineTo(P(142, 84 + r))
    path.arcTo(QtCore.QRectF(142 - r, 84 - r, 2 * r, 2 * r), -90, 90)
    path.lineTo(P(142 + r, 26))
    p.setPen(QtGui.QPen(WHITE, 20, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
    p.drawPath(path)
p.setPen(QtCore.Qt.NoPen)
p.setBrush(WHITE)
for n in range(3):
    p.drawRect(QtCore.QRectF(104, 176 - n * 34 - 15, 10, 30))
p.setBrush(COLOUR)
p.drawEllipse(P(62, 142), 33, 33)
p.setBrush(QtCore.Qt.NoBrush)
p.setPen(QtGui.QPen(WHITE, 8))
p.drawEllipse(P(62, 142), 24, 24)
p.drawLine(P(38, 142), P(86, 142))
p.drawLine(P(62, 118), P(62, 166))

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
p.drawText(QtCore.QRectF(0, 190, SIZE, 52), QtCore.Qt.AlignCenter, "PIPES")
p.end()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
image.save(OUT)
print("Saved: %s" % OUT)
