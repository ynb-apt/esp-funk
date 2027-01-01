"""Main window: connects receiver, display and controls."""
import csv
import math
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtMultimedia, QtWidgets
from PySide6.QtCore import Qt

from . import bands, i18n, look, scene
from .controls import ControlStrip, FileBar, MorseLine, StartPage
from .device import IQ_RATES, list_ports
from .dsp import AGC, AUDIO_RATE, MODES
from .engine import VIEWS, DemoSource, Engine, EspSource, FileSource, Settings
from .i18n import N_, tr
from .look import AMBER, FAINT, GREEN, clock, icon, mhz, num
from .panels import PAGES, VIEW_NAMES, Drawer
from .pulseview import PulseView
from .recorder import Playback
from .spectrum import SMOOTH, SPEEDS, SpectrumView
from .store import Store, default_path
from .widgets import Dial, Elided, Meter, RecordButton, Toast, button, line, row

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
ICON = HERE / "icon.svg"
VIEW_TIPS = {"panorama": N_("Search everything and list what transmits (1)"),
             "wide": N_("A piece of the spectrum up close (2)"), "listen": N_("Listen to the chosen frequency (3)"),
             "pulse": N_("Measure rhythm and length of short transmissions (4)")}
FROZEN = getattr(sys, "frozen", False)               # running as a finished package instead of with Python
SELF = [sys.executable] if FROZEN else [sys.executable, "-m", "esp_funk"]
KEEP = ("view", "tune", "wide_rate", "gain", "mode", "bandwidth", "squelch", "gate", "agc", "blank", "denoise", "skip")


def start_command():
    """What a start menu entry has to run, or None where an installer takes care of it."""
    if sys.platform != "linux":
        return None
    if os.environ.get("APPIMAGE"):
        return [os.environ["APPIMAGE"]]
    script = ROOT / "start.sh"
    return None if FROZEN else [str(script)] if script.exists() else SELF


def load_settings(saved):
    """Takes over stored settings as far as they are valid."""
    s, good = Settings(), {}
    for key in KEEP:
        value, default = saved.get(key), getattr(Settings(), key)
        if isinstance(value, bool) or isinstance(default, bool):
            ok = isinstance(value, bool) and isinstance(default, bool)
        elif key == "gain":
            ok = isinstance(value, int)
        elif isinstance(default, (int, float)):
            ok = isinstance(value, (int, float)) and math.isfinite(value)
        else:
            ok = value in {"view": VIEWS, "mode": MODES, "agc": AGC}[key]
        if ok:
            good[key] = float(value) if isinstance(default, float) else value
    s = replace(s, **good)
    _, low, high = MODES[s.mode]
    return replace(s, bandwidth=min(max(s.bandwidth, low), high), squelch=min(max(s.squelch, 0.0), 40.0),
                   gate=min(max(s.gate, 0.0), 30.0), channel=bands.channel_width(s.tune))


def load_bookmarks(saved):
    out = []
    for m in saved:
        try:
            out.append({"hz": float(m["hz"]), "name": str(m["name"]), "view": m["view"] if m["view"] in VIEWS else "wide",
                        "mode": m["mode"] if m["mode"] in MODES else "AM", "bandwidth": float(m["bandwidth"])})
        except (KeyError, TypeError, ValueError):
            pass
    return out


class Window(QtWidgets.QMainWindow):
    reported = QtCore.Signal(object, str, object)
    outdated = QtCore.Signal()                              # language or band plan changed

    def __init__(self, folder=None, config=None):
        super().__init__()
        self.setWindowTitle("ESP-Funk")
        self.setWindowIcon(QtGui.QIcon(str(ICON)))
        where = QtCore.QStandardPaths.StandardLocation
        self.store = Store(config or default_path())
        music = QtCore.QStandardPaths.writableLocation(where.MusicLocation) or str(Path.home())
        self.folder = Path(folder or self.store.get("folder", str(Path(music) / "ESP-Funk")))
        apps = QtCore.QStandardPaths.writableLocation(where.ApplicationsLocation)
        self.menu_entry, self.start_command = Path(apps) / "esp-funk.desktop", start_command()
        self.settings = load_settings(self.store.get("settings", {}))
        self.bookmarks = load_bookmarks(self.store.get("bookmarks", []))
        self.audio_id = self.store.get("audio", "")
        self.engine = self.token = self.playback = self.flasher = None
        self.ready, self.since, self.serial = False, 0.0, None
        self.aside = None                                   # settings to return to after playing an I/Q recording
        self.error, self.offer_flash, self.flash_log = "", False, ""
        self.boards, self.known = [], set()
        self.widths = list(DemoSource.wide_rates)
        self.found, self.found_at, self.drawn_at = [], 0.0, 0.0
        self.recording = {}                                 # 'audio'/'iq' -> path
        self.sink = self.pipe = None
        self.muted = False
        self._build()
        self.reported.connect(self._on_report)
        self.media = QtMultimedia.QMediaDevices(self)
        self.media.audioOutputsChanged.connect(self._start_audio)
        self._start_audio()
        self.saver = QtCore.QTimer(self, interval=1000, singleShot=True, timeout=self.save)
        self.timer = QtCore.QTimer(self, interval=15, timeout=self._tick)
        self.timer.start()
        self.slow = QtCore.QTimer(self, interval=1500, timeout=self._poll)
        self.slow.start()
        shape = self.store.get("window", "")
        if not (shape and self.restoreGeometry(QtCore.QByteArray.fromBase64(shape.encode()))):
            self.resize(1280, 800)
        if self.start_command and self.menu_entry.exists():
            self.set_menu_entry(True)                       # in case the program has moved in the meantime
        self._show_state()
        self._poll()

    # ---- Construction ----------------------------------------------------------------------
    def _build(self):
        root = QtWidgets.QWidget()
        root.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCentralWidget(root)
        self.tabs, group = {}, QtWidgets.QButtonGroup(self)
        for name in VIEWS:
            b = button(tr(VIEW_NAMES[name]), "tab", tip=tr(VIEW_TIPS[name]), checkable=True)
            b.clicked.connect(lambda _=False, v=name: self.show_view(v))
            group.addButton(b)
            self.tabs[name] = b
        self.page_buttons = {}
        for name, page in PAGES.items():
            b = button(kind="flat", icon_name=name, tip=tr(page.title), checkable=True)
            b.setIcon(icon(name, on=AMBER))
            b.clicked.connect(lambda _=False, n=name: self._page_clicked(n))
            self.page_buttons[name] = b
        self.pill = button("", "chip")
        self.menu = QtWidgets.QMenu(self)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.pill.setMenu(self.menu)
        top = QtWidgets.QWidget()
        top.setLayout(row(*self.tabs.values(), None, *self.page_buttons.values(), 6, self.pill, spacing=4,
                          margins=(16, 0, 12, 0)))
        top.layout().setSpacing(6)
        for b in self.tabs.values():
            b.setMinimumWidth(b.sizeHint().width() + 20)

        self.dial = Dial()
        self.dial.changed.connect(self.tune)
        self.dial.rejected.connect(lambda text: self.toast.say(text))
        self.about = Elided("", "soft")
        self.star = button(kind="flat", icon_name="bookmarks", tip=tr("Bookmark (M)"), checkable=True)
        self.star.setIcon(icon("bookmarks", on=AMBER))
        self.star.clicked.connect(lambda: self.toggle_bookmark())
        self.meter = Meter()
        keep = self.meter.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.meter.setSizePolicy(keep)
        self.mute = button(kind="flat", icon_name="sound", tip=tr("Sound off (T)"), on=self.toggle_mute)
        self.volume = QtWidgets.QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100, value=self.store.get("volume", 50))
        self.volume.setFixedWidth(84)
        self.volume.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.volume.setAccessibleName(tr("Volume"))
        self.volume.setToolTip(tr("Volume"))
        self.volume.valueChanged.connect(self._volume)
        self.rec_audio = RecordButton(tr("Record"))
        self.rec_audio.setToolTip(tr("Records what you hear (R)"))
        self.rec_audio.toggled.connect(lambda on: self.record("audio", on))
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(0)
        left.addLayout(row(
            self.dial, 6, button(kind="flat", icon_name="left", tip=tr("Previous signal ( , )"), on=lambda: self.hop(-1)),
            button(kind="flat", icon_name="right", tip=tr("Next signal ( . )"), on=lambda: self.hop(1)), self.star, None,
            spacing=2))
        left.addWidget(self.about)
        self.header = QtWidgets.QWidget()
        self.header.setLayout(row(left, None, self.meter, 8, self.mute, self.volume, 8, self.rec_audio, spacing=4,
                                  margins=(16, 8, 16, 10)))
        self.header.layout().setStretch(0, 1)

        self.spectrum = v = SpectrumView()
        v.speed = self.store.get("speed", "normal") if self.store.get("speed", "normal") in SPEEDS else "normal"
        v.smooth = self.store.get("smooth", "normal") if self.store.get("smooth", "normal") in SMOOTH else "normal"
        v.boost = self.store.get("boost", 0)
        v.set_palette(self.store.get("palette", "Ember"))
        v.clicked.connect(self._clicked)
        v.context.connect(self._context_menu)
        v.settled.connect(self._settled)
        v.channel_moved.connect(self._channel_moved)
        v.stepped.connect(self.step)
        v.strip.flag.connect(self.open_bookmark)
        v.strip.band.connect(self._show_band)
        self.pulses = PulseView()
        self.start = StartPage(self, ICON)
        self.stack = QtWidgets.QStackedWidget()
        for w in (self.start, self.spectrum, self.pulses):
            self.stack.addWidget(w)
        self.morse, self.file_bar, self.strip = MorseLine(), FileBar(), ControlStrip(self)

        self.content = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(self.content)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.header)
        box.addWidget(self.stack, 1)
        for w in (self.morse, self.file_bar, self.strip):
            box.addWidget(w)
        self.toast = Toast(self.stack)
        self.drawer = Drawer(self)
        self.drawer.changed.connect(self._page_changed)
        middle = QtWidgets.QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        middle.addWidget(self.content, 1)
        middle.addWidget(self.drawer)
        outer = QtWidgets.QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(top)
        outer.addWidget(line())
        outer.addLayout(middle, 1)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.centralWidget().setFocus()                     # otherwise the first button wears a frame

    # ---- State -----------------------------------------------------------------------------
    @property
    def source(self):
        return self.engine.source if self.engine and self.ready else None

    @property
    def tunable(self):
        return bool(self.source and self.source.tunable)

    @property
    def streaming(self):
        return bool(self.source and self.source.can_listen and self.settings.view == "listen")

    @property
    def practising(self):
        return isinstance(self.source, DemoSource)

    def _show_state(self):
        """Connected or not: start page, header and tabs."""
        src = self.source
        for w in (self.header, self.strip):
            w.setVisible(bool(src))
        self.file_bar.source = src if isinstance(src, FileSource) else None
        self.file_bar.setVisible(bool(self.file_bar.source))
        if not src:
            self.stack.setCurrentWidget(self.start)
            self.morse.hide()
            busy = tr("Installing firmware") if self.flasher else tr("Connecting …") if self.engine else ""
            self.start.show_state(self.boards, self.error, busy, self.flash_log or tr("Please do not unplug the board."),
                                  self.offer_flash)
        for name, b in self.tabs.items():
            b.setEnabled(bool(src) and (src.tunable or name == "listen"))
        self.pill.setText(" " + (src.chip if src else tr("Connecting …") if self.engine else tr("Not connected")))
        self.pill.setIcon(look.dot(GREEN if self.tunable and not self.practising else AMBER if src else FAINT))
        self.pill.setToolTip(src.name if src else tr("Choose a receiver"))
        self.drawer.refresh("signals", "discover", "settings")

    def _sync(self):
        """Transfers self.settings to the display and the controls."""
        s, src = self.settings, self.source
        if not src:
            return
        self.tabs[s.view].setChecked(True)
        self.stack.setCurrentWidget(self.pulses if s.view == "pulse" else self.spectrum)
        self.dial.set(s.tune, self.streaming)
        text = bands.describe(s.tune)
        if self.practising:
            text = tr("Practice transmitter: {name}", name=self._station(s.tune)) if self._station(s.tune) else text
        elif isinstance(src, FileSource):
            text = tr("Recording: {name}", name=Path(src.name).name)
        self.about.setText(text)
        self.star.setChecked(self._bookmark_here() is not None)
        side = {"USB": 1, "LSB": -1}.get(s.mode, 0) if self.streaming else 0
        self.spectrum.place(s.tune, s.bandwidth if self.streaming else s.channel, side, s.view != "panorama")
        self.meter.setVisible(s.view != "panorama")
        self.rec_audio.setEnabled(s.view != "panorama")
        self.morse.setVisible(s.view == "listen" and s.morse)
        self.strip.sync(s, src, self.widths)
        self._flags()

    def change(self, **changes):
        """The only place where settings are changed."""
        self.settings = replace(self.settings, **changes)
        if self.ready:
            self.engine.update(**changes)
        if "ppm" in changes and self.serial:
            self.store.set(ppm={**self.store.get("ppm", {}), self.serial: self.settings.ppm})
        self._sync()
        self.saver.start()

    def save(self):
        s = self.aside or self.settings
        try:
            self.store.set(settings={k: getattr(s, k) for k in KEEP}, bookmarks=self.bookmarks, volume=self.volume.value(),
                           window=bytes(self.saveGeometry().toBase64()).decode())
        except OSError as e:
            self.toast.say(tr("The settings cannot be saved: {error}", error=e))

    def hint_once(self, key, text):
        seen = self.store.get("hints", [])
        if key not in seen:
            self.toast.say(text, seconds=9)
            self.store.set(hints=[*seen, key])

    # ---- Connection ------------------------------------------------------------------------
    def _poll(self):
        """Looks for boards while none is connected, and connects the usual one by itself."""
        if self.engine or self.flasher:
            return
        try:
            boards = list_ports()
        except OSError:
            return
        new = {s for *_, s in boards} - self.known
        self.known = {s for *_, s in boards}
        if boards != self.boards:
            self.boards = boards
            self._show_state()
        if self.store.get("auto", True):
            for port, _, serial in boards:
                if serial in new and serial == self.store.get("board", ""):
                    return self.connect_board(port)

    def _fill_menu(self):
        self.menu.clear()
        here = self.source.port if self.source else None
        for port, name, _ in list_ports():
            a = self.menu.addAction(tr("{name} on {port}", name=name, port=port.removeprefix("/dev/")),
                                    lambda p=port: self.connect_board(p))
            a.setCheckable(True)
            a.setChecked(port == here)
        if self.menu.isEmpty():
            self.menu.addAction(tr("No board found")).setEnabled(False)
        self.menu.addSeparator()
        a = self.menu.addAction(tr("Practice mode"), self.connect_demo)
        a.setCheckable(True)
        a.setChecked(self.practising)
        self.menu.addAction(tr("Open I/Q recording …"), self.pick_file)
        self.menu.addSeparator()
        self.menu.addAction(tr("Install firmware …"), self.flash)
        if self.engine:
            self.menu.addAction(tr("Disconnect"), self.leave)

    def connect_board(self, port):
        serial = next((s for p, _, s in list_ports() if p == port), port)
        self._connect(lambda: EspSource(port), serial)
        self.change(ppm=float(self.store.get("ppm", {}).get(serial, 0.0)))
        self.engine.settings = self.settings

    def connect_demo(self):
        self._connect(DemoSource)

    def open_file(self, path):
        self._connect(lambda: FileSource(path), aside=self.settings)

    def pick_file(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, tr("Open I/Q recording"), str(self.folder), "WAV (*.wav)")
        if path:
            self.open_file(path)

    def _connect(self, open_source, serial=None, aside=None):
        self.leave()
        self.stop_playback()
        self.serial, self.aside, self.offer_flash = serial, aside, False
        token = self.token = object()
        self.engine = Engine(open_source, self.settings, lambda kind, x: self.reported.emit(token, kind, x))
        self._show_state()

    def leave(self, error=""):
        """Disconnects the receiver."""
        for b in (self.rec_audio, self.strip.rec_iq):
            b.setChecked(False)
        engine, self.engine, self.token = self.engine, None, None
        if engine:
            self.setCursor(Qt.CursorShape.WaitCursor)
            engine.stop()
            self.unsetCursor()
        self.ready, self.error = False, error
        if self.aside:
            self.settings, self.aside = self.aside, None
        self.found = []
        self.spectrum.clear()
        if not self.toast.run:
            self.toast.hide()
        self._show_state()

    @QtCore.Slot(object, str, object)
    def _on_report(self, token, kind, value):
        if token is not self.token:
            return
        if kind == "connected":
            self._connected(value)
        elif kind in ("error", "no firmware"):
            stable, port = self.ready and time.monotonic() - self.since > 5, self.serial
            self.leave(value)
            self.offer_flash = kind == "no firmware"
            if stable:                                      # loose contact or reset: reconnect by itself
                self.known.discard(port)
            self._poll()
            self._show_state()
        elif kind == "full":
            for k, path in list(self.recording.items()):
                if str(path) == value:
                    (self.rec_audio if k == "audio" else self.strip.rec_iq).setChecked(False)
            self.toast.say(tr("The recording has ended: a WAV file cannot get any bigger."), seconds=10)
        else:
            self.toast.say(value)

    def _connected(self, src):
        self.ready, self.since = True, time.monotonic()
        self.settings = self.engine.settings
        self.dial.low, self.dial.high = src.range
        self.widths = [r for r in DemoSource.wide_rates if r in src.wide_rates] or src.wide_rates or self.widths
        self.spectrum.known = [f for f, kind, _ in scene.stations() if kind != "BURST"] if self.practising else ()
        self._show_state()
        if src.port:
            self.store.set(board=self.serial)
        if src.tunable:
            self.show_view(self.settings.view)
        else:
            self._sync()
            self._limits()

    def device_text(self):
        src = self.source
        if not src:
            return tr("No receiver connected.")
        if not src.tunable:
            return tr("Recording: {name}", name=src.name)
        low, high = (f / 1e6 for f in src.range)
        return (tr("{name}. Receives {low} to {high} MHz.", name=src.name, low=num(low), high=num(high)) + " " +
                (tr("Gapless reception, speech included.") if src.can_listen else tr("Short looks, no speech.")))

    # ---- Navigation ------------------------------------------------------------------------
    def _center(self, hz, view, rate):
        """Center of the picture for a frequency: a little beside it, because the device itself interferes in the center."""
        if view == "listen" and self.source.can_listen:
            return hz
        low, high = self.source.range
        c = hz + 0.08 * rate if hz + 0.08 * rate <= high else hz - 0.08 * rate
        return round(min(max(c, low), high) / 1e6) * 1e6

    def _rate(self, s=None):
        s = s or self.settings
        if s.view != "listen":
            return s.wide_rate
        return s.iq_rate if self.source.can_listen else self.source.pulse_rate

    def _limits(self):
        s, (low, high) = self.settings, self.source.range
        if s.view == "panorama":
            self.spectrum.limits, self.spectrum.max_width = s.span, s.span[1] - s.span[0]
        else:
            most = max(self.widths) if s.view == "wide" else max(IQ_RATES) if self.streaming else self._rate()
            if not self.source.tunable:
                most = self.source.rate
            self.spectrum.limits, self.spectrum.max_width = (low - 0.4 * most, high + 0.4 * most), most

    def show_view(self, view, **more):
        """Switches the view, on request along with a new frequency (tune=…) or other settings."""
        if not self.ready:
            return self.toast.say(tr("Connect a board first, or start practice mode."))
        if not self.tunable:
            self.tabs["listen"].setChecked(True)
            return self.toast.say(tr("A recording has no other frequencies. Connect the receiver again."))
        self.strip.rec_iq.setChecked(False)
        if view == "panorama":
            self.rec_audio.setChecked(False)
            more.setdefault("span", self.source.range)
        low, high = self.source.range
        s = replace(self.settings, view=view, **more)
        tune = min(max(s.tune, low), high)
        if s.tune != self.settings.tune:
            more["channel"] = bands.channel_width(tune)
        if view != self.settings.view or view != "pulse":
            self.spectrum.clear()
            self.spectrum.keep = False
        self.strip.pause.setChecked(False)
        self.strip.sweep.clear()
        if not self.toast.run:                              # hints of the previous view no longer fit
            self.toast.hide()
        self.change(**{**more, "view": view, "tune": tune, "center": self._center(tune, view, self._rate(s))})
        self._limits()
        self.pulses.clear(tune if view == "pulse" else None)
        self.morse.clear()
        if view == "panorama":
            self.found = []
            if self.store.get("signals", True) and not self.drawer.name:
                self.drawer.open("signals")
            self.hint_once("panorama", tr("Click a signal to see it up close."))
        elif view == "wide":
            self.hint_once("wide", tr("A click picks a frequency, the wheel zooms, dragging pans. You hear what is "
                                      "going on at the chosen frequency."))
        elif view == "listen" and not self.source.can_listen:
            self.hint_once("live", tr("An {chip} takes many hundred short looks per second. The humming, ticking "
                                      "and rattling you hear is real, but it cannot do speech.",
                                      chip=self.source.chip))
        self.drawer.refresh("signals")

    def tune(self, hz):
        """Chooses a frequency. The picture only moves along if the frequency would end up at its edge."""
        if not self.ready:
            return self.toast.say(tr("Connect a board first, or start practice mode."))
        s, v = self.settings, self.spectrum
        low, high = self.source.range
        hz = min(max(hz, low), high)
        changes = {"tune": hz}
        if abs(hz - s.tune) > 0.3e6:
            changes["channel"] = bands.channel_width(hz)
        if s.view in ("wide", "listen"):
            rate, center = self._rate(), self.engine.center
            if not self.tunable or "iq" in self.recording:
                changes["tune"] = hz = min(max(hz, center - 0.48 * rate), center + 0.48 * rate)
            elif abs(hz - center) > 0.42 * rate:
                changes["center"] = self._center(hz, s.view, rate)
            width = v.hi - v.lo
            if v.zoomed() and not v.lo + 0.05 * width < hz < v.hi - 0.05 * width:
                v.set_range(hz - width / 2, hz + width / 2)
                v.keep = "center" in changes
        elif s.view == "pulse" and hz != s.tune:
            self.pulses.clear(hz)
        if hz != s.tune:
            self.morse.clear()
        self.change(**changes)

    def step(self, count):
        s = self.settings
        self.tune(s.tune + count * bands.auto_step(s.view, s.mode, s.tune))

    def hop(self, direction):
        """Jumps to the next signal found, even beyond the edge of the picture."""
        if not self.ready:
            return
        s, v = self.settings, self.spectrum
        near = v.signals() if s.view != "pulse" else []
        far = [] if self.streaming else [x for x in self.found if not near or not v.data[0] < x.at < v.data[1]]
        gap = 1.5e3 if self.streaming else 0.25e6
        ahead = [x for x in near + far if (x.at - s.tune) * direction > gap]
        if ahead:
            self.tune(min(ahead, key=lambda x: abs(x.at - s.tune)).at)
        else:
            self.toast.say(tr("There is no other signal in this direction right now."), seconds=3)

    def open_signal(self, sig):
        """From the list of signals: the panorama leads to the spectrum, any other view stays."""
        view = "wide" if self.settings.view == "panorama" else self.settings.view
        rate = min((r for r in self.widths if r >= 3.5 * (sig.high - sig.low)), default=max(self.widths))
        self.show_view(view, tune=sig.at, wide_rate=rate, mode="AM", bandwidth=50_000.0, morse=False)

    def open_tip(self, tip, hz):
        view = tip.view if tip.view != "listen" or self.source and self.source.can_listen else "wide"
        self.show_view(view, tune=hz, mode=tip.mode, bandwidth=float(tip.bandwidth), wide_rate=max(self.widths))

    def open_station(self, station):
        hz, kind, _ = station
        mode = "AM" if kind == "BURST" else kind
        self.show_view("pulse" if kind == "BURST" else "listen", tune=float(hz), mode=mode,
                       bandwidth=float(MODES[mode][0]), morse=kind == "CW")

    def _show_band(self, low, high):
        """Click in the band plan: shows exactly this band."""
        if not self.tunable or self.streaming:
            return
        a, b = max(low, self.source.range[0]), min(high, self.source.range[1])
        if a >= b:
            return self.toast.say(tr("This band is outside of what your board receives."))
        s = self.settings
        rate = min((r for r in self.widths if r >= b - a), default=max(self.widths))
        if s.view == "panorama" and b - a > rate:
            self.spectrum.set_range(a - 0.05 * (b - a), b + 0.05 * (b - a))
        else:
            tune = s.tune if a <= s.tune < b else bands.snap((a + b) / 2)
            self.show_view("wide", tune=tune, wide_rate=rate)

    def _clicked(self, hz):
        self.centralWidget().setFocus()
        if not self.ready:
            return
        s, v = self.settings, self.spectrum
        if self.streaming:
            step = 100 if s.mode in ("USB", "LSB", "CW") or v.hi - v.lo < 50e3 else 1000
            self.tune(round(hz / step) * step)
        elif s.view == "panorama":
            near = [x for x in self.found if x.low - 3e6 <= hz <= x.high + 3e6]
            if near:
                self.open_signal(min(near, key=lambda x: (abs(x.at - hz), -x.peak)))
            else:
                self.show_view("wide", tune=bands.snap(round(hz / 1e5) * 1e5))
        else:
            self.tune(bands.snap(round(hz / 1e3) * 1e3, 0.012 * (v.hi - v.lo)))

    def _settled(self, low, high):
        """After zooming or panning: adapts width and center of the receiver to the visible part."""
        s = self.settings
        if not self.tunable or s.view not in ("wide", "listen"):
            return
        have, center, width = self._rate(), self.engine.center, high - low
        rates = (self.widths if s.view == "wide" else [r for r in IQ_RATES if 0.9 * r >= s.bandwidth] or [max(IQ_RATES)]
                 if self.streaming else [have])
        want = min((r for r in rates if r >= 1.25 * width), default=max(rates))
        inside = center - 0.505 * have <= low and high <= center + 0.505 * have
        if inside and (width > 0.4 * have or want == have):
            return
        if "iq" in self.recording:
            return self.toast.say(tr("While I/Q is being recorded, the receiver stays where it is."))
        c = (low + high) / 2
        if not self.streaming:
            off = 0.08 * want - abs(s.tune - c)
            if off > 0:                                     # move the disturbed center of the picture away from the frequency
                c += min(off, max(0.0, (want - width) / 2)) * (1 if c >= s.tune else -1)
            c = round(c / 1e6) * 1e6
        c = min(max(c, self.source.range[0]), self.source.range[1])
        self.spectrum.keep = True
        changes = {"center": c, "tune": min(max(s.tune, c - 0.45 * want), c + 0.45 * want)}
        if s.view == "wide" or self.streaming:
            changes["wide_rate" if s.view == "wide" else "iq_rate"] = want
        self.change(**changes)

    def _channel_moved(self, hz, width):
        s = self.settings
        if self.streaming:
            _, low, high = MODES[s.mode]
            self.change(bandwidth=float(round(min(max(width, low), high), -1)))
        elif s.view != "panorama":
            self.change(channel=min(max(width, 0.2e6), 40e6))
        if abs(hz - s.tune) > 1:
            self.tune(round(hz / 100) * 100)

    def set_width(self, rate):
        self.show_view("wide", wide_rate=rate)

    def set_span(self, span):
        if span == "view":
            low, high = self.spectrum.lo, self.spectrum.hi
            pad = max(0.0, (100e6 - (high - low)) / 2)
            a, b = self.source.range
            low = min(max(low - pad, a), b - 100e6)
            span = low, min(max(high + pad, low + 100e6), b)
        self.show_view("panorama", span=span or self.source.range)

    def restart(self):
        if self.settings.view == "panorama":
            self.show_view("panorama", span=self.settings.span, run=self.settings.run + 1)
        else:
            self.pulses.clear(self.settings.tune)
            self.change(run=self.settings.run + 1)

    # ---- Bookmarks -------------------------------------------------------------------------
    def _bookmark_here(self):
        return next((m for m in self.bookmarks if abs(m["hz"] - self.settings.tune) < 500), None)

    def toggle_bookmark(self):
        here = self._bookmark_here()
        self.delete_bookmark(here) if here else self.add_bookmark()
        self._sync()

    @staticmethod
    def _station(hz):
        """Name of the artificial transmitter on this frequency, or None."""
        return next((tr(n) for f, _, n in scene.stations() if abs(f - hz) < 1500), None)

    def add_bookmark(self, hz=None):
        s = self.settings
        hz = s.tune if hz is None else hz
        name = self.practising and self._station(hz) or bands.short_name(hz)
        mark = {"hz": hz, "name": name, "view": s.view if s.view != "panorama" else "wide", "mode": s.mode,
                "bandwidth": s.bandwidth}
        self.bookmarks.append(mark)
        self._marks_changed()
        self.toast.say(tr("Bookmarked: {name}, {frequency}", name=name, frequency=mhz(hz)), tr("Rename"),
                       lambda: self.rename_bookmark(mark))

    def rename_bookmark(self, mark):
        name, ok = QtWidgets.QInputDialog.getText(
            self, tr("Rename"), tr("Name for {frequency}", frequency=mhz(mark["hz"])), text=mark["name"])
        if ok and name.strip():
            mark["name"] = name.strip()[:80]
            self._marks_changed()

    def delete_bookmark(self, mark):
        self.bookmarks.remove(mark)
        self._marks_changed()

        def undo():
            self.bookmarks.append(mark)
            self._marks_changed()
        self.toast.say(tr("Deleted: {name}", name=mark["name"]), tr("Undo"), undo)

    def open_bookmark(self, mark):
        self.show_view(mark["view"], tune=mark["hz"], mode=mark["mode"], bandwidth=mark["bandwidth"],
                       morse=mark["mode"] == "CW")

    def _marks_changed(self):
        self.drawer.refresh("bookmarks")
        self.star.setChecked(self._bookmark_here() is not None)
        self._flags()
        self.saver.start()

    def _flags(self):
        self.spectrum.set_flags([(m["hz"], m["name"], m) for m in self.bookmarks], [x.at for x in self.found])

    # ---- Recordings ------------------------------------------------------------------------
    def record(self, kind, on):
        b = self.rec_audio if kind == "audio" else self.strip.rec_iq
        if on:
            problem = ("" if self.ready else tr("Connect a receiver first.")) or (
                tr("The panorama has no sound yet. Pick a signal first.") if self.settings.view == "panorama" else "")
            if not problem:
                try:
                    self.recording[kind] = self.engine.record(kind, self.folder)
                except OSError as e:
                    problem = tr("Recording is not possible: {error}", error=e)
            if problem:
                b.setChecked(False)
                self.toast.say(problem)
        elif kind in self.recording:
            path = self.recording.pop(kind)
            r = self.engine.stop_recording(kind) if self.engine else None
            b.setText(tr("Record") if kind == "audio" else tr("Record I/Q"))
            if r and not r.frames:
                path.unlink(missing_ok=True)                # there was nothing to hear: do not keep an empty file
                self.toast.say(tr("There was nothing to hear, so the empty recording was not kept."))
            else:
                self.toast.say(tr("Saved, {time}", time=clock(r.seconds)) if r else tr("Saved"), tr("Show"),
                               lambda: self.drawer.open("recordings"))
            self.drawer.refresh("recordings")

    def play(self, path, kind):
        if kind == "iq":
            return self.open_file(path)
        again = self.playback and self.playback.path == Path(path)
        self.stop_playback()
        if again:
            return
        if not self.pipe:
            return self.toast.say(tr("No sound output found."))
        try:
            self.playback = Playback(path)
        except (OSError, ValueError, EOFError) as e:
            self.toast.say(tr("This cannot be played: {error}", error=e))

    def stop_playback(self):
        if self.playback:
            self.playback.close()
            self.playback = None
        self.drawer.pages["recordings"].progress(None)

    def trash(self, path):
        path = Path(path)
        if self.playback and self.playback.path == path:
            self.stop_playback()
        ok, where = QtCore.QFile.moveToTrash(str(path))
        self.drawer.refresh("recordings")
        if not ok:
            return self.toast.say(tr("That could not be moved to the trash."))

        def undo():
            try:
                os.replace(where, path)
                (Path(where).parent.parent / "info" / f"{Path(where).name}.trashinfo").unlink(missing_ok=True)
            except OSError as e:
                self.toast.say(tr("That did not work: {error}", error=e))
            self.drawer.refresh("recordings")
        self.toast.say(tr("Moved to the trash"), tr("Undo"), undo)

    def open_folder(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return self.toast.say(tr("The folder cannot be created: {error}", error=e))
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.folder)))

    def set_folder(self, path):
        self.folder = Path(path)
        self.store.set(folder=str(path))

    def _file(self, ending):
        self.folder.mkdir(parents=True, exist_ok=True)
        return self.folder / f"ESP-Funk_{time.strftime('%Y%m%d_%H%M%S')}_{round(self.settings.tune)}Hz.{ending}"

    def save_picture(self):
        if not self.ready:
            return
        self.toast.hide()
        try:
            path = self._file("png")
        except OSError as e:
            return self.toast.say(tr("The picture cannot be saved: {error}", error=e))
        if self.content.grab().save(str(path)):
            self.toast.say(tr("Picture saved"), tr("Open folder"), self.open_folder)
        else:
            self.toast.say(tr("The picture could not be saved."))

    def save_table(self):
        if self.spectrum.average is None:
            return
        try:
            path = self._file("csv")
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";" if i18n.decimal == "," else ",")
                w.writerow([tr("Frequency (MHz)"), tr("Average (dB above noise)"), tr("Peak (dB above noise)")])
                for hz, a, b in zip(*self.spectrum.table()):
                    w.writerow([x.replace(".", i18n.decimal) for x in (f"{hz / 1e6:.6f}", f"{a:.1f}", f"{b:.1f}")])
        except OSError as e:
            return self.toast.say(tr("This cannot be saved: {error}", error=e))
        self.toast.say(tr("Measurements saved as a table"), tr("Open folder"), self.open_folder)

    def _context_menu(self, point, hz):
        if not self.ready:
            return
        streaming = self.streaming
        reach = 0.012 * (self.spectrum.hi - self.spectrum.lo)
        hz = round(hz / 100) * 100 if streaming else bands.snap(round(hz / 1e3) * 1e3, reach)
        self.popup = m = QtWidgets.QMenu(self)
        m.addAction(mhz(hz)).setEnabled(False)
        if self.tunable:
            for view, text in (("wide", tr("Look up close")), ("listen", tr("Listen")), ("pulse", tr("Measure pulses"))):
                if view != self.settings.view:
                    m.addAction(text, lambda v=view: self.show_view(v, tune=hz))
            m.addAction(tr("Bookmark"), lambda: self.add_bookmark(hz))
        m.addSeparator()
        m.addAction(tr("Show the whole picture"), self.spectrum.full_range).setEnabled(self.spectrum.zoomed())
        m.addAction(tr("Save as picture"), self.save_picture)
        m.addAction(tr("Save measurements as table"), self.save_table)
        m.popup(point)

    # ---- Sound -----------------------------------------------------------------------------
    def _start_audio(self):
        if self.sink:
            self.sink.stop()
            self.sink.deleteLater()
        self.sink = self.pipe = None
        fmt = QtMultimedia.QAudioFormat()
        fmt.setSampleRate(AUDIO_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QtMultimedia.QAudioFormat.SampleFormat.Int16)
        devices = QtMultimedia.QMediaDevices
        dev = next((d for d in devices.audioOutputs() if d.id().data().decode("utf-8", "replace") == self.audio_id),
                   devices.defaultAudioOutput())
        if dev.isNull():
            return
        self.sink = QtMultimedia.QAudioSink(dev, fmt, self)
        self.sink.setBufferSize(AUDIO_RATE * 2 // 5)        # 200 ms
        self.pipe = self.sink.start()

    def set_audio_device(self, name):
        if name is not None and name != self.audio_id:
            self.audio_id = name
            self.store.set(audio=name)
            self._start_audio()

    def _volume(self, _):
        if self.muted:
            self.toggle_mute()
        self.saver.start()

    def toggle_mute(self):
        self.muted = not self.muted
        self.mute.setIcon(icon("mute" if self.muted else "sound", AMBER if self.muted else look.TEXT))
        self.mute.setToolTip(tr("Sound on (T)") if self.muted else tr("Sound off (T)"))

    def _feed_audio(self):
        n = self.sink.bytesFree() // 2 if self.pipe else 0
        if n <= 0:
            return
        if self.playback:
            a = self.playback.take(n)
            if self.playback.done:
                self.stop_playback()
        else:
            a = self.engine.audio.get(n) if self.engine else np.zeros(n, np.float32)
        volume = 0.0 if self.muted else 2 * (self.volume.value() / 100) ** 2
        self.pipe.write((np.clip(a * volume, -1, 1) * 32767).astype("<i2").tobytes())

    # ---- Display ---------------------------------------------------------------------------
    def _tick(self):
        self._feed_audio()
        now = time.monotonic()
        if self.playback:
            self.drawer.pages["recordings"].progress(self.playback)
        if not self.ready:
            return
        e, s = self.engine, self.settings
        # In the panorama every picture contains all earlier ones: the newest is enough, a few times per second
        frames = [] if s.view == "panorama" and now - self.drawn_at < 0.12 else e.take_frames()
        if frames:
            self.drawn_at = now
        for f in frames[-1:] if s.view == "panorama" else frames:
            if (f.hold is not None) == (s.view == "panorama"):      # stragglers of the previous view
                self.spectrum.add(f)
        if frames and s.view == "panorama" and now - self.found_at > 0.6:
            self.found_at, self.found = now, self.spectrum.signals()
            n = frames[-1].sweeps
            self.strip.sweep.setText("" if not n else tr("1 sweep") if n == 1 else tr("{n} sweeps", n=n))
            self.drawer.refresh("signals")
            self._flags()
        result = e.take_pulses()
        if result and result[0] == s.tune and s.view == "pulse":
            self.pulses.show_result(result[1], s.tune, dict(e.packets))
        text = e.take_text()
        if s.morse:
            self.morse.add(text, e.wpm)
        self.meter.set(e.level if frames or result else self.meter.value, e.overload and s.gain is not None)
        if self.file_bar.source:
            self.file_bar.refresh()
        for kind, b in (("audio", self.rec_audio), ("iq", self.strip.rec_iq)):
            r = e.recorders.get(kind)
            if r and b.isChecked():
                b.setText(clock(r.seconds))

    def set_palette(self, name):
        self.store.set(palette=name)
        self.spectrum.set_palette(name)

    def set_language(self, code):
        self.store.set(language=code)
        QtCore.QTimer.singleShot(0, self.outdated.emit)

    def set_region(self, key):
        self.store.set(region=key)
        QtCore.QTimer.singleShot(0, self.outdated.emit)

    def set_display(self, **changes):
        self.store.set(**changes)
        for key, value in changes.items():
            setattr(self.spectrum, key, value)

    def set_hold(self, on):
        self.spectrum.set_hold(on)

    def set_frozen(self, on):
        self.spectrum.frozen = on

    # ---- Drawer, keys, window --------------------------------------------------------------
    def _page_clicked(self, name):
        self.drawer.open(None if self.drawer.name == name else name)
        if name == "signals":
            self.store.set(signals=self.drawer.name == name)

    def _page_changed(self, name):
        for key, b in self.page_buttons.items():
            b.setChecked(key == name)

    def keyPressEvent(self, ev):
        key, shift = ev.key(), bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_O:
                self.pick_file()
            elif key == Qt.Key.Key_Q:
                self.close()
            return
        K = Qt.Key
        views = dict(zip((K.Key_1, K.Key_2, K.Key_3, K.Key_4), VIEWS))
        v = self.spectrum
        actions = {
            K.Key_F: self.dial.enter, K.Key_Comma: lambda: self.hop(-1), K.Key_Period: lambda: self.hop(1),
            K.Key_Plus: lambda: v.zoom(0.6, self.settings.tune), K.Key_Minus: lambda: v.zoom(1 / 0.6, self.settings.tune),
            K.Key_0: v.full_range, K.Key_Space: self._pause, K.Key_H: self.strip.hold.toggle,
            K.Key_R: self.rec_audio.toggle, K.Key_M: self.toggle_bookmark, K.Key_S: self.save_picture,
            K.Key_T: self.toggle_mute, K.Key_F1: lambda: self._page_clicked("help"), K.Key_F11: self._full_screen,
            K.Key_Escape: self._escape,
        }
        if key in views:
            self.show_view(views[key])
        elif key in (K.Key_Left, K.Key_Right) and self.ready:
            self.step((10 if shift else 1) * (1 if key == K.Key_Right else -1))
        elif key in (K.Key_F1, K.Key_F11, K.Key_Escape, K.Key_T) or key in actions and self.ready:
            actions[key]()
        else:
            super().keyPressEvent(ev)

    def _pause(self):
        self.file_bar.toggle() if self.file_bar.source else self.strip.pause.toggle()

    def _full_screen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def _escape(self):
        if self.drawer.name:
            self._page_clicked(self.drawer.name)
        elif self.isFullScreen():
            self.showNormal()

    def set_menu_entry(self, on):
        try:
            if not on:
                return self.menu_entry.unlink(missing_ok=True)
            command = []
            for part in self.start_command:
                for c in '\\"`$':
                    part = part.replace(c, "\\" + c)
                command.append(f'"{part}"')
            picture = self.menu_entry.parent.parent / "icons" / "hicolor" / "scalable" / "apps" / "esp-funk.svg"
            picture.parent.mkdir(parents=True, exist_ok=True)
            picture.write_bytes(ICON.read_bytes())
            text = (HERE / "esp-funk.desktop").read_text("utf-8").replace("Exec=esp-funk", f"Exec={' '.join(command)}")
            if not self.menu_entry.exists() or self.menu_entry.read_text("utf-8") != text:
                self.menu_entry.parent.mkdir(parents=True, exist_ok=True)
                self.menu_entry.write_text(text, "utf-8")
        except OSError as e:
            self.toast.say(tr("The start menu entry could not be changed: {error}", error=e))

    # ---- Firmware --------------------------------------------------------------------------
    def flash(self):
        port = self.source.port if self.source else None
        boards = list_ports()
        if not port and len(boards) == 1:
            port = boards[0][0]
        elif not port and boards:
            names = [tr("{name} on {port}", name=d, port=p) for p, d, _ in boards]
            name, ok = QtWidgets.QInputDialog.getItem(self, tr("Install firmware"), tr("On which board?"), names, 0, False)
            if not ok:
                return
            port = boards[names.index(name)][0]
        if not port:
            return self.toast.say(tr("No board found. Is it a data cable and not just a charging cable?"))
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.NoIcon, tr("Install firmware"),
                                    tr("This installs the receiver firmware ESP-SDR on the board at {port}.", port=port),
                                    parent=self)
        box.setInformativeText(tr("The program that is on it now will be overwritten. If you want to keep it, back it up "
                                  "first. The README tells you how."))
        yes = box.addButton(tr("Overwrite"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(box.addButton(tr("Cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole))
        box.exec()
        if box.clickedButton() is not yes:
            return
        self.leave()
        self.flash_log = ""
        self.flasher = QtCore.QProcess(self)
        self.flasher.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        self.flasher.setWorkingDirectory(str(ROOT))
        self.flash_output = ""
        self.flasher.readyReadStandardOutput.connect(self._flash_read)
        self.flasher.finished.connect(lambda code, _: self._flash_done(code, port))
        self.flasher.start(SELF[0], [*SELF[1:], "flash", "--port", port, "--yes", "--language", i18n.language])
        self._show_state()

    def _flash_read(self):
        self.flash_output += bytes(self.flasher.readAllStandardOutput()).decode(errors="replace")
        lines = [x.strip() for x in self.flash_output.replace("\r", "\n").split("\n") if x.strip()]
        self.flash_log = lines[-1][:90] if lines else ""
        self._show_state()

    def _flash_done(self, code, port):
        self.flasher, self.flash_log = None, ""
        self.error = tr("Installing did not work:\n{output}", output=self.flash_output.strip()[-400:]) if code else ""
        self.offer_flash = bool(code)
        self._show_state()
        if not code:                                        # the board restarts and reports back in a moment
            QtCore.QTimer.singleShot(2500, lambda: None if self.engine else self.connect_board(port))

    def closeEvent(self, ev):
        if self.flasher:
            self.toast.say(tr("Firmware is being installed. Please wait until it is done."))
            return ev.ignore()
        self.timer.stop()
        self.slow.stop()
        self.save()
        self.leave()
        self.stop_playback()
        if self.sink:
            self.sink.stop()
        ev.accept()
