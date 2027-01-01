"""Spectrum and waterfall with band plan, marker, zoom and flags."""
import math
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import bands, look
from .i18n import tr
from .look import AMBER, BLACK, FAINT, SOFT, TEXT, num, trim

ROWS, COLS = 360, 2048
LEFT = 46                                # width of the left axis
SPEEDS = {"fast": 0.03, "normal": 0.09, "slow": 0.35}          # seconds per row
SMOOTH = {"off": 1.0, "normal": 0.3, "strong": 0.06}


def noise_peak(looks):
    """How far pure noise rises above its average in the strongest of `looks` looks (dB)."""
    return 10 * math.log10(math.log(looks) + 0.577) if looks > 1 else 0.0


def fit_columns(x, count=COLS):
    """Brings a spectrum to the width of the waterfall without losing narrow peaks."""
    n = len(x)
    if n > count:
        return np.maximum.reduceat(x, (np.arange(count) * n / count).astype(int))
    return np.interp((np.arange(count) + 0.5) * n / count - 0.5, np.arange(n), x)


class PlainAxis(pg.AxisItem):
    """Axis with numbers only, without ticks."""

    def generateDrawSpecs(self, p):
        specs = super().generateDrawSpecs(p)
        return specs and (specs[0], [], specs[2])


class FreqAxis(PlainAxis):
    def tickStrings(self, values, scale, spacing):
        digits = max(0, -math.floor(math.log10(spacing) + 1e-9))
        return [num(v, digits) for v in values]


class LevelAxis(PlainAxis):
    def tickStrings(self, values, scale, spacing):
        return [num(v) for v in values]


class TimeAxis(PlainAxis):
    """Shows how long ago a row of the waterfall was."""

    row_time = 0.1

    def tickValues(self, low, high, size):
        span = (high - low) * self.row_time
        step = next((s for s in (1, 2, 5, 10, 20, 30, 60, 120, 300, 600) if span / s < max(2, size / 45)), 1200)
        return [(step, [ROWS - k * step / self.row_time for k in range(1, int(span / step) + 1)])]

    def tickStrings(self, values, scale, spacing):
        ages = [round((ROWS - v) * self.row_time) for v in values]
        return [f"{a} s" if a < 60 else f"{trim(a / 60)} min" for a in ages]


class Pan(pg.ViewBox):
    """The wheel zooms, dragging pans. SpectrumView does the work."""

    def __init__(self, owner):
        super().__init__(enableMenu=False)
        self.owner = owner

    def wheelEvent(self, ev, axis=None):
        ev.accept()
        x = self.mapSceneToView(ev.scenePos()).x() * 1e6
        self.owner.wheel(x, ev.delta(), ev.modifiers())

    def mouseDragEvent(self, ev, axis=None):
        ev.accept()
        if ev.button() == Qt.MouseButton.LeftButton:
            a, b = self.mapSceneToView(ev.lastScenePos()).x(), self.mapSceneToView(ev.scenePos()).x()
            self.owner.drag((a - b) * 1e6)

    def mouseClickEvent(self, ev):
        ev.accept()
        x = self.mapSceneToView(ev.scenePos()).x() * 1e6
        if ev.button() == Qt.MouseButton.RightButton:
            self.owner.context.emit(ev.screenPos().toPoint(), x)
        elif ev.double():
            self.owner.full_range()
        else:
            self.owner.clicked.emit(x)


class BandStrip(QtWidgets.QWidget):
    """Who lives where: band plan above the spectrum, and below it the bookmarked frequencies."""

    band = QtCore.Signal(float, float)
    flag = QtCore.Signal(object)

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.flags = []                                     # (Hz, name, value)
        self.spots = []
        self.setFixedHeight(40)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _x(self, hz):
        lo, hi = self.owner.lo, self.owner.hi
        a, b = self.owner.edges()
        return a + (hz - lo) / (hi - lo) * (b - a)

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        font = QtGui.QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        left, right = self.owner.edges()
        p.setClipRect(QtCore.QRectF(left, 0, right - left, self.height()))
        self.areas = []
        tune = self.owner.tune
        for low, high, short, long, group in bands.here.plan:
            a, b = max(left, self._x(low * 1e6)), min(right, self._x(high * 1e6))
            if b - a < 2:
                continue
            rect = QtCore.QRectF(a + 1, 0, b - a - 2, 20)
            self.areas.append((rect, low * 1e6, high * 1e6, tr(long)))
            here = low * 1e6 <= tune < high * 1e6
            color = QtGui.QColor(bands.TINT[group])
            color.setAlphaF(1.0 if here else 0.55)
            p.fillRect(QtCore.QRectF(rect.left(), 19, rect.width(), 2), color)
            short = tr(short)
            text = p.fontMetrics().elidedText(short, Qt.TextElideMode.ElideRight, int(rect.width() - 6))
            if len(text) > 2 or text == short:
                p.setPen(QtGui.QColor(TEXT if here else SOFT))
                p.drawText(rect.adjusted(0, 0, 0, -2), Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(FAINT))
        for hz in self.spots:
            p.drawEllipse(QtCore.QPointF(self._x(hz), 35), 2, 2)
        self.flag_areas, last = [], -1e9
        for hz, name, value in sorted(self.flags, key=lambda f: f[0]):
            x = self._x(hz)
            if not left <= x <= right:
                continue
            p.setBrush(QtGui.QColor(AMBER))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x - 4, 31), QtCore.QPointF(x + 4, 31), QtCore.QPointF(x, 38)]))
            text = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 130)
            w = p.fontMetrics().horizontalAdvance(text)
            if x - 6 > last:                                # labels must not overlap
                p.setPen(QtGui.QColor(AMBER))
                p.drawText(QtCore.QPointF(x + 8, 37), text)
                last = x + 10 + w
            self.flag_areas.append((QtCore.QRectF(x - 6, 23, 14 + w, 17), value))

    def _hit(self, pos):
        for rect, value in getattr(self, "flag_areas", []):
            if rect.contains(pos):
                return "flag", value
        for area in getattr(self, "areas", []):
            if area[0].contains(pos):
                return "band", area
        return None, None

    def mouseMoveEvent(self, ev):
        kind, what = self._hit(ev.position())
        self.setToolTip(tr("{band}, {low} to {high} MHz\nA click shows only this band.", band=what[3],
                           low=num(what[1] / 1e6), high=trim(what[2] / 1e6)) if kind == "band" else "")

    def mousePressEvent(self, ev):
        kind, what = self._hit(ev.position())
        if kind == "flag":
            self.flag.emit(what)
        elif kind == "band":
            self.band.emit(what[1], what[2])


class SpectrumView(QtWidgets.QWidget):
    clicked = QtCore.Signal(float)                          # Hz
    context = QtCore.Signal(object, float)                  # pixel, Hz
    settled = QtCore.Signal(float, float)                   # visible range after zooming or panning
    channel_moved = QtCore.Signal(float, float)             # new frequency, new width
    stepped = QtCore.Signal(int)                            # Ctrl + wheel

    def __init__(self):
        super().__init__()
        self.lo, self.hi, self.tune = 2_397e6, 2_477e6, 2_437e6
        self.data = None                                    # (from, to) of the measurement shown
        self.limits, self.max_width = (1e9, 4e9), 1e12
        self.keep = False                                   # keep the visible range the next time the receiver retunes
        self.frozen = False
        self.show_hold = False
        self.known = ()                                     # frequencies of the artificial transmitters in practice mode
        self.speed, self.smooth, self.boost = "normal", "normal", 0
        self.rows = np.zeros((ROWS, COLS), np.float32)
        self.average = self.hold = self.recent = self.busy = None
        self.hold_looks = 0
        self.pending, self.pending_time, self.pending_looks = None, 0.0, 0
        self.sweep, self.sweep_start = None, 0.0
        self.top, self.bright = 30.0, 30.0
        self.side = 0
        self.setMinimumSize(420, 260)
        pg.setConfigOptions(background=BLACK, foreground=FAINT, imageAxisOrder="row-major")

        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.strip = BandStrip(self)
        box.addWidget(self.strip)
        split = QtWidgets.QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False, handleWidth=1)
        box.addWidget(split, 1)
        self.time_axis = TimeAxis("left")
        self.plot = pg.PlotWidget(viewBox=Pan(self), axisItems={"bottom": FreqAxis("bottom"), "left": LevelAxis("left")})
        self.fall = pg.PlotWidget(viewBox=Pan(self), axisItems={"bottom": FreqAxis("bottom"), "left": self.time_axis})
        split.addWidget(self.plot)
        split.addWidget(self.fall)
        split.setSizes([230, 330])
        self.split = split
        small = QtGui.QFont(self.font())
        small.setPixelSize(12)
        for w in (self.plot, self.fall):
            w.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            item = w.getPlotItem()
            item.hideButtons()
            item.setMenuEnabled(False)
            item.layout.setContentsMargins(0, 4, 12, 0)
            for name in ("left", "bottom"):
                axis = item.getAxis(name)
                axis.setStyle(tickFont=small, tickLength=0, maxTickLevel=1)
                axis.setPen(pg.mkPen(None))
                axis.setTextPen(FAINT)
                axis.enableAutoSIPrefix(False)
            item.getAxis("left").setWidth(LEFT)
            w.setMinimumHeight(90)
        self.plot.getPlotItem().hideAxis("bottom")
        self.vb, self.fall_vb = self.plot.getPlotItem().vb, self.fall.getPlotItem().vb
        for vb in (self.vb, self.fall_vb):
            vb.setDefaultPadding(0)
            vb.disableAutoRange()
        self.fall_vb.setYRange(0, ROWS, padding=0)
        self.grid = [pg.InfiniteLine(y, 0, pen=pg.mkPen("#1a1a1a")) for y in range(0, 130, 10)]
        self.hold_curve = pg.PlotCurveItem(pen=pg.mkPen("#6a6a6a"))
        self.curve = pg.PlotCurveItem(pen=pg.mkPen(AMBER), fillLevel=-20, brush=(255, 176, 0, 36))
        self.image = pg.ImageItem()
        self.region = pg.LinearRegionItem(brush=(255, 255, 255, 26), hoverBrush=(255, 255, 255, 44),
                                          pen=pg.mkPen("#d0d0d0"), hoverPen=pg.mkPen(AMBER, width=2))
        self.region.setZValue(5)
        self.needle = pg.InfiniteLine(0, 90, pen=pg.mkPen("#d0d0d0", style=Qt.PenStyle.DotLine))
        self.mark = pg.LinearRegionItem(brush=(255, 255, 255, 0), pen=pg.mkPen((255, 255, 255, 90)), movable=False)
        self.cross = [pg.InfiniteLine(0, 90, pen=pg.mkPen((255, 255, 255, 70))) for _ in range(2)]
        for x in (*self.grid, self.hold_curve, self.curve, self.region, self.needle, self.cross[0]):
            self.plot.addItem(x, ignoreBounds=True)
        for x in (self.image, self.mark, self.cross[1]):
            self.fall.addItem(x, ignoreBounds=True)
        self.needle.hide()
        self.palette_name = "Ember"
        self.set_palette("Ember")
        self.readout = QtWidgets.QLabel(self)
        self.readout.setStyleSheet("background: rgba(0,0,0,215); border: 1px solid #333; border-radius: 7px; padding: 5px 8px;"
                                   "font-size: 13px;")
        self.readout.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.readout.hide()
        self._hide_cross()
        for w in (self.plot, self.fall):
            w.scene().sigMouseMoved.connect(lambda pos, w=w: self._hover(w, pos))
            w.installEventFilter(self)
        self.region.sigRegionChanged.connect(self._region_changing)
        self.region.sigRegionChangeFinished.connect(self._region_changed)
        self.placing = False
        self.settle = QtCore.QTimer(self, interval=220, singleShot=True,
                                    timeout=lambda: self.settled.emit(self.lo, self.hi))
        self.set_range(self.lo, self.hi)

    # ---- Range -----------------------------------------------------------------------------
    def edges(self):
        """Left and right edge of the plot area in pixels."""
        r = self.vb.sceneBoundingRect()
        return (r.left(), r.right()) if r.width() > 10 else (LEFT, max(LEFT + 10, self.width() - 12))

    def set_range(self, lo, hi):
        self.lo, self.hi = lo, hi
        for vb in (self.vb, self.fall_vb):
            vb.setXRange(lo / 1e6, hi / 1e6, padding=0)
        self.strip.update()
        self._draw()

    def _clamped(self, lo, hi):
        a, b = self.limits
        width = min(hi - lo, b - a)
        lo = min(max(lo, a), b - width)
        return lo, lo + width

    def wheel(self, x, delta, modifiers):
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            return self.stepped.emit(1 if delta > 0 else -1)
        self.zoom(0.85 ** (delta / 120), x)

    def zoom(self, factor, x=None):
        if not self.data:
            return
        x = (self.lo + self.hi) / 2 if x is None else x
        width = self.hi - self.lo
        small = (self.data[1] - self.data[0]) / 200
        new = min(max(width * factor, min(small, width)), self.max_width)
        share = (x - self.lo) / width
        self.set_range(*self._clamped(x - share * new, x - share * new + new))
        self.settle.start()

    def drag(self, shift):
        self.set_range(*self._clamped(self.lo + shift, self.hi + shift))
        self.settle.start()

    def full_range(self):
        if self.data:
            self.set_range(*self.data)
            self.settle.start()

    def zoomed(self):
        return bool(self.data) and (self.hi - self.lo) < 0.98 * (self.data[1] - self.data[0])

    # ---- Data ------------------------------------------------------------------------------
    def clear(self):
        self.data = self.average = self.hold = self.recent = self.busy = self.sweep = self.pending = None
        self.rows[:] = 0
        self.image.clear()
        self.curve.setData([], [])
        self.hold_curve.setData([], [])
        self.strip.spots = []

    def reset_hold(self):
        self.hold, self.hold_looks = None, 0

    def add(self, frame):
        if self.frozen:
            return
        lo, hi = frame.center - frame.width / 2, frame.center + frame.width / 2
        if not self.data or max(abs(lo - self.data[0]), abs(hi - self.data[1])) > 1 or \
                self.average is not None and len(self.average) != len(frame.mean):
            self._new_axis(lo, hi)
        # follow more slowly when pictures arrive quickly, so that smoothing always feels the same
        k = SMOOTH[self.smooth] if frame.hold is None else 1.0
        self.average = frame.mean if self.average is None else self.average + k * (frame.mean - self.average)
        lift = noise_peak(frame.looks)
        if frame.hold is not None:                          # the panorama brings its own peaks and occupancy
            seen = frame.hold > 0                           # the first sweep fills the picture bit by bit
            self.hold = np.where(seen, frame.hold - float(np.percentile(frame.hold[seen], 20)) if seen.any() else 0, 0)
            self.recent, self.busy = np.where(seen, self.hold, np.nan), frame.busy
        else:
            self.hold_looks += max(1, frame.looks)
            now = frame.peak - lift
            self.hold = now if self.hold is None else np.maximum(self.hold, now)
            self.recent = now if self.recent is None else np.maximum(self.recent - 6 * frame.seconds, now)
        self._scale(frame)
        self._draw()
        self._waterfall(frame, lift)

    def _draw(self):
        """Draws the visible part of the curves, condensed to peak and valley per pixel."""
        for curve, y in ((self.curve, self.average),
                         (self.hold_curve, self.hold if self.show_hold or self.busy is not None else None)):
            if y is None:
                curve.setData([], [])
                continue
            n, (lo, hi) = len(y), self.data
            a = max(0, int((self.lo - lo) / (hi - lo) * n) - 1)
            b = min(n, int((self.hi - lo) / (hi - lo) * n) + 2)
            x, y = (lo + (np.arange(a, b) + 0.5) / n * (hi - lo)) / 1e6, y[a:b]
            k = len(y) // max(300, int(self.vb.width()))
            if k > 2:
                blocks = y[:len(y) // k * k].reshape(-1, k)
                x = np.repeat(x[k // 2::k][:len(blocks)], 2)
                y = np.stack([blocks.max(1), blocks.min(1)], 1).ravel()
            curve.setData(x, y)

    def _new_axis(self, lo, hi):
        old, self.data = self.data, (lo, hi)
        if old:                                             # take the history along as far as it overlaps
            at = (lo + (np.arange(COLS) + 0.5) / COLS * (hi - lo) - old[0]) / (old[1] - old[0]) * COLS
            ok = (at >= 0) & (at < COLS)
            rows = np.zeros_like(self.rows)
            rows[:, ok] = self.rows[:, at[ok].astype(int)]
            self.rows = rows
        self._paint()
        self.image.setRect(QtCore.QRectF(lo / 1e6, 0, (hi - lo) / 1e6, ROWS))
        if not self.keep or not old:
            self.set_range(lo, hi)
        self.keep = False
        self.average = self.recent = self.pending = self.sweep = self.busy = None
        self.reset_hold()
        self.hold_curve.setData([], [])

    def _scale(self, frame):
        # the center and the edges are restless: no peak there should set the scale
        line = self.hold if self.show_hold or frame.hold is not None else self.average
        want = min(90.0, max(28.0, float(np.max(line)) + 6))
        if want > self.top or want < self.top - 12:
            self.top += (0.5 if want > self.top else 0.06) * (want - self.top)
            self.vb.setYRange(-4, self.top, padding=0)
        elif self.vb.viewRange()[1][0] != -4:
            self.vb.setYRange(-4, self.top, padding=0)

    def _waterfall(self, frame, lift):
        rows = 110 if frame.hold is not None else ROWS
        if self.fall_vb.viewRange()[1][0] != ROWS - rows:
            self.fall_vb.setYRange(ROWS - rows, ROWS, padding=0)
        if frame.hold is not None:
            if self.sweep != frame.sweeps:                  # one sweep is one row
                now = time.monotonic()
                if self.sweep is not None:
                    self.time_axis.row_time += 0.3 * (now - self.sweep_start - self.time_axis.row_time)
                else:
                    self.time_axis.row_time = 1.0
                self.sweep, self.sweep_start = frame.sweeps, now
                self.rows[:-1] = self.rows[1:]
            self.rows[-1] = fit_columns(frame.peak - lift)
        else:
            x = fit_columns(frame.peak)
            self.pending = x if self.pending is None else np.maximum(self.pending, x)
            self.pending_time += frame.seconds
            self.pending_looks += frame.looks
            if self.pending_time < SPEEDS[self.speed]:
                return
            self.rows[:-1] = self.rows[1:]
            self.rows[-1] = self.pending - noise_peak(self.pending_looks)
            row_time = self.time_axis.row_time
            self.time_axis.row_time += (0.05 if 0.5 < self.pending_time / row_time < 2 else 1) * (
                self.pending_time - row_time)
            self.pending, self.pending_time, self.pending_looks = None, 0.0, 0
        recent = self.rows[-40:, ::4]
        self.bright += 0.05 * (min(48.0, max(20.0, float(np.percentile(recent, 99.7)))) - self.bright)
        self._paint()
        self.time_axis.picture = None
        self.time_axis.update()

    def _paint(self):
        low = 3.0 - self.boost
        self.image.setImage(self.rows, autoLevels=False, levels=(low, max(low + 8, self.bright - self.boost)))

    # ---- Appearance ------------------------------------------------------------------------
    def set_palette(self, name):
        self.palette_name = name
        self.image.setLookupTable(look.lut(name))

    def set_hold(self, on):
        self.show_hold = on
        self.reset_hold()
        self._draw()

    def set_flags(self, flags, spots=()):
        self.strip.flags, self.strip.spots = list(flags), list(spots)
        self.strip.update()

    # ---- Marker ----------------------------------------------------------------------------
    def place(self, tune, width, side=0, area=True):
        """side: 0 symmetric, 1 only above (USB), -1 only below (LSB). area: show the width or just a line."""
        self.tune, self.side = tune, side
        lo, hi = {0: (-0.5, 0.5), 1: (0, 1), -1: (-1, 0)}[side]
        self.placing = True
        self.region.setRegion(((tune + lo * width) / 1e6, (tune + hi * width) / 1e6))
        self.mark.setRegion(((tune + lo * width) / 1e6, (tune + hi * width) / 1e6))
        self.placing = False
        self.needle.setValue(tune / 1e6)
        self.region.setVisible(area)
        self.mark.setVisible(area)
        self.needle.setVisible(not area)
        self.before = self.region.getRegion()
        self.strip.update()

    def _region_changing(self):
        if not self.placing:
            self.mark.setRegion(self.region.getRegion())

    def _region_changed(self):
        if self.placing:
            return
        (a0, b0), (a, b) = self.before, self.region.getRegion()
        if abs((b - a) - (b0 - a0)) < 1e-9:                 # moved as a whole
            self.channel_moved.emit(self.tune + (a - a0) * 1e6, (b - a) * 1e6)
        elif self.side:
            self.channel_moved.emit(self.tune, (b - a) * 1e6)
        else:
            edge = a if abs(a - a0) > abs(b - b0) else b
            self.channel_moved.emit(self.tune, 2e6 * abs(edge - self.tune / 1e6))

    # ---- Pointer ---------------------------------------------------------------------------
    def _hide_cross(self):
        self.readout.hide()
        for c in self.cross:
            c.hide()

    def eventFilter(self, _, ev):
        if ev.type() == QtCore.QEvent.Type.Leave:
            self._hide_cross()
        elif ev.type() == QtCore.QEvent.Type.Resize:
            QtCore.QTimer.singleShot(0, self.strip.update)
        return False

    def _hover(self, w, pos):
        vb = w.getPlotItem().vb
        if not self.data or not vb.sceneBoundingRect().contains(pos):
            return self._hide_cross()
        x = vb.mapSceneToView(pos).x()
        text = f"<b>{num(x, 3)} MHz</b>"
        i = int((x * 1e6 - self.data[0]) / (self.data[1] - self.data[0]) * len(self.average)) if self.average is not None else -1
        if self.average is not None and 0 <= i < len(self.average):
            line = self.hold if self.show_hold or self.busy is not None else self.average
            text += f" &nbsp; {num(max(0, line[i]))} dB"
        self.readout.setText(f"{text}<br><span style='color:{SOFT}'>{bands.describe(x * 1e6)}</span>")
        self.readout.adjustSize()
        for c in self.cross:
            c.setValue(x)
            c.show()
        at = w.mapTo(self, w.mapFromScene(pos))
        left = at.x() + 16 if at.x() + 20 + self.readout.width() < self.width() else at.x() - 14 - self.readout.width()
        self.readout.move(left, max(44, min(self.height() - 60, at.y() - 54)))
        self.readout.show()
        self.readout.raise_()

    # ---- Evaluation ------------------------------------------------------------------------
    def signals(self):
        """Signals in the picture shown, sorted by frequency."""
        if self.recent is None:
            return []
        lo, hi = self.data
        x = lo + (np.arange(len(self.recent)) + 0.5) / len(self.recent) * (hi - lo)
        return sorted(bands.find_signals(x, self.recent, self.busy, self.known), key=lambda s: s.low)

    def table(self):
        """Frequency, average and peak for saving."""
        lo, hi = self.data
        x = lo + (np.arange(len(self.average)) + 0.5) / len(self.average) * (hi - lo)
        return x, self.average, self.hold
