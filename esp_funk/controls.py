"""Bar below the picture: shows only what has an effect in the chosen view. Plus start page and player bar."""
import math

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from .dsp import MODES
from .i18n import N_, tr
from .look import RED, clock, icon, num, width_text
from .widgets import Field, Flow, RecordButton, Segments, Switch, button, label, row

MODE_HELP = {
    "AM": N_("The strength of the signal is the sound. Good for making pulses and digital services audible."),
    "NFM": N_("Narrow FM: the frequency swings with the voice. Typical of handheld radios."),
    "WFM": N_("Wide FM: sounds like broadcast radio, but needs a lot of bandwidth."),
    "USB": N_("Upper sideband (SSB), common in amateur radio.\n"
              "If voices sound like cartoon characters, you are slightly off the frequency."),
    "LSB": N_("Lower sideband (SSB): the mirror image of USB."),
    "CW": N_("Morse code: turns the carrier into a 700 Hz tone and writes down the text."),
}
SPANS = [(N_("Everything"), None, N_("Search the whole receiving range")),
         (N_("DECT, phones"), (1_850e6, 2_200e6), N_("1850 to 2200 MHz")),
         (N_("Wi-Fi, Bluetooth"), (2_390e6, 2_490e6), N_("2390 to 2490 MHz")),
         (N_("Visible part"), "view", N_("Search only what is in view right now (at least 100 MHz)"))]


def slider(low, high, on, width=112):
    s = QtWidgets.QSlider(Qt.Orientation.Horizontal, minimum=low, maximum=high)
    s.setFixedWidth(width)
    s.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    s.valueChanged.connect(on)
    return s


def value_label(width):
    w = label()
    w.setFixedWidth(width)
    return w


class ControlStrip(QtWidgets.QWidget):
    """Knows only the window; all changes go through `window.change`."""

    def __init__(self, window):
        super().__init__()
        self.win, self.syncing = window, False
        self.span = Segments([(tr(name), span, tr(tip)) for name, span, tip in SPANS], window.set_span)
        self.width_ = Segments((), window.set_width)
        self.mode = Segments([(m, m, tr(MODE_HELP[m])) for m in MODES], self._mode)
        self.filter = slider(0, 200, self._filter, 96)
        self.filter_text = value_label(62)
        self.squelch = slider(0, 40, lambda v: self._set(squelch=float(v)), 78)
        self.squelch_text = value_label(40)
        self.gate = slider(0, 30, lambda v: self._set(gate=float(v)), 96)
        self.gate_text = value_label(40)
        self.auto = button(tr("Auto"), "chip", tip=tr("Turns itself down as soon as something overloads.\n"
                                                        "Switch it off to set the gain by hand."), checkable=True,
                           on=self._auto)
        self.gain = slider(0, 82, self._gain, 100)
        self.gain_text = value_label(22)
        self.morse = Switch(lambda on: self._set(morse=on))
        self.hold = button(tr("Hold peaks"), "chip", tip=tr("Also shows the strongest level since you switched this on (H)"),
                           checkable=True, on=window.set_hold)
        self.pause = button(tr("Freeze"), "chip", tip=tr("Freezes the picture while reception goes on (space bar)"),
                            checkable=True, on=window.set_frozen)
        self.again = button(tr("Start over"), "chip", tip=tr("Discards what has been measured so far"), on=window.restart)
        self.rec_iq = RecordButton(tr("Record I/Q"))
        self.rec_iq.setToolTip(tr("Saves the raw radio signal. You can open it later and demodulate it differently.\n"
                                  "Takes up to 1 MB per second."))
        self.rec_iq.toggled.connect(lambda on: window.record("iq", on))
        self.sweep = label("", "soft")
        self.fields = {
            "span": Field(tr("Range"), self.span),
            "width": Field(tr("Width"), self.width_, tip=tr("Narrower shows more detail. The mouse wheel switches by itself.")),
            "mode": Field(tr("Mode"), self.mode, tip=tr("How radio turns into sound.")),
            "filter": Field(tr("Filter"), self.filter, self.filter_text,
                            tip=tr("How much around the chosen frequency you hear.")),
            "squelch": Field(tr("Squelch"), self.squelch, self.squelch_text,
                             tip=tr("Mutes the sound until the signal rises this far above the noise.")),
            "gate": Field(tr("Threshold"), self.gate, self.gate_text,
                          tip=tr("Only what rises this far above the noise can be heard.")),
            "gain": Field(tr("Gain"), self.auto, self.gain, self.gain_text,
                          tip=tr("Too much overloads, too little drowns in the noise.")),
            "morse": Field(tr("Morse"), self.morse, tip=tr("Translates Morse code on the chosen frequency into text.")),
            "show": Field(tr("Display"), self.hold, self.pause),
            "again": Field(tr("Measurement"), self.again, self.sweep),
            "iq": Field(tr("Radio signal"), self.rec_iq),
        }
        flow = Flow()
        flow.setContentsMargins(16, 8, 16, 12)
        for f in self.fields.values():
            flow.addWidget(f)
        self.setLayout(flow)
        self.gain_timer = QtCore.QTimer(self, interval=150, singleShot=True,
                                        timeout=lambda: self.win.change(gain=self.gain.value()))
        policy = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    # ---- Operation -------------------------------------------------------------------------
    def _set(self, **changes):
        if not self.syncing:
            self.win.change(**changes)

    def _mode(self, mode):
        self._set(mode=mode, bandwidth=float(MODES[mode][0]), morse=mode == "CW")

    def _filter(self, v):
        _, low, high = MODES[self.win.settings.mode]
        self._set(bandwidth=float(round(low * (high / low) ** (v / 200), -1 if low < 1000 else -2)))

    def _auto(self, on):
        """Switching it off keeps what the automatic gain chose last."""
        self._set(gain=None if on else self.win.engine.gain)

    def _gain(self, v):
        self.gain_text.setText(str(v))
        if not self.syncing:
            self.gain_timer.start()

    # ---- Display ---------------------------------------------------------------------------
    def sync(self, settings, source, widths):
        s = settings
        streaming = source.can_listen
        shown = {"panorama": ("span", "gain", "show", "again"),
                 "wide": ("width", "gate", "gain", "show"),
                 "listen": ("mode", "filter", "squelch", "gain", "morse", "show", "iq") if streaming else
                 ("gate", "gain", "morse", "show"),
                 "pulse": ("gain", "again")}[s.view]
        if not source.tunable:
            shown = ("mode", "filter", "squelch", "morse", "show")
        self.syncing = True
        for name, field in self.fields.items():
            if field.isHidden() == (name in shown):
                field.setVisible(name in shown)
        self.hold.setVisible(s.view != "panorama")          # the panorama always holds its peaks
        low, high = source.range
        self.span.select(None if s.span == (low, high) else next((v for _, v, _ in SPANS if v == s.span), "view"))
        self.width_.set_options([(f"{r // 10**6} MHz", r) for r in widths])
        self.width_.select(s.wide_rate)
        self.mode.select(s.mode)
        _, low, high = MODES[s.mode]
        self.filter.setValue(round(200 * math.log(s.bandwidth / low) / math.log(high / low)))
        self.filter_text.setText(width_text(s.bandwidth))
        self.squelch.setValue(round(s.squelch))
        self.squelch_text.setText(f"{num(s.squelch)} dB" if s.squelch else tr("off"))
        self.gate.setValue(round(s.gate))
        self.gate_text.setText(f"{num(s.gate)} dB" if s.gate else tr("off"))
        self.gain.setRange(*source.gain_range)
        self.auto.setChecked(s.gain is None)
        for w in (self.gain, self.gain_text):
            w.setVisible(s.gain is not None)
        if s.gain is not None and not self.gain_timer.isActive():
            self.gain.setValue(s.gain)
        self.morse.setChecked(s.morse)
        self.syncing = False


class MorseLine(QtWidgets.QWidget):
    """Decoded Morse text; the latest characters are always visible."""

    def __init__(self):
        super().__init__()
        self.text = ""
        self.show_ = QtWidgets.QLineEdit(readOnly=True, placeholderText=tr("Waiting for Morse code …"))
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont).family()
        self.show_.setStyleSheet(f"font-family: '{font}'; font-size: 17px;")
        self.speed = label("", "caption")
        self.speed.setToolTip(tr("Words per minute"))
        copy = button(tr("Copy"), "flat", on=lambda: QtGui.QGuiApplication.clipboard().setText(self.text.strip()))
        clear = button(tr("Clear"), "flat", on=self.clear)
        self.setLayout(row(label(tr("Morse"), "caption"), self.show_, self.speed, copy, clear,
                           margins=(16, 6, 12, 0)))

    def clear(self):
        self.text = ""
        self.show_.clear()

    def add(self, text, wpm):
        if text:
            self.text = (self.text + text)[-4000:]
            self.show_.setText(self.text[-200:].lstrip())
            self.show_.end(False)
        self.speed.setText(tr("{n} wpm", n=num(wpm)) if wpm else "")


class FileBar(QtWidgets.QWidget):
    """Plays an I/Q recording: pause and position."""

    def __init__(self):
        super().__init__()
        self.source = None
        self.play = button(kind="flat", icon_name="pause", tip=tr("Pause (space bar)"), on=self.toggle)
        self.bar = QtWidgets.QSlider(Qt.Orientation.Horizontal, maximum=1000)
        self.bar.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.bar.setAccessibleName(tr("Position"))
        self.bar.valueChanged.connect(self._seek)
        self.time = label("", "soft")
        self.setLayout(row(self.play, self.bar, self.time, margins=(10, 4, 16, 0)))
        self.moving = False

    def toggle(self):
        if self.source:
            self.source.paused = not self.source.paused
            self.refresh()

    def _seek(self, v):
        if self.source and not self.moving:
            self.source.seek(v / 1000 * self.source.duration)

    def refresh(self):
        f = self.source
        self.moving = True
        if not self.bar.isSliderDown():
            self.bar.setValue(round(1000 * f.position / f.duration))
        self.moving = False
        self.time.setText(tr("{now} of {all}", now=clock(f.position), all=clock(f.duration)))
        if self.play.property("paused") != f.paused:
            self.play.setProperty("paused", f.paused)
            self.play.setIcon(icon("play" if f.paused else "pause"))
            self.play.setToolTip(tr("Continue (space bar)") if f.paused else tr("Pause (space bar)"))


class StartPage(QtWidgets.QWidget):
    """Without a receiver: one click to the board, to practice mode or to a recording."""

    def __init__(self, window, icon_path):
        super().__init__()
        self.win, self.boards = window, None
        picture = QtWidgets.QLabel()
        picture.setPixmap(QtGui.QIcon(str(icon_path)).pixmap(72, 72))
        picture.setFixedHeight(84)
        self.head = label("", "big")
        self.text = label("", "soft", wrap=True)
        self.error = label("", wrap=True)
        self.error.setStyleSheet(f"color: {RED};")
        self.error.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for w in (picture, self.head, self.text, self.error):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.flash = button(tr("Install firmware …"), on=window.flash)
        self.choices = QtWidgets.QVBoxLayout()
        self.choices.setSpacing(8)
        self.practice = button(tr("Practice mode"), on=window.connect_demo,
                               tip=tr("Artificial transmitters to try things out, no hardware needed"))
        self.file = button(tr("Open I/Q recording …"), "flat", on=window.pick_file)
        inner = QtWidgets.QWidget()
        inner.setFixedWidth(440)
        box = QtWidgets.QVBoxLayout(inner)
        box.setSpacing(10)
        for w in (picture, self.head, self.text, self.error, self.flash):
            box.addWidget(w)
        box.addSpacing(8)
        box.addLayout(self.choices)
        box.addWidget(self.practice)
        box.addWidget(self.file)
        outer = QtWidgets.QVBoxLayout(self)
        outer.addStretch(2)
        outer.addLayout(row(None, inner, None))
        outer.addStretch(3)

    def show_state(self, boards, error="", busy="", log="", offer_flash=False):
        self.head.setText(busy or (tr("Ready to connect") if boards else tr("No board found")))
        self.text.setText(log if busy else "" if boards else
                          tr("Plug in your ESP32 with a data cable. It will then show up here by itself."))
        self.text.setVisible(bool(self.text.text()))
        self.error.setText(error)
        self.error.setVisible(bool(error) and not busy)
        self.flash.setVisible(offer_flash and bool(boards) and not busy)
        for w in (self.practice, self.file):
            w.setVisible(not busy)
        want = [] if busy else [(port, name) for port, name, _ in boards]
        if want != self.boards:
            self.boards = want
            while self.choices.count():
                self.choices.takeAt(0).widget().deleteLater()
            for port, name in want:
                b = button(tr("Connect {name}", name=name) + (f"  ({port})" if len(want) > 1 else ""), "main", tip=port,
                           on=lambda p=port: self.win.connect_board(p))
                self.choices.addWidget(b)

