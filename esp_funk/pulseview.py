"""The view "Pulses": rhythm, length and shape of short transmissions, plus the identities they carry."""
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtGui, QtWidgets
from PySide6.QtCore import Qt

from .i18n import tr
from .look import AMBER, FAINT, num
from .packets import reader
from .pulse import FRAME_BINS, explain, is_dect
from .spectrum import LEFT, FreqAxis, LevelAxis
from .widgets import label, line, row


def _top(peak):
    """Upper end of the level axis: room above the peak, but never a multiple of ten right at the edge."""
    return max(20, 10 * np.ceil((peak + 1) / 10)) + 4


class Stat(QtWidgets.QWidget):
    def __init__(self, caption, tip=""):
        super().__init__()
        self.setToolTip(tip)
        self.value = label("–")
        self.value.setStyleSheet("font-size: 27px; font-weight: 300;")
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(label(caption, "caption"))
        box.addWidget(self.value)


class PulseView(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.period = Stat(tr("Period"), tr("Time from one pulse to the next"))
        self.rate = Stat(tr("Pulses per second"))
        self.length = Stat(tr("Pulse length"))
        self.proof = Stat(tr("Cross-check"), tr(
            "The period tells when a pulse has to come.\nThis is how often the board looked at exactly that moment, and how "
            "often the pulse was there."))
        self.words = label("", "soft", wrap=True)
        self.words.setMinimumHeight(40)
        self.words.setAlignment(Qt.AlignmentFlag.AlignTop)
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(8)
        left.addLayout(row(self.period, self.rate, self.length, self.proof, None, spacing=24, margins=(LEFT, 8, 0, 0)))
        left.addLayout(row(LEFT, self.words, spacing=0))
        self.one, self.one_curve = self._plot(tr("Last pulse"), tr("Microseconds"), left, 1)
        self.frame, self.frame_curve = self._plot(tr("One period, put together from many looks"), tr("Milliseconds"), left, 1)
        self.one_mark = pg.LinearRegionItem(movable=False, brush=(255, 255, 255, 22), pen=pg.mkPen((255, 255, 255, 110)))
        self.one.addItem(self.one_mark, ignoreBounds=True)
        self.slots = []

        side = QtWidgets.QVBoxLayout()
        side.setContentsMargins(16, 8, 12, 8)
        side.addWidget(label(tr("Decoded"), "title"))
        self.none = label("", "soft", wrap=True)
        side.addWidget(self.none)
        self.names = QtWidgets.QVBoxLayout()
        self.names.setSpacing(12)
        side.addLayout(self.names)
        side.addStretch(1)
        self.heard = {}                                     # identity -> (title, details)
        panel = QtWidgets.QWidget()
        panel.setLayout(side)
        panel.setFixedWidth(250)
        scroll = QtWidgets.QScrollArea(widgetResizable=True)
        scroll.setWidget(panel)
        scroll.setFixedWidth(260)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box = QtWidgets.QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addLayout(left, 1)
        box.addWidget(line(True))
        box.addWidget(scroll)
        self.clear(None)

    def _plot(self, title, unit, box, stretch):
        head = row(LEFT, label(title), label(unit, "caption"), None, spacing=8)
        box.addLayout(head)
        w = pg.PlotWidget(axisItems={"bottom": FreqAxis("bottom"), "left": LevelAxis("left")})
        w.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        w.setMinimumHeight(90)
        item = w.getPlotItem()
        item.hideButtons()
        item.setMenuEnabled(False)
        item.setMouseEnabled(x=False, y=False)
        item.layout.setContentsMargins(0, 2, 12, 0)
        small = QtGui.QFont(self.font())
        small.setPixelSize(12)
        for name in ("left", "bottom"):
            axis = item.getAxis(name)
            axis.setStyle(tickFont=small, tickLength=0, maxTickLevel=1)
            axis.setPen(pg.mkPen(None))
            axis.setTextPen(FAINT)
            axis.enableAutoSIPrefix(False)
        item.getAxis("left").setWidth(LEFT)
        for y in range(0, 100, 10):
            w.addItem(pg.InfiniteLine(y, 0, pen=pg.mkPen("#1a1a1a")), ignoreBounds=True)
        curve = pg.PlotCurveItem(pen=pg.mkPen(AMBER), fillLevel=-20, brush=(255, 176, 0, 36), connect="finite")
        w.addItem(curve)
        box.addWidget(w, stretch)
        return w, curve

    def clear(self, tune):
        self.found = None                                   # period in ms
        for s in (self.period, self.rate, self.length, self.proof):
            s.value.setText("–")
        self.words.setText(tr("Looking for pulses on this frequency. After about ten pulses the period is known.")
                           if tune else "")
        for c in (self.one_curve, self.frame_curve):
            c.setData([], [])
        self.one_mark.hide()
        self._show_slots(None)
        self._show_names({})
        self.none.setText("" if not tune else tr(
            "Readable here: identities of DECT base stations and Bluetooth devices. As soon as a complete packet arrives, it "
            "shows up here.") if reader(tune) else tr(
            "There is nothing unencrypted to read on this frequency. Try a DECT channel or a Bluetooth advertising channel "
            "(2402, 2426, 2480 MHz)."))

    def show_result(self, r, tune, packets):
        self.found = known = r["period"]
        self.period.value.setText(f"{num(known, 4)} ms" if known else "–")
        self.rate.value.setText(num(1000 / known, 1) if known else "–")
        self.length.value.setText(f"{num(r['length'])} µs" if r["length"] else "–")
        self.proof.value.setText(tr("{came} of {expected}", came=r["came"], expected=r["expected"]) if r["expected"] else "–")
        self.words.setText(f"{explain(r, tune)} <span style='color:{FAINT}'>" + tr(
            "So far {pulses} pulses in {looks} looks.", pulses=r["pulses"], looks=r["looks"]) + "</span>")
        if r["shown"]:
            level, a, b = r["shown"]
            self.one_curve.setData(np.arange(len(level)), np.maximum(level, -10))
            self.one.setXRange(0, len(level), padding=0)
            self.one.setYRange(-6, _top(float(level.max())), padding=0)
            self.one_mark.setRegion((a, b))
            self.one_mark.show()
        frame, level = float(r["frame"]), r["level"]
        self.frame_curve.setData(np.arange(FRAME_BINS) * frame / FRAME_BINS, level)
        self.frame.setXRange(0, frame, padding=0)
        top = float(np.nanmax(level)) if np.isfinite(level).any() else 0
        self.frame.setYRange(-6, _top(top), padding=0)
        self._show_slots(r if is_dect(r, tune) else None)
        self._show_names(packets)

    def _show_slots(self, r):
        """The 24 time slots of a DECT frame, aligned with the pulse."""
        if r and not self.slots:
            for i in range(24):
                x = pg.InfiniteLine((r["lead"] + i * 10 / 24) % 10, pen=pg.mkPen((255, 255, 255, 40)))
                self.frame.addItem(x, ignoreBounds=True)
                self.slots.append(x)
        elif not r:
            for x in self.slots:
                self.frame.removeItem(x)
            self.slots = []

    def _show_names(self, packets):
        for key in [k for k in self.heard if k not in packets]:
            for w in self.heard.pop(key):
                self.names.removeWidget(w)
                w.deleteLater()
        self.none.setVisible(not packets)
        for key, (packet, count, seen) in packets.items():
            if key not in self.heard:
                pair = label("", wrap=True), label("", "caption", wrap=True)
                pair[0].setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                for w in pair:
                    self.names.addWidget(w)
                self.heard[key] = pair
            title, sub = self.heard[key]
            ago = round(time.monotonic() - seen)
            title.setText(packet.name or (f"{packet.detail}" if packet.detail else tr("Unnamed device")))
            facts = [packet.detail] if packet.detail and packet.name else []
            facts += [tr("Address {key}", key=packet.key)] if packet.kind == "Bluetooth" else []
            facts.append(tr("read {count} times", count=count) + (tr(", last {ago} s ago", ago=ago) if ago > 4 else ""))
            sub.setText("<br>".join(facts))
