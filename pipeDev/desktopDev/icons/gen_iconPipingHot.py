"""
Make pipingHot's icon: the pipe's Outliner logo (shelfDev/mpPipe/icons/
iconPipeOutliner.png, a red stepped disc in a navy ring) redrawn at full
size, so it stays sharp on a desktop.

Writes, next to this file:
    pipingHot.png   256x256, the window / Dock icon
    pipingHot.ico   16-256 px in one file, for the Windows desktop shortcut

Run with any Python that has PySide6 (the desktop tool's .venv, or mayapy):
    python gen_iconPipingHot.py
"""

import os
import struct

from PySide6 import QtCore, QtGui

HERE = os.path.dirname(os.path.abspath(__file__))
NAVY = QtGui.QColor("#000054")
RED = QtGui.QColor("#e61e2a")
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def draw(size):
    """The logo as a size x size QImage, drawn on a 20-unit grid like the
    Outliner original."""
    image = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32)
    image.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(image)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.scale(size / 20.0, size / 20.0)
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(NAVY)
    p.drawEllipse(QtCore.QRectF(0, 0, 20, 20))
    # The red disc, its left side cut back except a tab in the middle (the
    # step in the original).
    disc = QtGui.QPainterPath()
    disc.addEllipse(QtCore.QRectF(2, 2, 16, 16))
    keep = QtGui.QPainterPath()
    keep.setFillRule(QtCore.Qt.WindingFill)     # the overlap stays in
    keep.addRect(QtCore.QRectF(5, 0, 15, 20))
    keep.addRect(QtCore.QRectF(0, 8, 20, 4))
    p.setBrush(RED)
    p.drawPath(disc.intersected(keep.simplified()))
    p.end()
    return image


def _png_bytes(image):
    data = QtCore.QByteArray()
    buf = QtCore.QBuffer(data)
    buf.open(QtCore.QIODevice.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    return bytes(data)


def write_ico(path, sizes=ICO_SIZES):
    """A Windows .ico holding a PNG per size (Vista+ reads PNG entries)."""
    pngs = [(s, _png_bytes(draw(s))) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = len(header) + 16 * len(pngs)
    entries, blobs = b"", b""
    for s, png in pngs:
        side = 0 if s >= 256 else s         # 0 means 256 in an .ico
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    with open(path, "wb") as f:
        f.write(header + entries + blobs)


if __name__ == "__main__":
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    draw(256).save(os.path.join(HERE, "pipingHot.png"))
    write_ico(os.path.join(HERE, "pipingHot.ico"))
    print("Wrote pipingHot.png and pipingHot.ico in", HERE)
