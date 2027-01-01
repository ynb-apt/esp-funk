"""Draws the icons for the packages from esp_funk/icon.svg into the given folder."""
import sys
from pathlib import Path

from PIL import Image
from PySide6 import QtCore, QtGui, QtSvg

folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
picture = QtGui.QImage(1024, 1024, QtGui.QImage.Format.Format_ARGB32)
picture.fill(QtCore.Qt.GlobalColor.transparent)
painter = QtGui.QPainter(picture)
QtSvg.QSvgRenderer(str(Path(__file__).resolve().parent.parent / "esp_funk" / "icon.svg")).render(painter)
painter.end()
picture.save(str(folder / "esp-funk-1024.png"))
large = Image.open(folder / "esp-funk-1024.png")
large.resize((256, 256), Image.Resampling.LANCZOS).save(folder / "esp-funk.png")
large.save(folder / "esp-funk.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
# icons on macOS keep some distance from the edge
mac = Image.new("RGBA", (1024, 1024))
mac.paste(large.resize((832, 832), Image.Resampling.LANCZOS), (96, 96))
mac.save(folder / "esp-funk.icns")
