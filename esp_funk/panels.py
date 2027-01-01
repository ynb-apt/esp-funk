"""Pages of the drawer on the right: signals, discover, bookmarks, recordings, settings, help."""
import re
from pathlib import Path

from PySide6 import QtCore, QtMultimedia, QtWidgets
from PySide6.QtCore import Qt

from . import bands, i18n, look, scene
from .i18n import N_, moment, tr
from .look import FAINT, clock, mhz, num, width_text
from .recorder import describe_file
from .widgets import RowButton, Segments, SignalList, Switch, Wrap, button, label, line, row

VIEW_NAMES = {"panorama": N_("Panorama"), "wide": N_("Spectrum"), "listen": N_("Listen"), "pulse": N_("Pulses")}


class Page(QtWidgets.QWidget):
    """Scrollable page with a fixed margin."""

    title = ""

    def __init__(self, window):
        super().__init__()
        self.win = window
        inner = QtWidgets.QWidget()
        self.box = QtWidgets.QVBoxLayout(inner)
        self.box.setContentsMargins(16, 4, 16, 16)
        self.box.setSpacing(10)
        scroll = QtWidgets.QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.build()

    def build(self):
        pass

    def refresh(self):
        """Called when the page opens and when something changes."""

    def empty(self, box):
        while box.count():
            item = box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()


class SignalsPage(QtWidgets.QWidget):
    title = N_("Signals found")

    def __init__(self, window):
        super().__init__()
        self.win = window
        self.hint = label("", "soft", wrap=True)
        self.go = button(tr("Start panorama"), "main", on=lambda: window.show_view("panorama"))
        self.list = SignalList()
        self.list.picked.connect(window.open_signal)
        self.foot = label(tr("A click shows the signal up close. Interference made by the board itself is hidden."),
                          "caption", wrap=True)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(8, 4, 4, 14)
        pad = QtWidgets.QVBoxLayout()
        pad.setContentsMargins(8, 0, 12, 0)
        pad.addWidget(self.hint)
        pad.addWidget(self.go)
        box.addLayout(pad)
        box.addWidget(self.list, 1)
        foot = QtWidgets.QVBoxLayout()
        foot.setContentsMargins(8, 0, 12, 0)
        foot.addWidget(self.foot)
        box.addLayout(foot)
        self.refresh()

    def refresh(self):
        signals, scanning = self.win.found, self.win.settings.view == "panorama" and self.win.ready
        self.list.setVisible(bool(signals))
        self.foot.setVisible(bool(signals))
        self.go.setVisible(not signals and not scanning)
        self.go.setEnabled(self.win.ready and self.win.tunable)
        self.hint.setVisible(not signals)
        self.hint.setText(tr("Searching. Rare signals only show up after a few sweeps.") if scanning else
                          tr("The panorama searches the whole receiving range and lists here what it finds."))
        self.list.show_rows([self.describe(s) for s in signals])

    @staticmethod
    def describe(s):
        often = "" if s.busy is None else " · " + next(text for limit, text in (
            (0.35, tr("constantly")), (0.08, tr("often")), (0.012, tr("now and then")), (-1, tr("rarely"))) if s.busy > limit)
        return {"title": s.name, "right": f"{num(s.at / 1e6, 1)} MHz",
                "sub": tr("{width} wide", width=width_text(s.high - s.low)) + often,
                "level": min(1.0, s.peak / 45), "value": s}


class DiscoverPage(Page):
    title = N_("Discover")

    def build(self):
        self.practice = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(self.practice)
        box.setContentsMargins(0, 0, 0, 10)
        head = label(tr("Artificial transmitters in practice mode"), wrap=True)
        head.setStyleSheet("font-weight: 600; font-size: 15px;")
        box.addWidget(head)
        for station in scene.stations():
            hz, kind, name = station
            box.addWidget(RowButton(tr(name), f"{mhz(hz)}{'' if kind == 'BURST' else ', ' + kind}",
                                    on=lambda s=station: self.win.open_station(s)))
        box.addWidget(line())
        self.box.addWidget(self.practice)
        self.box.addWidget(label(tr("What there is between 1.85 and 2.8 GHz, and how to find it."), "soft", wrap=True))
        for tip in bands.tips():
            self.box.addSpacing(6)
            head = label(tip.title, wrap=True)
            head.setStyleSheet("font-weight: 600; font-size: 15px;")
            self.box.addWidget(head)
            self.box.addWidget(label(tip.text, "soft", wrap=True))
            chips = [button(name, "chip", on=lambda f=f, t=tip: self.win.open_tip(t, f * 1e6)) for name, f in tip.targets]
            self.box.addWidget(Wrap(*chips))
        self.box.addStretch(1)


    def refresh(self):
        self.practice.setVisible(self.win.practising)


class BookmarksPage(Page):
    title = N_("Bookmarks")

    def build(self):
        self.add = button(tr("Bookmark this frequency"), icon_name="bookmarks", tip=tr("Key M"), on=self.win.add_bookmark)
        self.box.addWidget(self.add)
        self.hint = label(tr("Nothing here yet. Bookmark a frequency, and it appears here and as a flag above "
                             "the spectrum."), "soft", wrap=True)
        self.box.addWidget(self.hint)
        self.items = QtWidgets.QVBoxLayout()
        self.items.setSpacing(2)
        self.box.addLayout(self.items)
        self.box.addStretch(1)

    def refresh(self):
        self.empty(self.items)
        marks = self.win.bookmarks
        self.hint.setVisible(not marks)
        for m in sorted(marks, key=lambda m: m["hz"]):
            sub = f"{mhz(m['hz'])} · {tr(VIEW_NAMES[m['view']])}" + (f", {m['mode']}" if m["view"] == "listen" else "")
            self.items.addWidget(RowButton(m["name"], sub, actions=(
                button(kind="flat", icon_name="pen", tip=tr("Rename"), on=lambda m=m: self.win.rename_bookmark(m)),
                button(kind="flat", icon_name="trash", tip=tr("Delete"), on=lambda m=m: self.win.delete_bookmark(m))),
                on=lambda m=m: self.win.open_bookmark(m)))


class RecordingsPage(Page):
    title = N_("Recordings")

    def build(self):
        self.box.addLayout(row(
            button(tr("Open folder"), icon_name="recordings", on=self.win.open_folder),
            button(tr("I/Q file …"), on=self.win.pick_file,
                   tip=tr("Open a recorded radio signal and demodulate it again")), None))
        self.hint = label(tr("No recordings yet. The red dot at the top right starts one."), "soft", wrap=True)
        self.box.addWidget(self.hint)
        self.items = QtWidgets.QVBoxLayout()
        self.items.setSpacing(2)
        self.box.addLayout(self.items)
        self.box.addStretch(1)
        self.rows = {}

    def refresh(self):
        self.empty(self.items)
        self.rows = {}
        try:
            files = sorted(Path(self.win.folder).glob("ESP-Funk_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            files = []
        busy = {str(p) for p in self.win.recording.values()}
        for path in files[:60]:
            info = describe_file(path) if str(path) not in busy else None
            if not info:
                continue
            kind, hz, mode, seconds = info
            when = moment(path.stat().st_mtime)
            play = button(kind="flat", icon_name="play", tip=tr("Play") if kind == "audio" else tr("Open as receiver"),
                          on=lambda p=path, k=kind: self.win.play(p, k))
            what = tr("Radio signal (I/Q)") if kind == "iq" else mode
            r = RowButton(f"{mhz(hz)} · {what}", f"{when} · {clock(seconds)}", play, (
                button(kind="flat", icon_name="trash", tip=tr("Move to trash"),
                       on=lambda p=path: self.win.trash(p)),), on=lambda p=path, k=kind: self.win.play(p, k))
            r.info = (when, seconds)
            self.rows[str(path)] = (r, play)
            self.items.addWidget(r)
        self.hint.setVisible(not self.rows)

    def progress(self, playback):
        """Shows the running playback in its row."""
        for path, (r, play) in self.rows.items():
            on = playback is not None and str(playback.path) == path
            when, seconds = r.info
            text = tr("{now} of {all}", now=clock(playback.position), all=clock(seconds)) if on else f"{when} · {clock(seconds)}"
            if r.sub.full != text:
                r.sub.setText(text)
            if play.property("on") != on:
                play.setProperty("on", on)
                play.setIcon(look.icon("pause" if on else "play"))
                play.setToolTip(tr("Stop") if on else tr("Play"))


class SettingsPage(Page):
    title = N_("Settings")

    def build(self):
        w = self.win
        store = w.store
        self.group(tr("General"))
        self.language = self.choice([(tr("System default"), ""), *((name, code) for code, name in i18n.NAMES.items())],
                                    store.get("language", ""), w.set_language)
        self.item(tr("Language"), self.language)
        self.region = self.choice([(tr(r.name), key) for key, r in bands.REGIONS.items()], bands.region, w.set_region)
        self.item(tr("Band plan"), self.region, tr(
            "Decides what the frequencies are called and where DECT phones are. Most of Africa, Asia and Oceania is closer "
            "to Europe here."))
        self.auto = Switch(lambda on: store.set(auto=on), store.get("auto", True))
        self.item(tr("Connect at start"), self.auto, tr("Connects to the board used last as soon as it is plugged in."))
        self.menu = Switch(w.set_menu_entry)
        if w.start_command:
            self.item(tr("In the start menu"), self.menu, tr("Adds ESP-Funk to the start menu."))

        self.palettes = self.choice([(tr(name), name) for name in look.PALETTES], store.get("palette", "Ember"), w.set_palette)
        self.speed = Segments([(tr("Fast"), "fast"), (tr("Normal"), "normal"), (tr("Slow"), "slow")],
                              lambda v: w.set_display(speed=v))
        self.smooth = Segments([(tr("Off"), "off"), (tr("Normal"), "normal"), (tr("Strong"), "strong")],
                               lambda v: w.set_display(smooth=v))
        self.boost = QtWidgets.QSlider(Qt.Orientation.Horizontal, minimum=-12, maximum=12, value=store.get("boost", 0))
        self.boost.valueChanged.connect(lambda v: w.set_display(boost=v))
        self.group(tr("Display"))
        self.item(tr("Waterfall colors"), self.palettes)
        self.item(tr("Speed"), self.speed)
        self.item(tr("Smooth curve"), self.smooth, tr("Averages the curve over time. Calmer, but slower to react."))
        self.item(tr("Brightness"), self.boost, tr("Brighter reveals weak signals, but also more noise."))

        self.group(tr("Sound"))
        self.audio = QtWidgets.QComboBox()
        self.audio.currentIndexChanged.connect(lambda: w.set_audio_device(self.audio.currentData()))
        self.item(tr("Output"), self.audio)
        self.agc = Segments([(tr("Fast"), "fast"), (tr("Normal"), "normal"), (tr("Slow"), "slow")],
                            lambda v: w.change(agc=v))
        self.item(tr("Even out volume"), self.agc, tr("How quickly quiet passages get louder again."))
        self.denoise = Switch(lambda on: w.change(denoise=on))
        self.item(tr("Reduce noise"), self.denoise, tr("Dampens steady noise while demodulating."))
        self.blank = Switch(lambda on: w.change(blank=on))
        self.item(tr("Remove clicks"), self.blank, tr("Cuts out short bursts of interference before you hear them."))

        self.group(tr("Recording"))
        self.skip = Switch(lambda on: w.change(skip=on))
        self.item(tr("Skip silence"), self.skip, tr("Records only while there is really something to hear."))
        self.folder = label("", "caption", wrap=True)
        self.box.addLayout(row(label(tr("Folder")), None, button(tr("Change …"), on=self._folder)))
        self.box.addWidget(self.folder)

        self.group(tr("Receiver"))
        self.ppm = QtWidgets.QDoubleSpinBox(minimum=-100, maximum=100, decimals=1, singleStep=0.5, suffix=" ppm")
        self.ppm.setKeyboardTracking(False)
        self.ppm.valueChanged.connect(lambda v: w.change(ppm=v))
        self.item(tr("Correct frequency"), self.ppm, tr("Makes up for the error of the crystal. 1 ppm is 2 kHz at 2 GHz.\n"
                                                             "If a known station appears too far to the right, enter a "
                                                             "negative value."))
        self.box.addLayout(row(label(tr("Firmware")), None, button(tr("Install …"), on=w.flash)))
        self.device = label("", "caption", wrap=True)
        self.box.addWidget(self.device)
        self.box.addStretch(1)

    def choice(self, options, value, on):
        box = QtWidgets.QComboBox()
        for text, data in options:
            box.addItem(text, data)
        box.setCurrentIndex(max(0, box.findData(value)))
        box.currentIndexChanged.connect(lambda: on(box.currentData()))
        return box

    def group(self, text):
        if self.box.count():
            self.box.addSpacing(8)
            self.box.addWidget(line())
        head = label(text)
        head.setStyleSheet(f"color: {FAINT}; font-size: 13px;")
        self.box.addWidget(head)

    def item(self, text, widget, tip=""):
        name = label(text, wrap=True)
        name.setToolTip(tip)
        widget.setToolTip(tip)
        widget.setAccessibleName(text)
        if isinstance(widget, Segments):
            self.box.addWidget(name)
            self.box.addWidget(widget)
            return
        if isinstance(widget, (QtWidgets.QSlider, QtWidgets.QComboBox, QtWidgets.QDoubleSpinBox)):
            widget.setFixedWidth(150)
        both = row(name, widget)
        both.setStretch(0, 1)
        self.box.addLayout(both)

    def _folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, tr("Folder for recordings"), str(self.win.folder))
        if path:
            self.win.set_folder(path)
            self.refresh()

    def refresh(self):
        s, w = self.win.settings, self.win
        self.speed.select(w.spectrum.speed)
        self.smooth.select(w.spectrum.smooth)
        self.agc.select(s.agc)
        for switch, value in ((self.denoise, s.denoise), (self.blank, s.blank), (self.skip, s.skip),
                              (self.menu, w.menu_entry.exists())):
            switch.blockSignals(True)
            switch.setChecked(value)
            switch.blockSignals(False)
            switch.update()
        self.ppm.blockSignals(True)
        self.ppm.setValue(s.ppm)
        self.ppm.blockSignals(False)
        self.folder.setText(re.sub(r"[/\\]|[^/\\]{20}", "\\g<0>\u200b", str(w.folder)))     # may wrap here
        self.audio.blockSignals(True)
        self.audio.clear()
        self.audio.addItem(tr("System default"), "")
        for d in QtMultimedia.QMediaDevices.audioOutputs():
            self.audio.addItem(d.description(), d.id().data().decode("utf-8", "replace"))
        self.audio.setCurrentIndex(max(0, self.audio.findData(w.audio_id)))
        self.audio.blockSignals(False)
        self.device.setText(w.device_text())


KEYS = [(N_("1 to 4"), N_("switch the view")), ("F", N_("type a frequency")), ("← →", N_("one step further")),
        (N_("Shift ← →"), N_("ten steps further")), (N_(", and ."), N_("to the previous or next signal")),
        ("+ − 0", N_("zoom, whole picture")), (N_("Space bar"), N_("freeze the picture")), ("H", N_("hold peaks")),
        ("R", N_("record audio")), ("M", N_("bookmark the frequency")), ("S", N_("save a picture")),
        ("T", N_("sound off and on")), ("F11", N_("full screen")), ("Esc", N_("close the drawer"))]


class HelpPage(Page):
    title = N_("Help")

    def build(self):
        def part(head, *texts):
            h = label(head)
            h.setStyleSheet("font-weight: 600; font-size: 15px;")
            self.box.addWidget(h)
            for t in texts:
                self.box.addWidget(label(t, "soft", wrap=True))
            self.box.addSpacing(6)

        part(tr("Getting started"),
             tr("1. <b>Panorama</b> searches everything and lists what it finds on the right. Click a signal."),
             tr("2. <b>Spectrum</b> shows it up close. The wheel zooms, dragging pans, a click picks the frequency."),
             tr("3. <b>Listen</b> turns it into sound."),
             tr("4. <b>Pulses</b> measures rhythm and length of short transmissions and reads the identities they carry."))
        part(tr("The picture"),
             tr("At the top the strength right now, below it the waterfall: the newest row is at the top, and brighter "
                "means stronger. Black is noise."),
             tr("A vertical stripe transmits all the time. Short dashes are pulses or data packets. That is not Morse "
                "code: Morse would be a single, very thin line that goes on and off for seconds."))
        part(tr("What the ESP32 can hear"),
             tr("An ESP32-S3 on its native USB port delivers a gapless signal, and that is enough for speech. All the "
                "others, such as the ESP32-C3, take many hundred short looks per second. That is enough for humming, "
                "ticking and rattling up to about 700 Hz, but not for speech."),
             tr("FM radio, aircraft radio and walkie-talkies use much lower frequencies. They need a different "
                "receiver, such as an RTL-SDR stick."))
        part(tr("What is allowed"),
             tr("You may listen to what is meant for you or for everyone, such as amateur radio. In most countries you "
                "must not deliberately intercept other people's messages or pass them on. Looking at spectra, hearing "
                "digital hum and reading openly announced identities reveals no messages."))
        h = label(tr("Keys"))
        h.setStyleSheet("font-weight: 600; font-size: 15px;")
        self.box.addWidget(h)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setColumnStretch(1, 1)
        for i, (key, text) in enumerate(KEYS):
            grid.addWidget(label(tr(key)), i, 0)
            grid.addWidget(label(tr(text), "soft", wrap=True), i, 1)
        self.box.addLayout(grid)
        self.box.addStretch(1)


PAGES = {"signals": SignalsPage, "discover": DiscoverPage, "bookmarks": BookmarksPage, "recordings": RecordingsPage,
         "settings": SettingsPage, "help": HelpPage}


class Drawer(QtWidgets.QWidget):
    """Drawer on the right. At most one page is open at any time."""

    changed = QtCore.Signal(object)

    def __init__(self, window):
        super().__init__()
        self.setFixedWidth(340)
        self.head = label("", "title")
        self.stack = QtWidgets.QStackedWidget()
        self.pages = {name: page(window) for name, page in PAGES.items()}
        for p in self.pages.values():
            self.stack.addWidget(p)
        inner = QtWidgets.QVBoxLayout()
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(4)
        inner.addLayout(row(self.head, None, button(kind="flat", icon_name="close", tip=tr("Close the drawer (Esc)"),
                                                   on=lambda: self.open(None)), margins=(16, 8, 8, 0)))
        inner.addWidget(self.stack, 1)
        box = QtWidgets.QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(line(True))
        box.addLayout(inner)
        self.name = None
        self.hide()

    def open(self, name):
        self.name = name
        self.setVisible(name is not None)
        if name:
            page = self.pages[name]
            self.head.setText(tr(page.title))
            self.stack.setCurrentWidget(page)
            page.refresh()
        self.changed.emit(name)

    def refresh(self, *names):
        if self.name in names:
            self.pages[self.name].refresh()
