"""Look and feel: colors, style sheet, icons, color maps, and numbers the way the language writes them."""
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtSvg
from PySide6.QtCore import Qt

from . import i18n
from .i18n import N_

BLACK, TEXT, SOFT, FAINT = "#000000", "#f0f0f0", "#a6a6a6", "#7c7c7c"
LINE, RAISED, PRESSED = "#242424", "#131313", "#262626"
AMBER, RED, GREEN = "#ffb000", "#ff453a", "#30d158"
ARROW = (Path(__file__).resolve().parent / "arrow.svg").as_posix()

STYLE = f"""
* {{ outline: none; }}
QWidget {{ background: {BLACK}; color: {TEXT}; font-size: 14px; }}
QLabel[role="soft"] {{ color: {SOFT}; }}
QLabel[role="caption"] {{ color: {FAINT}; font-size: 12px; }}
QLabel[role="title"] {{ font-size: 17px; font-weight: 600; }}
QLabel[role="big"] {{ font-size: 34px; font-weight: 300; }}
QFrame[role="line"] {{ background: {LINE}; border: none; }}
QPushButton {{ background: {RAISED}; border: 1px solid transparent; border-radius: 9px; padding: 8px 14px; }}
QPushButton:hover {{ background: {PRESSED}; }}
QPushButton:pressed {{ background: #333333; }}
QPushButton:disabled {{ color: #555555; }}
QPushButton:focus {{ border-color: {AMBER}; }}
QPushButton[kind="main"] {{ background: {AMBER}; color: {BLACK}; font-weight: 600; }}
QPushButton[kind="main"]:hover {{ background: #ffc23d; }}
QPushButton[kind="main"]:disabled {{ background: {RAISED}; color: #555555; }}
QPushButton[kind="main"]:focus {{ border-color: white; }}
QPushButton[kind="flat"] {{ background: transparent; }}
QPushButton[kind="flat"]:hover {{ background: {PRESSED}; }}
QPushButton[kind="flat"]:focus {{ border-color: {AMBER}; }}
QPushButton[kind="flat"]:checked {{ background: {PRESSED}; }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QPushButton[kind="tab"] {{ background: transparent; color: {SOFT}; border: none; border-bottom: 2px solid transparent;
    border-radius: 0; padding: 12px 4px 10px; font-size: 15px; }}
QPushButton[kind="tab"]:hover {{ color: {TEXT}; }}
QPushButton[kind="tab"]:checked {{ color: {TEXT}; border-bottom-color: {AMBER}; font-weight: 600; }}
QPushButton[kind="tab"]:focus {{ color: {AMBER}; }}
QPushButton[kind="part"] {{ background: transparent; color: {SOFT}; border: 1px solid transparent; border-radius: 7px;
    padding: 5px 11px; }}
QPushButton[kind="part"]:hover {{ color: {TEXT}; }}
QPushButton[kind="part"]:checked {{ background: {PRESSED}; color: {TEXT}; }}
QPushButton[kind="part"]:focus {{ border-color: {AMBER}; }}
QPushButton[kind="chip"] {{ background: transparent; border: 1px solid #3a3a3a; border-radius: 13px; padding: 4px 12px; }}
QPushButton[kind="chip"]:hover {{ border-color: {AMBER}; color: {AMBER}; }}
QPushButton[kind="chip"]:checked {{ border-color: {AMBER}; color: {AMBER}; }}
QPushButton[kind="row"] {{ background: transparent; border-radius: 9px; padding: 0; text-align: left; }}
QPushButton[kind="row"]:hover {{ background: {RAISED}; }}
QPushButton[kind="row"]:focus {{ border-color: {AMBER}; }}
QFrame[role="parts"] {{ border: 1px solid {LINE}; border-radius: 9px; }}
QSlider {{ background: transparent; min-height: 22px; }}
QSlider::groove:horizontal {{ height: 3px; background: #3a3a3a; border-radius: 1px; }}
QSlider::sub-page:horizontal {{ background: {AMBER}; border-radius: 1px; }}
QSlider::sub-page:horizontal:disabled {{ background: #4a4a4a; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; background: {TEXT}; }}
QSlider::handle:horizontal:focus {{ background: {AMBER}; }}
QSlider::handle:horizontal:disabled {{ background: #6a6a6a; }}
QLineEdit, QAbstractSpinBox, QComboBox {{ background: {RAISED}; border: 1px solid transparent; border-radius: 9px;
    padding: 6px 10px; selection-background-color: {AMBER}; selection-color: {BLACK}; }}
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {{ border-color: {AMBER}; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{ARROW}"); width: 18px; height: 18px; }}
QComboBox QAbstractItemView {{ background: #0d0d0d; border: 1px solid {LINE}; selection-background-color: {PRESSED};
    selection-color: {TEXT}; padding: 4px; }}
QMenu {{ background: #0d0d0d; border: 1px solid #333333; padding: 6px; }}
QMenu::item {{ padding: 8px 26px 8px 14px; border-radius: 6px; background: transparent; }}
QMenu::item:selected {{ background: {PRESSED}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 8px; }}
QToolTip {{ background: #1a1a1a; color: {TEXT}; border: 1px solid #3a3a3a; padding: 5px; }}
QScrollArea, QListWidget {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #3a3a3a; border-radius: 3px; min-height: 30px; margin: 0 1px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none;
    height: 0; width: 0; }}
QSplitter::handle {{ background: {LINE}; }}
"""

# lines on a 24 x 24 grid
ICONS = {
    "signals": "M4 19v-5M9 19V6M14 19v-9M19 19V9",
    "discover": "M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18M15.5 8.5l-2 5l-5 2l2-5z",
    "bookmarks": "M7 4h10v16l-5-4l-5 4z",
    "recordings": "M4 7a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z",
    "settings": "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
    "help": "M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18M9.6 9.5a2.5 2.5 0 1 1 3.4 2.4c-.7.3-1 .8-1 1.6M12 16.6v.1",
    "sound": "M4 10v4h3l4 3.5v-11L7 10zM15 9.5a3.5 3.5 0 0 1 0 5M17.5 7a7 7 0 0 1 0 10",
    "mute": "M4 10v4h3l4 3.5v-11L7 10zM15.5 9.5l5 5M20.5 9.5l-5 5",
    "play": "M8 5.5v13l10.5-6.5z",
    "pause": "M8.5 6v12M15.5 6v12",
    "left": "M14.5 6l-6 6l6 6",
    "right": "M9.5 6l6 6l-6 6",
    "close": "M6.5 6.5l11 11M17.5 6.5l-11 11",
    "trash": "M5 7h14M10 7V4.5h4V7M7 7l.8 12.5h8.4L17 7M10.2 10.5v5.5M13.8 10.5v5.5",
    "pen": "M5 19l1-4L16 5l3 3L9 18zM14 7l3 3",
}


def dot(color, size=10):
    pix = QtGui.QPixmap(size * 3, size * 3)
    pix.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(color))
    p.drawEllipse(2, 2, size * 3 - 4, size * 3 - 4)
    p.end()
    return QtGui.QIcon(pix)


def icon(name, color=TEXT, size=22, on=None):
    """on: color while the button is checked."""
    out = QtGui.QIcon(_pixmap(name, color, size))
    if on:
        out.addPixmap(_pixmap(name, on, size), QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.On)
    return out


def _pixmap(name, color, size):
    solid = name == "play"
    path = f"<path d='{ICONS[name]}' fill='{color if solid else 'none'}' stroke='{color}' stroke-width='1.7' " \
           "stroke-linecap='round' stroke-linejoin='round'/>"
    svg = f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>{path}</svg>"
    pix = QtGui.QPixmap(size * 3, size * 3)                 # sharp on high-density screens, too
    pix.fill(Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pix)
    QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode())).render(painter)
    painter.end()
    return pix


# Color maps for the waterfall. All of them start at true black: noise stays dark, signals glow.
PALETTES = {
    N_("Ember"): ["#000000", "#2a0b3d", "#7a1a5c", "#d1403c", "#fb8d1e", "#ffd95a", "#fffbe6"],
    N_("Amber"): ["#000000", "#2b1500", "#6b3700", "#b86800", "#ffb000", "#ffdb85", "#ffffff"],
    N_("Ice"): ["#000000", "#03204a", "#07508c", "#1390c4", "#4fd0e8", "#b4f0f2", "#ffffff"],
    N_("Gray"): ["#000000", "#2a2a2a", "#555555", "#808080", "#aaaaaa", "#d5d5d5", "#ffffff"],
}


def lut(name):
    stops = np.array([QtGui.QColor(c).getRgb()[:3] for c in PALETTES.get(name, PALETTES["Ember"])], float)
    x = np.linspace(0, len(stops) - 1, 256)
    return np.stack([np.interp(x, np.arange(len(stops)), stops[:, i]) for i in range(3)], 1).astype(np.uint8)


def num(x, digits=0):
    """Number with the decimal separator of the chosen language."""
    return f"{x:.{digits}f}".replace("-", "−").replace(".", i18n.decimal)


def trim(x):
    """Number with one decimal place, or none if that would be a zero."""
    return num(x, 1).removesuffix(i18n.decimal + "0")


def mhz(hz, digits=3):
    return f"{num(hz / 1e6, digits)} MHz"


def width_text(hz):
    return f"{trim(hz / 1e6)} MHz" if hz >= 1e6 else f"{trim(hz / 1e3)} kHz"


def clock(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m // 60}:{m % 60:02d}:{s:02d}" if m >= 60 else f"{m}:{s:02d}"


def parse_mhz(text):
    """Understands '1883.52', '1883,52', '1,883.52', '2.4 GHz' or '433920 kHz'. Returns Hz or None."""
    t = text.strip().lower().replace(" ", "")
    if "," in t and "." in t:                               # the one that comes first separates the thousands
        t = t.replace(min(",.", key=t.index), "")
    t = t.replace(",", ".")
    factor = 1e6
    for unit, f in (("ghz", 1e9), ("mhz", 1e6), ("khz", 1e3), ("hz", 1.0)):
        if t.endswith(unit):
            t, factor = t.removesuffix(unit), f
            break
    try:
        value = float(t)
    except ValueError:
        return None
    if factor == 1e6 and value < 10:                        # "2.437" means GHz
        factor = 1e9
    return value * factor
