"""Shared helpers for the tests."""
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from esp_funk import scene  # noqa: E402

DECT = scene.HOME["eu"][0]                                  # the cordless phone of practice mode


def peaks(audio, count, rate=48000):
    """The `count` strongest audio frequencies, at least 40 Hz apart."""
    f = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    axis = np.fft.rfftfreq(len(audio), 1 / rate)
    out = []
    for i in np.argsort(f)[::-1]:
        if all(abs(axis[i] - o) > 40 for o in out):
            out.append(axis[i])
        if len(out) == count:
            return sorted(out)


def line(audio, hz, rate=48000):
    """How many dB a tone at `hz` rises above its surroundings."""
    f = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))**2
    axis = np.fft.rfftfreq(len(audio), 1 / rate)
    near = np.abs(axis - hz)
    return 10 * np.log10(f[near < 2].max() / np.median(f[(near > 8) & (near < 40)]))


def read_wav(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(10**9), "<i2") / 32768


def wait_for(condition, timeout=10.0, step=0.02, pump=lambda: None):
    """Waits until the condition is true and returns its value."""
    end = time.monotonic() + timeout
    while True:
        pump()
        value = condition()
        if value or time.monotonic() > end:
            return value
        time.sleep(step)
