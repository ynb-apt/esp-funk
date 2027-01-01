"""Checks whether everything works on this computer: esp-funk --self-test FOLDER

Takes practice mode through all views, saves a picture of each and writes a report. Needs no board.
"""
import faulthandler
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtMultimedia

from . import __version__, flash, scene
from .device import list_ports
from .recorder import Playback, describe_file
from .window import SELF, Window


def two_tones(path):
    """The station transmits 600 and 900 Hz."""
    audio = Playback(path)
    x = audio.take(audio.total)[-48_000:]
    audio.close()
    level = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    first = int(np.argmax(level))
    level[max(0, first - 50):first + 50] = 0
    return sorted((first, int(np.argmax(level)))) == [600, 900]


def run(app, folder):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    report, failed = [], []
    stuck = open(folder / "stuck.txt", "w")                 # where the program was if it does not get any further

    def say(text):
        report.append(text)
        print(text, flush=True)
        (folder / "report.txt").write_text("\n".join(report) + "\n", "utf-8")
        faulthandler.dump_traceback_later(90, exit=True, file=stuck)

    def check(name, condition, timeout=40.0):
        start, ok = time.monotonic(), False
        while not ok and time.monotonic() - start < timeout:
            app.processEvents()
            time.sleep(0.005)
            ok = bool(condition())
        say(f"{'ok    ' if ok else 'FAILED'} {name}, {time.monotonic() - start:.1f} s")
        if not ok:
            failed.append(name)

    def picture(name):
        for _ in range(20):
            app.processEvents()
            time.sleep(0.01)
        w.grab().save(str(folder / f"{name}.png"))

    say(f"ESP-Funk {__version__} on {platform.platform()}, {platform.machine()}, Python {platform.python_version()}, "
        f"Qt {QtCore.qVersion()} ({app.platformName()})")
    # the report may end up on the internet: no serial numbers and no names of headphones
    say(f"sound outputs: {len(QtMultimedia.QMediaDevices.audioOutputs())}, "
        f"boards: {', '.join(f'{name} at {port}' for port, name, _ in list_ports()) or 'none'}")
    with tempfile.TemporaryDirectory() as config:
        w = Window(folder, Path(config) / "settings.json")
        w.volume.setValue(0)
        w.resize(1280, 800)
        w.show()
        picture("1-start")
        w.connect_demo()
        check("practice mode connects", lambda: w.ready)
        check("the panorama finds signals", lambda: len(w.found) > 5 and any("DECT" in s.name for s in w.found))
        picture("2-panorama")
        w.show_view("wide", tune=2_437e6)
        check("the spectrum shows Wi-Fi", lambda: (w.meter.value or 0) > 12)
        picture("3-spectrum")
        w.open_station(next(s for s in scene.stations() if s[1] == "AM"))
        check("a station can be received", lambda: w.ready and w.engine.streaming and w.engine.level > 20)
        w.rec_audio.click()
        check("sound is recorded", lambda: "audio" in w.engine.recorders and w.engine.recorders["audio"].seconds > 1.5)
        path = w.engine.recorders["audio"].path
        w.rec_audio.click()
        if w.sink:
            check("the sound output runs", lambda: w.sink.processedUSecs() > 500_000)
        check("the recording contains the two tones of the station", lambda: describe_file(path) and two_tones(path), 5)
        picture("4-listen")
        w.open_station(scene.stations()[-1])
        check("the pulse view finds 10 ms and an identity", lambda: abs((w.pulses.found or 0) - 10) < 0.01 and w.pulses.heard)
        picture("5-pulses")
        w.close()
    chips = sorted(p.parent.name for p in flash.FIRMWARE.glob("*/flash_args"))
    check(f"firmware for {', '.join(chips)}", lambda: len(chips) >= 9, 1)
    # the window calls this program again to install the firmware, so its output has to arrive
    r = subprocess.run([*SELF, "flash", "--port", "no-such-port", "--yes", "--language", "en"], capture_output=True, timeout=90)
    output = (r.stdout + r.stderr).decode("utf-8", "replace")
    check("the firmware installer answers", lambda: r.returncode and "no-such-port" in output and "BOOT" in output, 1)
    if failed:
        say(output)
    if getattr(sys, "frozen", False):
        check("other programs start with a clean environment", lambda: sys._MEIPASS not in str(dict(os.environ)), 1)
    say("everything works" if not failed else f"{len(failed)} checks failed")
    faulthandler.cancel_dump_traceback_later()
    stuck.close()
    (folder / "stuck.txt").unlink()
    return len(failed)
