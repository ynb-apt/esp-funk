"""Operates the real window without a screen, with practice mode and simulated boards."""
import os
import shutil
from pathlib import PureWindowsPath

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from fake_esp32 import FakeEsp32
from helpers import DECT, read_wav, wait_for
from PySide6 import QtCore, QtTest, QtWidgets
from PySide6.QtCore import Qt

from esp_funk import app, bands, i18n, look, scene, spectrum
from esp_funk import window as ui
from esp_funk.engine import Frame


@pytest.fixture(scope="session")
def qt():
    QtCore.QStandardPaths.setTestModeEnabled(True)
    return app.create([])


@pytest.fixture
def make(qt, tmp_path, monkeypatch):
    boards, windows = [], []
    monkeypatch.setattr(ui, "list_ports", lambda: list(boards))

    def new():
        w = ui.Window(tmp_path / "recordings", tmp_path / "conf.json")
        w.menu_entry = tmp_path / "menu" / "esp-funk.desktop"
        w.volume.setValue(0)
        w.resize(1280, 800)
        w.show()
        windows.append(w)
        return w
    new.boards = boards
    yield new
    for w in windows:
        w.close()


@pytest.fixture
def until(qt):
    return lambda condition, timeout=8.0: wait_for(condition, timeout, 0.004, qt.processEvents)


@pytest.fixture
def demo(make, until):
    w = make()
    w.connect_demo()
    assert until(lambda: w.ready)
    return w


def key(w, k, mod=Qt.KeyboardModifier.NoModifier):
    QtTest.QTest.keyClick(w.centralWidget(), k, mod)


def visible_fields(w):
    return {n for n, f in w.strip.fields.items() if f.isVisible()}


# ---- Connecting ----------------------------------------------------------------------------
def test_start_page_offers_the_way_in(make, until):
    w = make()
    assert w.stack.currentWidget() is w.start and w.start.practice.isVisible() and not w.header.isVisible()
    assert not any(b.isEnabled() for b in w.tabs.values()) and "No board" in w.start.head.text()
    make.boards.append(("/dev/ttyACM9", "ESP32", "AA:BB"))
    w._poll()
    assert w.start.choices.count() == 1 and w.start.choices.itemAt(0).widget().text() == "Connect ESP32"
    w.show_view("wide")                                     # without a receiver: a hint instead of a crash
    assert w.toast.isVisible()
    w.start.practice.click()
    assert until(lambda: w.ready) and w.header.isVisible() and w.settings.view == "panorama"
    assert w.drawer.name == "signals" and w.pill.text().strip() == "Practice mode"


def test_board_without_firmware_gets_the_offer(make, until):
    m, s = pytest.importorskip("pty", reason="Windows has no pseudo terminals").openpty()
    w = make()
    make.boards.append((os.ttyname(s), "ESP32", "AA:BB"))
    w.connect_board(os.ttyname(s))
    assert until(lambda: "firmware" in w.error, 12)
    assert w.start.flash.isVisible() and w.start.error.isVisible()
    os.close(m), os.close(s)


@pytest.mark.parametrize("code", [0, 1])
def test_firmware_dialog(make, until, tmp_path, monkeypatch, code):
    """With a stand-in for the flash program: asks first, shows the progress, connects afterwards."""
    fake = tmp_path / "python"
    fake.write_text(f"#!/bin/sh\necho \"$@\" >> {tmp_path}/args\n"
                    f"printf 'Connecting\\rWriting 50 %%\\n'\nsleep 0.4\nexit {code}\n")
    fake.chmod(0o755)
    monkeypatch.setattr(ui, "SELF", [str(fake), "-m", "esp_funk"])
    f = FakeEsp32(chip="C3")
    make.boards.append((f.port, "ESP32", "AA:BB"))
    w = make()

    def answer(text):
        box = QtWidgets.QApplication.activeModalWidget()
        assert f.port in box.text()
        next(b for b in box.buttons() if b.text() == text).click()
    QtCore.QTimer.singleShot(50, lambda: answer("Cancel"))
    w.flash()
    assert not (tmp_path / "args").exists()
    QtCore.QTimer.singleShot(50, lambda: answer("Overwrite"))
    w.flash()
    assert until(lambda: "50 %" in w.flash_log) and not any(b.isEnabled() for b in w.tabs.values())
    if code:
        assert until(lambda: "did not work" in w.start.error.text()) and w.start.flash.isVisible()
    else:
        assert until(lambda: w.ready)
    assert (tmp_path / "args").read_text().split() == ["-m", "esp_funk", "flash", "--port", f.port, "--yes", "--language", "en"]
    w.leave()
    f.close()


def test_board_is_remembered_and_comes_back(make, until):
    """Pulling the cable and plugging it in again: the app reconnects by itself."""
    f = FakeEsp32(chip="C3", world=True)
    make.boards.append((f.port, "ESP32", "AA:BB"))
    w = make()
    assert not w.engine                                     # unknown board: do not open it without asking
    w.connect_board(f.port)
    assert until(lambda: w.ready) and w.store.get("board", "") == "AA:BB"
    w.change(ppm=3.5)
    assert w.tunable and not w.source.can_listen and "ESP32-C3" in w.device_text()
    f.close()
    make.boards.clear()
    assert until(lambda: not w.ready) and "cable" in w.start.error.text() and w.stack.currentWidget() is w.start
    w._poll()
    f = FakeEsp32(chip="C3")
    make.boards.append((f.port, "ESP32", "AA:BB"))
    w._poll()
    assert until(lambda: w.ready) and w.settings.ppm == 3.5
    w.leave()
    f.close()


# ---- Navigation ----------------------------------------------------------------------------
def test_unfinished_panorama_does_not_take_noise_for_signals(qt):
    rng, n = np.random.default_rng(1), 12_160
    for done in (0.1, 0.3, 0.6, 1.0):
        hold = 10 * np.log10(rng.exponential(size=(9, n)).max(0))   # what nine looks at pure noise leave behind
        hold[500:620] += 20                                 # 9 MHz wide, from 1889 MHz
        hold[int(done * n):] = 0                            # not yet looked at
        v = spectrum.SpectrumView()
        v.add(Frame(2_325e6, 950e6, hold * 0, hold, 0.03, 9, hold, hold * 0 + 0.5, done, 0))
        assert [round(s.center / 1e6) for s in v.signals()] == [1894], done


def test_switched_off_button_does_not_glow(make):
    w = make()
    w.drawer.open("signals")
    go = w.drawer.pages["signals"].go
    assert go.isVisible() and not go.isEnabled()
    assert go.grab().toImage().pixelColor(8, go.height() // 2).name() != look.AMBER


def test_from_panorama_to_a_signal(demo, until):
    w = demo
    assert until(lambda: any("DECT" in s.name for s in w.found) and len(w.found) > 4, 12)
    rows = w.drawer.pages["signals"].list
    assert rows.count() == len(w.found) and not w.rec_audio.isEnabled()
    assert visible_fields(w) == {"span", "gain", "show", "again"}
    dect = next(s for s in w.found if "DECT" in s.name)
    w.spectrum.clicked.emit(dect.at + 1.5e6)                # clicked slightly beside it
    assert w.settings.view == "wide" and w.settings.tune == pytest.approx(DECT)
    assert w.settings.wide_rate == 16_000_000 and w.settings.channel == 1.2e6
    assert until(lambda: w.spectrum.data and w.spectrum.data[1] - w.spectrum.data[0] == 16e6)
    assert w.spectrum.lo < DECT < w.spectrum.hi and "DECT" in w.about.full or "Practice transmitter" in w.about.full
    assert until(lambda: w.meter.value and w.meter.value > 20)
    w.hop(1)                                                # on to the next entry of the list
    assert w.settings.tune > 2_100e6 and until(lambda: w.spectrum.data[0] < w.settings.tune < w.spectrum.data[1])
    w.hop(-1)
    assert w.settings.tune == pytest.approx(DECT, abs=1e5)


def test_wheel_zooms_around_the_pointer_and_drag_moves_on(demo, until):
    w, v = demo, demo.spectrum
    w.show_view("wide", tune=2_437e6)
    assert until(lambda: v.data and v.data[1] - v.data[0] == 80e6)
    x, before = 2_426e6, v.data
    share = (x - v.lo) / (v.hi - v.lo)
    for _ in range(8):
        v.wheel(x, 120, Qt.KeyboardModifier.NoModifier)
    assert (x - v.lo) / (v.hi - v.lo) == pytest.approx(share, abs=1e-6)
    lo, hi = v.lo, v.hi
    assert until(lambda: v.data != before) and w.settings.wide_rate < 80_000_000   # the board now looks more closely
    assert (v.lo, v.hi) == (lo, hi) and v.data[0] <= lo + 1e5 and hi <= v.data[1] + 1e5
    v.drag(35e6)
    assert until(lambda: v.data[0] <= v.lo + 1e5 and v.hi <= v.data[1] + 1e5 and v.lo == lo + 35e6)
    assert v.data[0] < w.settings.tune < v.data[1]          # the chosen frequency stays in view
    for _ in range(30):
        v.wheel(x, -120, Qt.KeyboardModifier.NoModifier)
    assert until(lambda: w.settings.wide_rate == 80_000_000 and v.hi - v.lo <= 80e6 + 1)


def test_dial_by_wheel_click_and_typing(demo, until):
    w = demo
    w.show_view("wide", tune=2_437e6)
    d = w.dial
    x, width, *_ = next(c for c in d.cells if c[3] == 1e7)  # tens digit in MHz
    QtTest.QTest.mouseClick(d, Qt.MouseButton.LeftButton, pos=QtCore.QPoint(int(x + width / 2), 10))
    assert w.settings.tune == 2_447e6
    QtTest.QTest.mouseClick(d, Qt.MouseButton.LeftButton, pos=QtCore.QPoint(int(x + width / 2), 50))
    assert w.settings.tune == 2_437e6
    key(w, Qt.Key.Key_F)
    assert d.edit.isVisible()
    d.edit.setText("1883,52")
    QtTest.QTest.keyClick(d.edit, Qt.Key.Key_Return)
    assert w.settings.tune == pytest.approx(1_883.52e6) and not d.edit.isVisible()
    assert until(lambda: w.spectrum.data and w.spectrum.data[0] < 1_883.52e6 < w.spectrum.data[1])
    for wrong, words in (("abc", "did not understand"), ("100", "covers")):
        d.enter()
        d.edit.setText(wrong)
        QtTest.QTest.keyClick(d.edit, Qt.Key.Key_Return)
        assert words in w.toast.text.text() and w.settings.tune == pytest.approx(1_883.52e6)


def test_keys(demo, until):
    w = demo
    for k, view in ((Qt.Key.Key_2, "wide"), (Qt.Key.Key_4, "pulse"), (Qt.Key.Key_3, "listen"), (Qt.Key.Key_1, "panorama")):
        key(w, k)
        assert w.settings.view == view and w.tabs[view].isChecked()
    w.show_view("wide", tune=2_437e6)
    key(w, Qt.Key.Key_Right)
    assert w.settings.tune == 2_438e6
    key(w, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert w.settings.tune == 2_428e6
    key(w, Qt.Key.Key_Space)
    assert w.spectrum.frozen and w.strip.pause.isChecked()
    key(w, Qt.Key.Key_Space)
    key(w, Qt.Key.Key_H)
    assert not w.spectrum.frozen and w.spectrum.show_hold
    key(w, Qt.Key.Key_T)
    assert w.muted
    w.drawer.open("help")
    key(w, Qt.Key.Key_Escape)
    assert w.drawer.name is None


def test_band_strip_and_tips(demo, until):
    w = demo
    w.spectrum.strip.band.emit(1_880e6, 1_900e6)
    assert w.settings.view == "wide" and 1_880e6 < w.settings.tune < 1_900e6 and w.settings.wide_rate == 40_000_000
    for tip in bands.tips():
        for _, f in tip.targets:
            w.open_tip(tip, f * 1e6)
            assert w.settings.tune == f * 1e6 and w.settings.view == tip.view
    w.set_span((2_390e6, 2_490e6))
    assert until(lambda: w.spectrum.data and w.spectrum.data[1] - w.spectrum.data[0] == pytest.approx(100e6, rel=0.02))
    w.set_span(None)
    assert w.settings.span == w.source.range


# ---- Listening -----------------------------------------------------------------------------
def test_listening_controls(demo, until):
    w = demo
    w.open_station(scene.stations()[0])
    assert until(lambda: w.spectrum.data and w.spectrum.data[1] - w.spectrum.data[0] == 250_000)
    assert w.dial.fine and {"mode", "filter", "squelch", "iq"} <= visible_fields(w)
    a, b = w.spectrum.region.getRegion()
    assert b - a == pytest.approx(0.0125, rel=1e-3)
    w.spectrum.region.setRegion((a - 0.002, b))             # drag the edge: the filter gets wider
    w.spectrum.region.sigRegionChangeFinished.emit(w.spectrum.region)
    assert w.settings.bandwidth == pytest.approx(16_500, abs=20) and w.settings.tune == scene.stations()[0][0]
    w.strip.filter.setValue(0)
    assert w.settings.bandwidth == 5_000
    w.strip.squelch.setValue(12)
    assert w.settings.squelch == 12 and w.strip.squelch_text.text() == "12 dB"
    w.strip.mode.picked.emit("USB")
    a, b = w.spectrum.region.getRegion()
    assert a * 1e6 == pytest.approx(w.settings.tune, abs=1) and w.settings.bandwidth == 2_700
    w.spectrum.clicked.emit(2_400_089_940.0)
    assert w.settings.tune == 2_400_089_900                 # rounded to 100 Hz
    w.strip.auto.click()
    assert w.settings.gain is not None and w.strip.gain.isVisible()
    w.strip.auto.click()
    assert w.settings.gain is None and not w.strip.gain.isVisible()


def test_morse_line(demo, until):
    w = demo
    w.open_station(next(s for s in scene.stations() if s[1] == "CW"))
    assert w.morse.isVisible() and until(lambda: "CQ" in w.morse.show_.text(), 16)
    w.morse.clear()
    assert not w.morse.text


def test_c3_hides_what_it_cannot_do(make, until):
    f = FakeEsp32(chip="C3", world=True)
    w = make()
    w.connect_board(f.port)
    assert until(lambda: w.ready)
    w.show_view("listen", tune=DECT)
    assert visible_fields(w) == {"gate", "gain", "morse", "show"} and not w.dial.fine
    assert until(lambda: w.meter.value and w.meter.value > 20)
    w.show_view("pulse", tune=DECT)
    assert w.stack.currentWidget() is w.pulses
    assert until(lambda: "10.000" in w.pulses.period.value.text() and len(w.pulses.slots) == 24 and w.pulses.heard, 25)
    w.leave()
    f.close()


# ---- Recording, playing, bookmarks ---------------------------------------------------------
def test_record_play_and_undo_delete(demo, until, tmp_path, monkeypatch):
    w, trash = demo, tmp_path / "trash" / "files"
    trash.mkdir(parents=True)
    monkeypatch.setattr(QtCore.QFile, "moveToTrash", lambda p: (True, shutil.move(p, trash)))
    w.open_station(scene.stations()[1])
    assert until(lambda: w.meter.value and w.meter.value > 20)
    w.rec_audio.click(), w.strip.rec_iq.click()
    assert until(lambda: w.engine.recorders["iq"].seconds > 1.2 and w.rec_audio.text() == "0:01")
    w.tune(w.settings.tune + 5e6)                           # while I/Q is being recorded, the receiver stays where it is
    assert abs(w.settings.tune - w.engine.center) <= 0.48 * 250_000
    w.rec_audio.click(), w.strip.rec_iq.click()
    page = w.drawer.pages["recordings"]
    w.drawer.open("recordings")
    assert len(page.rows) == 2 and w.rec_audio.text() == "Record"
    audio, iq = (next((tmp_path / "recordings").glob(f"*_{t}.wav")) for t in ("AM", "IQ"))
    assert np.abs(read_wav(audio)).max() > 0.1
    if w.pipe:
        w.play(audio, "audio")
        assert until(lambda: w.playback and w.playback.position > 0.1, 3) and until(lambda: not w.playback, 5)
    w.trash(audio)
    assert not audio.exists() and len(page.rows) == 1
    w.toast.act.click()                                     # undo
    assert audio.exists() and len(page.rows) == 2

    before = w.settings
    w.play(iq, "iq")
    assert until(lambda: w.ready) and not w.tunable and w.file_bar.isVisible()
    assert [n for n, b in w.tabs.items() if b.isEnabled()] == ["listen"] and "gain" not in visible_fields(w)
    key(w, Qt.Key.Key_Space)
    assert w.source.paused
    w.show_view("panorama")                                 # impossible with a file
    assert w.settings.view == "listen"
    w.leave()
    assert w.settings == before


def test_empty_recording_is_not_kept(demo, until, tmp_path):
    w = demo
    w.show_view("wide", tune=2_300e6)
    w.change(skip=True)
    assert until(lambda: w.spectrum.data)
    w.rec_audio.click()
    until(lambda: False, 0.3)
    w.rec_audio.click()
    assert not list((tmp_path / "recordings").glob("*.wav")) and "nothing to hear" in w.toast.text.text()


def test_bookmarks_survive_a_restart(demo, make, until, monkeypatch):
    w = demo
    w.show_view("wide", tune=1_883.52e6)
    key(w, Qt.Key.Key_M)
    assert w.star.isChecked() and w.bookmarks[0]["name"] == "DECT channel 8" and w.spectrum.strip.flags
    monkeypatch.setattr(QtWidgets.QInputDialog, "getText", lambda *a, **k: ("My phone", True))
    w.rename_bookmark(w.bookmarks[0])
    w.drawer.open("bookmarks")
    w.delete_bookmark(w.bookmarks[0])
    assert not w.bookmarks and not w.star.isChecked()
    w.toast.act.click()
    w.set_palette("Ice"), w.set_display(speed="slow")
    w.close()
    w = make()
    assert [m["name"] for m in w.bookmarks] == ["My phone"] and w.settings.tune == 1_883.52e6
    assert w.spectrum.palette_name == "Ice" and w.spectrum.speed == "slow"
    w.connect_demo()
    assert until(lambda: w.ready) and w.settings.view == "wide"
    w.tune(2_437e6)
    w.open_bookmark(w.bookmarks[0])
    assert w.settings.tune == 1_883.52e6


def test_broken_settings_do_not_break_the_start(make, tmp_path, until):
    (tmp_path / "conf.json").write_text('{"settings": {"view": "nonsense", "tune": "x", "mode": 5, "gain": 3.5, "gate": 1e9,'
                                        '"bandwidth": 1}, "bookmarks": [{"hz": 1}, 7], "speed": "never", "window": "%%%"}')
    w = make()
    assert w.settings.view == "panorama" and w.settings.gain is None and w.settings.gate == 30 and not w.bookmarks
    w.connect_demo()
    assert until(lambda: w.ready)


def test_picture_table_and_menu_entry(demo, until, tmp_path):
    w = demo
    w.show_view("wide", tune=2_437e6)
    assert until(lambda: w.spectrum.average is not None)
    w.save_picture(), w.save_table()
    folder = tmp_path / "recordings"
    assert next(folder.glob("*.png")).stat().st_size > 10_000
    lines = next(folder.glob("*.csv")).read_text("utf-8-sig").splitlines()
    assert lines[0].startswith("Frequency (MHz),") and len(lines) == 1025 and "," in lines[1]
    if not w.start_command:                                 # on Windows and macOS the installer does that
        return
    w.set_menu_entry(True)
    assert "start.sh" in w.menu_entry.read_text("utf-8") and next(tmp_path.glob("icons/**/esp-funk.svg")).stat().st_size
    w.set_menu_entry(False)
    assert not w.menu_entry.exists()


@pytest.fixture(params=["en", "de"])
def language(request):
    i18n.use(request.param)
    yield request.param
    i18n.use("en")


def test_every_page_fits_its_width(language, make, until):
    """No text may run out of the drawer on the right, in any language."""
    w = make()
    w.connect_demo()
    assert until(lambda: w.ready)
    w.folder = PureWindowsPath("C:\\Users\\somebody\\Documents\\a folder with a rather long name" + "e" * 60 + "\\ESP-Funk")
    for name, page in w.drawer.pages.items():
        w.drawer.open(name)
        until(lambda: False, 0.05)
        for area in page.findChildren(QtWidgets.QScrollArea):
            assert area.widget().width() <= area.viewport().width(), name
    w.drawer.open(None)
    for view in w.tabs:
        w.show_view(view)
        w.drawer.open(None)
        until(lambda: False, 0.05)
        assert w.minimumSizeHint().width() <= 900, view
        w.drawer.open("signals")                            # fits on a small laptop, too
        assert w.minimumSizeHint().width() <= 1200, view


def test_language_and_band_plan_take_effect_at_once(qt, until, tmp_path, monkeypatch):
    """A new window takes over, along with receiver, settings and bookmarks."""
    windows, config = [], tmp_path / "conf.json"
    monkeypatch.setattr(ui, "list_ports", list)
    monkeypatch.setattr(app, "Window", lambda *a: windows.append(ui.Window(*a)) or windows[-1])
    config.write_text('{"language": "en", "region": "eu"}')
    try:
        w = app.open_window(tmp_path, config)
        w.volume.setValue(0)
        w.connect_demo()
        assert until(lambda: w.ready) and w.tabs["listen"].text() == "Listen"
        w.show_view("wide", tune=1_925e6)
        assert "Mobile band 1" in w.about.full
        w.add_bookmark()
        w.drawer.open("settings")
        page = w.drawer.pages["settings"]
        page.language.setCurrentIndex(page.language.findText("Deutsch"))
        assert until(lambda: len(windows) == 2 and windows[1].ready)
        w = windows[1]
        assert w.tabs["listen"].text() == "Hören" and w.practising and w.settings.tune == 1_925e6 and len(w.bookmarks) == 1
        page = w.drawer.pages["settings"]
        assert page.isVisible() and page.language.currentText() == "Deutsch"
        page.region.setCurrentIndex(page.region.findData("na"))
        assert until(lambda: len(windows) == 3 and windows[2].ready)
        assert "DECT 6.0" in windows[2].about.full
    finally:
        i18n.use("en"), bands.use("eu")
        windows[-1].close()
