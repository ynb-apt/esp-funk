"""WAV recordings: audio (mono, 48 kHz) and I/Q (stereo, 16 bit) with the frequency in the file name."""
import re
import time
import wave
from pathlib import Path

import numpy as np

from .i18n import tr

LIMIT = 3_900_000_000            # a WAV file can hold 4 GB at most


class WavRecorder:
    def __init__(self, folder, freq_hz, rate, channels, tag):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"ESP-Funk_{time.strftime('%Y%m%d_%H%M%S')}_{int(round(freq_hz))}Hz_{tag}"
        self.path = folder / f"{stem}.wav"
        k = 2
        while self.path.exists():
            self.path = folder / f"{stem}_{k}.wav"
            k += 1
        self.rate, self.channels = rate, channels
        self.frames = 0
        self.wav = wave.open(str(self.path), "wb")
        self.wav.setnchannels(channels)
        self.wav.setsampwidth(2)
        self.wav.setframerate(int(rate))

    @property
    def seconds(self):
        return self.frames / self.rate

    @property
    def full(self):
        return self.frames * self.channels * 2 > LIMIT

    def write(self, x):
        if np.iscomplexobj(x):
            x = np.ascontiguousarray(x, np.complex64).view(np.float32)
        self.wav.writeframes(np.clip(np.rint(x * 32767), -32768, 32767).astype("<i2").tobytes())
        self.frames += len(x) // self.channels

    def close(self):
        self.wav.close()


class Playback:
    """Plays an audio recording piece by piece."""

    def __init__(self, path):
        self.path = Path(path)
        self.wav = wave.open(str(path), "rb")
        self.rate, self.total = self.wav.getframerate(), self.wav.getnframes()
        if self.wav.getnchannels() != 1 or self.wav.getsampwidth() != 2 or self.rate != 48_000:
            self.wav.close()
            raise ValueError(tr("This file is not an audio recording made by ESP-Funk."))

    @property
    def position(self):
        return self.wav.tell() / self.rate

    @property
    def done(self):
        return self.wav.tell() >= self.total

    def take(self, n):
        x = np.frombuffer(self.wav.readframes(n), "<i2").astype(np.float32) / 32768
        return np.pad(x, (0, n - len(x)))

    def close(self):
        self.wav.close()


def describe_file(path):
    """Short description from file name and header: (kind, Hz, mode, seconds) or None."""
    m = re.fullmatch(r"ESP-Funk_\d{8}_\d{6}_(\d+)Hz_([^_]+?)(_\d+)?\.wav", Path(path).name)
    if not m:
        return None
    try:
        with wave.open(str(path), "rb") as w:
            seconds = w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, OSError):
        return None
    return "iq" if m[2] == "IQ" else "audio", float(m[1]), m[2], seconds


def open_iq(path):
    """Opens an I/Q WAV file: (wave object, rate, center frequency from the file name or 0)."""
    try:
        w = wave.open(str(path), "rb")
    except (wave.Error, EOFError) as e:
        raise ValueError(tr("Not a readable WAV file: {error}", error=e)) from e
    if w.getnchannels() != 2 or w.getsampwidth() != 2 or not 48_000 <= w.getframerate() <= 3_000_000:
        w.close()
        raise ValueError(tr("This needs an I/Q recording: stereo, 16 bit, 48 kS/s to 3 MS/s."))
    m = re.search(r"(\d{6,11})Hz", Path(path).name)
    return w, w.getframerate(), float(m[1]) if m else 0.0
