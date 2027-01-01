"""Makes the pictures in docs/ from practice mode: python tools/pictures.py [panorama spectrum listen pulses discover demo social]

Everything they show is artificial. The animation needs ffmpeg.
"""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
NAMES = ["panorama", "spectrum", "listen", "pulses", "discover", "demo", "social"]
SIZE = 1200, 740
wanted = sys.argv[1:] or NAMES
if len(wanted) > 1:                                         # one process each, because every picture takes up to a minute
    jobs = [subprocess.Popen([sys.executable, __file__, name]) for name in wanted]
    sys.exit(any([job.wait() for job in jobs]))
name = wanted[0]
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = "1" if name in ("demo", "social") else "2"
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PySide6 import QtCore, QtGui, QtSvg  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402

from esp_funk import app as esp_app  # noqa: E402
from esp_funk import bands, i18n, look, scene  # noqa: E402
from esp_funk import window as ui  # noqa: E402
from esp_funk.dsp import look_spectra  # noqa: E402
from esp_funk.widgets import RowButton, SignalList  # noqa: E402

QtCore.QStandardPaths.setTestModeEnabled(True)
app = esp_app.create([])
folder = Path(tempfile.mkdtemp())


def run(seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.004)


def window():
    i18n.use("en"), bands.use("eu")
    ui.list_ports = list
    w = ui.Window(folder / "recordings", folder / "settings.json")
    w.volume.setValue(0)
    w.resize(*SIZE)
    w.show()
    w.connect_demo()
    run(10, lambda: w.ready)
    w.spectrum.speed = "fast"
    return w


def station(kind):
    return next(s for s in scene.stations() if s[1] == kind)


def screenshot():
    w = window()
    if name != "panorama":                                  # it fills the list of signals
        run(7)
    if name == "spectrum":
        w.show_view("wide", tune=2_437e6)
    elif name == "listen":
        w.open_station(station("NFM"))
        w.drawer.open("discover")
    elif name == "pulses":
        w.open_station(station("BURST"))
    elif name == "discover":
        w.drawer.open("discover")
    run(34)
    w.toast.hide()
    run(0.1)
    w.grab().save(str(DOCS / "screenshots" / f"{name}.png"))


# ---- Animation -----------------------------------------------------------------------------
def demo(rate=8):
    """A short tour: find a cordless phone, look at it, measure it, then listen to a melody."""
    w = window()
    w.spectrum.smooth = "strong"                            # less flicker, so a smaller file
    frames, pointer = [], [SIZE[0] * 0.62, SIZE[1] * 0.72]
    start, clicked = None, -9.0

    def picture():
        image = w.grab().toImage()
        p = QtGui.QPainter(image)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        x, y = pointer
        age = time.monotonic() - clicked
        if age < 0.5:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(255, 176, 0, int(150 * (1 - age / 0.5))))
            p.drawEllipse(QPointF(x, y), 8 + 34 * age, 8 + 34 * age)
        arrow = [(0, 0), (0, 17), (4, 13.4), (6.8, 19.6), (9.6, 18.4), (6.8, 12.4), (12.2, 12)]
        p.setPen(QtGui.QPen(QtGui.QColor("black"), 1.2))
        p.setBrush(QtGui.QColor("white"))
        p.drawPolygon(QtGui.QPolygonF([QPointF(x + a, y + b) for a, b in arrow]))
        p.end()
        frames.append(image.convertToFormat(QtGui.QImage.Format.Format_RGB888))   # ffmpeg starts over if the format changes

    def film(seconds):
        nonlocal start
        start = start or time.monotonic()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if time.monotonic() - start >= len(frames) / rate:
                picture()
            app.processEvents()
            time.sleep(0.002)

    def click(widget, action=None, seconds=0.7, place=None):
        """Moves the pointer to the widget and presses it."""
        nonlocal clicked
        goal = widget.mapTo(w, place or widget.rect().center())
        x0, y0 = pointer
        begin = time.monotonic()
        while (t := (time.monotonic() - begin) / seconds) < 1:
            s = t * t * (3 - 2 * t)
            pointer[:] = x0 + (goal.x() - x0) * s, y0 + (goal.y() - y0) * s
            film(0.5 / rate)
        pointer[:] = goal.x(), goal.y()
        film(0.15)
        clicked = time.monotonic()
        (action or widget.click)()
        film(0.3)

    run(7, lambda: len(w.found) > 8)
    w.toast.hide()
    film(2.2)
    found = w.findChild(SignalList)
    phone = next(found.item(i) for i in range(found.count()) if "DECT" in found.item(i).data(Qt.ItemDataRole.AccessibleTextRole))
    signal = phone.data(Qt.ItemDataRole.UserRole)["value"]
    click(found.viewport(), lambda: w.open_signal(signal), 1.0, found.visualItemRect(phone).center() - QPoint(70, 0))
    w.toast.hide()
    film(3.2)
    click(w.tabs["pulse"])
    film(6.5)
    w.drawer.open("discover")
    film(0.8)
    click(next(b for b in w.findChildren(RowButton) if b.accessibleName().startswith(scene.STATIONS[0][2])))
    w.toast.hide()
    film(3.5)
    click(w.rec_audio)
    film(2.8)
    click(w.rec_audio)
    film(1.5)
    sizes = {(x.width(), x.height()) for x in frames}
    assert len(sizes) == 1, sizes
    w.close()
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda x: x[1].save(str(folder / f"{x[0]:04}.png"), "PNG", 90), enumerate(frames)))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(rate), "-i", str(folder / "%04d.png"),
                    "-filter_complex", "split[a][b];[a]palettegen=max_colors=80:stats_mode=diff[p];[b][p]paletteuse=dither=none",
                    "-loop", "0", str(DOCS / "demo.gif")], check=True)


# ---- Preview for links ---------------------------------------------------------------------
def social():
    """The picture that other sites show next to a link: 1280 x 640."""
    bands.use("eu")
    world = scene.Scene(world=True)
    world.stations = [station("BURST")]                     # without the stations that only exist in practice mode
    wide, tall, line = 1280, 640, 426                       # the spectrum stands on this line, the waterfall hangs below
    parts = [(1850, 1897), (2125, 2175), (2396, 2486), (2634, 2668)]
    labels = [(1860, "Cell tower"), (1890.4, "Cordless phone"), (2135, "Cell tower"), (2160, "Cell tower"),
              (2402, "Bluetooth"), (2412, "Wi-Fi"), (2426, "Bluetooth"), (2437, "Wi-Fi"), (2462, "Wi-Fi"),
              (2480, "Bluetooth"), (2650, "Cell tower")]
    rows, looks, gap = 74, 6, 6
    density = (wide - gap * (len(parts) - 1)) / sum(b - a for a, b in parts)
    spectra, left = [], 0.0
    for low, high in parts:
        center, rate, n = (low + high) / 2 * 1e6, 160e6 if high - low > 75 else 80e6, 1024
        starts = (np.arange(rows)[:, None] * 0.083 + np.arange(looks) * 0.0061).ravel()
        z = world.looks(center, rate, starts, n)
        db = look_spectra(z).reshape(rows, looks, n)
        level = 10 * np.log10((10 ** (db / 10)).mean(1))
        hz = center + (np.arange(n) - n / 2) * rate / n
        width = (high - low) * density
        x = np.arange(round(left), min(round(left + width), wide))
        grid = (low + (x - left) / density) * 1e6
        spectra.append((x, grid, np.stack([np.interp(grid, hz, r) for r in level])))
        left += width + gap
    floor = np.median(spectra[0][2])
    image = QtGui.QImage(wide, tall, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor("black"))
    p = QtGui.QPainter(image)
    p.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    colors = look.lut("Ember")
    tops = []
    for x, grid, level in spectra:
        fall = np.clip((level - floor - 3) / 34, 0, 1)
        rgb = np.ascontiguousarray(colors[(fall * 255).astype(int)])
        texture = QtGui.QImage(rgb.data, rgb.shape[1], rows, rgb.shape[1] * 3, QtGui.QImage.Format.Format_RGB888)
        p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawImage(QRectF(x[0], line + 3, len(x), tall - line - 3), texture)
        peak = np.convolve(np.pad(np.percentile(level, 93, axis=0), 2, "edge"), np.ones(5) / 5, "valid") - floor - 2
        curve = QtGui.QPolygonF([QPointF(a, line - max(0.0, b) * 3.0) for a, b in zip(x, peak)])
        for mhz, words in labels:
            if grid[0] < mhz * 1e6 < grid[-1]:
                near = np.abs(grid - mhz * 1e6) < 1e6
                tops.append((x[np.argmin(np.abs(grid - mhz * 1e6))], line - peak[near].max() * 3.0 - 13, words))
        area = QtGui.QPolygonF([QPointF(x[0], line), *curve, QPointF(x[-1], line)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(255, 176, 0, 46))
        p.drawPolygon(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for thick, alpha in ((9, 26), (5, 50), (2, 255)):
            p.setPen(QtGui.QPen(QtGui.QColor(255, 176, 0, alpha), thick))
            p.drawPolyline(curve)
    fade = QtGui.QLinearGradient(0, line, 0, tall)
    fade.setColorAt(0, QtGui.QColor(0, 0, 0, 0))
    fade.setColorAt(0.45, QtGui.QColor(0, 0, 0, 40))
    fade.setColorAt(1, QtGui.QColor(0, 0, 0, 255))
    p.fillRect(0, line, wide, tall - line, fade)

    def text(x, y, words, size, color="#ffffff", weight=QtGui.QFont.Weight.Normal):
        font = QtGui.QFont("Noto Sans")
        font.setPixelSize(size)
        font.setWeight(weight)
        p.setFont(font)
        p.setPen(QtGui.QColor(color))
        p.drawText(QPointF(x, y), words)
        return QtGui.QFontMetricsF(font).horizontalAdvance(words)

    for x, y, words in tops:
        width = text(-500, 0, words, 18)                    # outside of the picture, only to measure it
        text(max(12, x - width / 2), y, words, 18, "#d8d8d8")
    QtSvg.QSvgRenderer(str(ROOT / "esp_funk" / "icon.svg")).render(p, QRectF(64, 42, 92, 92))
    text(180, 114, "ESP-Funk", 78, weight=QtGui.QFont.Weight.Medium)
    text(64, 190, "See, hear and record the radio signals around you", 38)
    text(64, 236, "Turns a $3 ESP32 into a spectrum analyzer  ·  Windows, macOS, Linux  ·  open source", 24, "#a8a8a8")
    p.end()
    image.save(str(DOCS / "social-preview.png"))


{"demo": demo, "social": social}.get(name, screenshot)()
