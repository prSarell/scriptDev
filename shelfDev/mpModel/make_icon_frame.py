"""
make_icon_frame.py: generates icons/iconModelFrame.png (256x256, rounded
corners), in the style of the other mpModel icons: the shelf's orange, the
end of a shed's frame in white, and the label FRAME.
Run with: mayapy make_icon_frame.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

SIZE = 256
COLOUR = QtGui.QColor("#d9822b")
WHITE = QtGui.QColor("white")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "iconModelFrame.png")

image = QtGui.QImage(SIZE, SIZE, QtGui.QImage.Format_ARGB32)
image.fill(QtCore.Qt.transparent)
p = QtGui.QPainter(image)
p.setRenderHint(QtGui.QPainter.Antialiasing)
p.setPen(QtCore.Qt.NoPen)
p.setBrush(COLOUR)
p.drawRoundedRect(0, 0, SIZE, SIZE, 30, 30)

# The end of a shed: posts, rafters, a truss and its footings.
P = QtCore.QPointF
pen = QtGui.QPen(WHITE, 13, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap, QtCore.Qt.MiterJoin)
p.setPen(pen)
p.setBrush(QtCore.Qt.NoBrush)
outline = QtGui.QPainterPath(P(48, 176))
for q in (P(48, 92), P(128, 36), P(208, 92), P(208, 176)):
    outline.lineTo(q)
p.drawPath(outline)
pen.setWidth(9)
p.setPen(pen)
p.drawLine(P(48, 100), P(208, 100))
pen.setWidth(7)
p.setPen(pen)
for a, b in (((128, 40), (128, 100)), ((88, 66), (88, 100)), ((168, 66), (168, 100)), ((88, 100), (128, 44)), ((168, 100), (128, 44))):
    p.drawLine(P(*a), P(*b))
pen.setWidth(5)
p.setPen(pen)
p.drawLine(P(54, 168), P(202, 108))
p.drawLine(P(54, 108), P(202, 168))
p.setPen(QtCore.Qt.NoPen)
p.setBrush(WHITE)
p.drawRect(QtCore.QRectF(32, 174, 32, 11))
p.drawRect(QtCore.QRectF(192, 174, 32, 11))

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
p.drawText(QtCore.QRectF(0, 190, SIZE, 52), QtCore.Qt.AlignCenter, "FRAME")
p.end()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
image.save(OUT)
print("Saved: %s" % OUT)
