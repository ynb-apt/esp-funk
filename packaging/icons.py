"""Draws the icons for the packages from esp_funk/icon.svg into the given folder."""
import struct
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtSvg

ICON = QtSvg.QSvgRenderer(str(Path(__file__).resolve().parent.parent / "esp_funk" / "icon.svg"))
MAC = {"ic07": 128, "ic08": 256, "ic09": 512, "ic10": 1024, "ic11": 32, "ic12": 64, "ic13": 256, "ic14": 512}


def png(size, margin=0.0):
    """The icon as a PNG file, with a margin as a part of the size."""
    picture = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32)
    picture.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(picture)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    ICON.render(painter, QtCore.QRectF(0, 0, size, size).adjusted(*(size * margin * n for n in (1, 1, -1, -1))))
    painter.end()
    data = QtCore.QBuffer()
    data.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    picture.save(data, "PNG")
    return data.data().data()


def ico(sizes):
    """Windows: a list of the pictures, then the pictures."""
    pictures = [png(n) for n in sizes]
    head, at = struct.pack("<3H", 0, 1, len(sizes)), 6 + 16 * len(sizes)
    for n, data in zip(sizes, pictures):
        head += struct.pack("<4B2H2I", n % 256, n % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return head + b"".join(pictures)


def icns():
    """macOS: every picture with its kind and length. Icons keep some distance from the edge there."""
    parts = [(kind, png(n, 96 / 1024)) for kind, n in MAC.items()]
    data = b"".join(kind.encode() + struct.pack(">I", 8 + len(p)) + p for kind, p in parts)
    return b"icns" + struct.pack(">I", 8 + len(data)) + data


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "esp-funk.png").write_bytes(png(256))
    (folder / "esp-funk.ico").write_bytes(ico((16, 24, 32, 48, 64, 128, 256)))
    (folder / "esp-funk.icns").write_bytes(icns())
