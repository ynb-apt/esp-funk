"""Operates the window with a real board and measures what comes out.

    python tests/board_check.py PORT FOLDER [part ...]      parts: panorama live pulse wide
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from helpers import line, read_wav, wait_for  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from esp_funk import window as ui  # noqa: E402
from esp_funk.app import style  # noqa: E402

port, out, parts = sys.argv[1], Path(sys.argv[2]), sys.argv[3:] or ["panorama", "live", "pulse", "wide"]
QtCore.QStandardPaths.setTestModeEnabled(True)
qt = QtWidgets.QApplication([])
style(qt)
tmp = Path(tempfile.mkdtemp())
w = ui.Window(tmp / "recordings", tmp / "conf.json")
w.volume.setValue(0)
w.store.set(hints=["panorama", "wide", "live"])
w.resize(1280, 800)
w.show()


def until(condition, timeout):
    return wait_for(condition, timeout, 0.003, qt.processEvents)


def run(seconds):
    until(lambda: False, seconds)


def shot(name):
    w.grab().save(str(out / f"board-{name}.png"))


w.connect_board(port)
if not until(lambda: w.ready, 12):
    sys.exit(f"not connected: {w.error}")
print(w.device_text(), flush=True)

dect = None
if "panorama" in parts:
    w.show_view("panorama")
    start, early = time.monotonic(), {}

    def scan():
        early.update({(s.name, round(s.at / 1e6)): (time.monotonic() - start, s) for s in w.found})
        return w.strip.sweep.text().startswith("12 ")
    until(scan, 20)
    print(f"panorama: 12 sweeps in {time.monotonic() - start:.1f} s")
    gone = [(t, s) for t, s in early.values() if not any(s.low - 2e6 < x.high and x.low - 2e6 < s.high for x in w.found)]
    print("   listed on the way, but not at the end:", ", ".join(
        f"{s.name} at {s.at / 1e6:.1f} MHz (until {t:.1f} s, {s.peak:.0f} dB)" for t, s in gone) or "nothing")
    for s in w.found:
        print(f"   {s.at / 1e6:8.1f} MHz  {s.peak:4.0f} dB  {(s.high - s.low) / 1e6:5.1f} MHz wide  busy {s.busy:.2f}  {s.name}")
    shot("panorama")
    dect = next((s for s in w.found if "DECT" in s.name), None)
tune = dect.at if dect else 1_883.52e6
if "wide" in parts:
    w.show_view("wide", tune=2_437e6)
    n, start = 0, time.monotonic()
    add = w.spectrum.add

    def count(f):
        global n
        n += 1
        add(f)
    w.spectrum.add = count
    run(5)
    w.spectrum.add = add
    print(f"spectrum: {n / (time.monotonic() - start):.0f} pictures/s, gain {w.engine.gain}, level {w.engine.level:.0f} dB")
    shot("ueberblick")
if "live" in parts:
    w.show_view("listen", tune=tune)
    until(lambda: w.spectrum.data, 5)
    path = w.engine.record("audio", w.folder)
    run(8)
    shot("hoeren")
    w.engine.stop_recording("audio")
    audio = read_wav(path)
    print(f"live sound at {tune / 1e6:.3f} MHz: {len(audio) / 48000:.1f} s, lines at 100/200/300 Hz stand out by "
          + "/".join(f"{line(audio, f):.0f}" for f in (100, 200, 300)) + " dB")
if "pulse" in parts:
    w.show_view("pulse", tune=tune)
    until(lambda: w.pulses.period.value.text() != "–" and w.pulses.heard, 25)
    run(5)
    p = w.pulses
    print("pulses:", p.period.value.text(), "|", p.length.value.text(), "| cross-check", p.proof.value.text(), "|",
          p.words.text().split(" <span")[0])
    for title, sub in p.heard.values():
        print("   decoded:", title.text(), "|", sub.text().replace("<br>", ", "))
    shot("pulse")
w.close()
print("ok")
