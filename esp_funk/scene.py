"""Artificial radio traffic for practice mode and the tests. All transmitters are made up.

`Scene.render(center, rate, n)` returns what an ideal receiver would see on this frequency.
"""
import numpy as np

from . import bands
from .i18n import N_, tr
from .morse import Keyer
from .packets import BLE_CHANNELS, ble_burst, dect_burst

MELODY = [262, 294, 330, 349, 392, 392, 440, 440, 392, 349, 330, 294]
STATIONS = [  # (frequency in Hz, kind, name)
    (2_400_050_000, "NFM", N_("Melody in narrow FM")),
    (2_400_090_000, "AM", N_("Two tones in AM")),
    (2_399_960_000, "USB", N_("Three tones in USB")),
    (2_399_985_000, "CW", N_("Morse code")),
    (2_410_000_000, "WFM", N_("Melody in wide FM")),
]
HOME = {  # region -> DECT base station in Hz, a cell tower in MHz
    "eu": (1_890_432_000, 1855.5, 1864.5), "na": (1_924_992_000, 1955.5, 1964.5)}
MORSE_TEXT = N_("CQ CQ DE ESPFUNK = HELLO WORLD = THIS IS MORSE = 73")
RFPI = "01 23 45 67 88"
CALLERS = [  # (address, name, maker, interval between advertisements in s)
    ("c0:ff:ee:00:00:01", N_("Practice headphones"), 0x009E, 0.0213),
    ("c0:ff:ee:00:00:02", N_("Practice watch"), 0x0087, 0.0317),
]


def stations():
    """All stations that are meant to be listened to; the cordless phone moves with the band plan."""
    return [*STATIONS, (HOME[bands.region][0], "BURST", N_("Cordless phone, 100 pulses/s"))]


def _chance(slot, seed):
    """Pseudo-random value between 0 and 1 that depends only on the number of the time slot."""
    x = (slot.astype(np.int64) + 1) * (seed * 2 + 1) * 0x9E3779B1 & 0xFFFFFFFF
    x = (x ^ (x >> 15)) * 0x85EBCA6B & 0xFFFFFFFF
    return ((x ^ (x >> 13)) & 0xFFFFFF) / 2**24


def _wlan(busy, seed):
    def gate(t):
        beacon = (t + 0.013 * seed) % 0.1024 < 0.0011
        return beacon | (_chance(np.floor(t / 0.0017), seed) < busy)
    return gate


def _always(t):
    return np.ones(t.shape, bool)


WORLD = [  # (from, to in MHz, dB above noise, when it transmits)
    (2130.5, 2139.5, 22, _always), (2150.5, 2169.5, 11, _always),
    (2640.5, 2659.5, 13, _always),
    (2403.7, 2420.3, 20, _wlan(0.04, 1)), (2428.7, 2445.3, 30, _wlan(0.12, 2)), (2453.7, 2470.3, 16, _wlan(0.03, 3)),
]


def _tones(t, freqs):
    return sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)


def _melody_phase(t):
    """Integral of the melody over time: continuous phase, computed exactly from absolute time."""
    note = 0.4
    edges = np.concatenate([[0.0], np.cumsum(np.array(MELODY) * note)])
    total, period = edges[-1], note * len(MELODY)
    cycle, r = np.divmod(t, period)
    k = np.minimum((r / note).astype(int), len(MELODY) - 1)
    return 2 * np.pi * (cycle * total + edges[k] + np.array(MELODY)[k] * (r - k * note))


class Scene:
    def __init__(self, noise=2e-3, amplitude=0.08, seed=1, world=False):
        self.world = world                                  # also imitate Wi-Fi, cell towers and Bluetooth
        self.n = 0
        self.noise, self.amp = noise, amplitude
        self.rng = np.random.default_rng(seed)
        self.fm = {}
        self.morse = Keyer(tr(MORSE_TEXT))
        self.stations = stations()
        self.wide = [(*HOME[bands.region][1:], 14, _always), *WORLD]
        self.dect, self.late = dect_burst(RFPI), 0.3e-3     # the pulse and its place in the frame (s)
        # Every advertiser sends on all three channels in turn: (frequency, packet, interval, offset)
        self.calls = [(f, ble_burst(a, tr(name), maker, ch), every, 0.0007 * i)
                      for a, name, maker, every in CALLERS for i, (f, ch) in enumerate(BLE_CHANNELS.items())]

    def _baseband(self, kind, t, rate, freq):
        if kind in ("NFM", "WFM"):
            dev = 2_500 if kind == "NFM" else 60_000
            if t.shape[1] / rate < 2e-4:                    # short look: the tone stands still meanwhile
                m = np.sin(_melody_phase(t[:, :1]))
                return np.exp(2j * np.pi * dev * m * np.arange(t.shape[1]) / rate)
            p = 2 * np.pi * dev * np.cumsum(np.sin(_melody_phase(t)), axis=-1) / rate
            start = self.fm.get(freq, 0.0)
            self.fm[freq] = (start + p[-1, -1]) % (2 * np.pi)
            return np.exp(1j * (start + p))
        if t.shape[1] / rate < 2e-4 and kind != "BURST":
            t = t[:, :1]
        if kind == "AM":
            return 0.6 * (1 + 0.7 * _tones(t, (600, 900)))
        if kind == "CW":
            return self.morse(t)
        if kind == "USB":
            return sum(np.exp(2j * np.pi * f * t) for f in (500, 1000, 1500)) / 3
        return self._burst(self.dect, (t - self.late) % 0.01)  # one pulse every 10 ms

    @staticmethod
    def _burst(burst, t):
        out = np.zeros(t.shape, complex)
        on = t < burst.length
        if on.any():
            out[on] = burst(t[on])
        return out

    def looks(self, center, rate, starts, n):
        """One row of n samples per start time in s."""
        starts = np.asarray(starts, float)[:, None]
        run = np.arange(n) / rate
        t = starts + run
        carrier = lambda f: np.exp(2j * np.pi * ((f * starts) % 1)) * np.exp(2j * np.pi * f * run)  # noqa: E731
        s = self.noise / np.sqrt(2)
        z = s * (self.rng.standard_normal(t.shape) + 1j * self.rng.standard_normal(t.shape))
        for freq, kind, _ in self.stations:
            offset = freq - center
            half = {"WFM": 90e3, "BURST": 60e3}.get(kind, 8e3)
            if abs(offset) < rate / 2 - half:
                z += self.amp * self._baseband(kind, t, rate, freq) * carrier(offset)
        if self.world:
            for freq, burst, every, start in self.calls:
                offset = freq - center
                if abs(offset) < rate / 2 - 60e3:
                    slot = np.floor(t / every)
                    r = t - slot * every - start - 0.008 * _chance(slot, int(every * 1e4))   # random pause
                    z += 0.5 * self.amp * self._burst(burst, np.where(r < 0, 1, r)) * carrier(offset)
            for low, high, level, gate in self.wide:
                a = int(np.ceil((max(low * 1e6 - center, -rate / 2) / rate) * n))
                b = int((min(high * 1e6 - center, rate / 2) / rate) * n)
                on = gate(t) if b > a else None
                if on is not None and on.any():             # band-limited noise made in the frequency domain
                    rows = on.any(1)
                    k = (int(rows.sum()), b - a)
                    f = np.zeros((k[0], n), complex)
                    f[:, np.arange(a, b) % n] = self.rng.standard_normal(k) + 1j * self.rng.standard_normal(k)
                    z[rows] += np.fft.ifft(f, axis=1) * on[rows] * (s * np.sqrt(n) * 10 ** (level / 20))
        return z.astype(np.complex64)

    def render(self, center, rate, n):
        z = self.looks(center, rate, [self.n / rate], n)[0]
        self.n += n
        return z
