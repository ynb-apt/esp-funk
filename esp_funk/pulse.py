"""Pulse analysis from single snapshots.

A snapshot lasts only about a millisecond, and in between the receiver is deaf. A regular rhythm can still be
measured precisely: the firmware starts every capture on a 1 ms grid of its own clock, so the PC clock only has to
say *which* millisecond it was. That places every pulse on one continuous time axis to within about a microsecond,
and many snapshots laid on top of each other ("folded") give the complete picture of one period.
"""
from collections import deque, namedtuple

import numpy as np
from scipy import ndimage

from . import bands
from .i18n import tr
from .look import mhz

CHANNEL = 1_100_000              # evaluated width in Hz
MIN_PULSE = 30                   # µs
FRAME_BINS = 1000

# One snapshot: PC clock in ms (offset already subtracted), offset from the grid in ms, response time in ms,
# power per µs, starts and ends of the pulses in ms after the beginning
Look = namedtuple("Look", "stamp phase took power starts ends")


def find_period(starts, low=2.0, high=110.0):
    """Longest period in ms that fits the starts of the pulses: (period, start) or None.

    `starts` may contain outliers; at least 70 % of the pulses have to match the rhythm.
    """
    t = np.asarray(starts, float)[-40:]
    if len(t) < 8:
        return None
    x = t[-16:] - t[-16:][0]
    span = max(x[-1], high)
    # step size chosen so that the phase slips by 0.1 turns at most over the whole measurement
    p = 1 / np.arange(1 / high, 1 / low, 0.1 / span)
    score = np.empty(len(p))
    for i in range(0, len(p), 20_000):
        score[i:i + 20_000] = np.abs(np.exp(2j * np.pi * x / p[i:i + 20_000, None]).mean(1))
    peak = np.flatnonzero((score > 0.7) & (score >= np.roll(score, 1)) & (score >= np.roll(score, -1)))
    for i in peak[:200]:                                    # from the longest period downwards
        fit = _refine(t, p[i])
        if fit:
            return _shorten(t, fit)
    return None


def _shorten(t, fit):
    """With few pulses a multiple of the period can fit by chance. Then a divisor explains many more of them."""
    def share(period):
        r = (t - fit[1]) / period
        return (np.abs(r - np.round(r)) * period < 0.005 * fit[0]).mean()
    shares = [share(fit[0] / k) for k in range(1, 7)]
    for k in range(2, 7):
        if fit[0] / k >= 2 and shares[k - 1] > shares[0] + 0.1 and shares[k - 1] >= max(shares) - 0.02:
            return _refine(t, fit[0] / k) or fit
    return fit


def _line(n, s):
    """Slope and start of the line through most of the points. Single outliers do not tilt it, not even at the edge."""
    i, j = np.triu_indices(len(n), 1)
    apart = n[i] != n[j]
    i, j = i[apart], j[apart]
    slope = np.median((s[j] - s[i]) / (n[j] - n[i]))
    return slope, np.median(s - slope * n)


def _refine(t, period):
    recent = t[-16:]
    phase = np.angle(np.exp(2j * np.pi * (recent - recent[-1]) / period).mean()) / (2 * np.pi) * period
    origin = recent[-1] + phase
    for count in (16, 24, 40):                              # extend the measurement step by step
        s = t[-count:]
        for tolerance in (0.06, 0.02, 0.005):
            n = np.round((s - origin) / period)
            r = s - origin - n * period
            ok = np.abs(r - np.median(r)) < tolerance * period
            if ok.sum() < 0.7 * len(s) or len(np.unique(n[ok])) < 4:
                return None
            period, origin = _line(n[ok], s[ok])
    # most pulses have to fit really tightly, not just roughly
    n = np.round((s - origin) / period)
    if (np.abs(s - origin - n * period) < 0.005 * period).mean() < 0.7:
        return None
    return float(period), float(origin)


class PulseTracker:
    def __init__(self, rate, offset, keep=900):
        self.rate, self.offset = rate, offset
        self.step = int(rate // 1_000_000)                  # samples per µs
        self.history = deque(maxlen=keep)
        self.lengths = deque(maxlen=60)                     # complete pulses, µs
        self.cut = deque(maxlen=60)                         # clipped pulses, µs
        self.count = 0
        self.noise = None
        self.shown = None                                   # (power in dB, start, end) of the last pulse
        self.trimmed = 0                                    # clipped pulses in a row
        self.fit = None

    def timed(self):
        """Places the looks on the board's clock: list of (start in ms, look).

        The PC's time stamps scatter by about ±0.35 ms around a position that drifts slowly with the two
        crystals. The moving average of the neighbors knows this position; then the rounded millisecond is right,
        unless the PC was busy and noticed the answer a whole millisecond late. Such looks are left out.
        """
        if not self.history:
            return []
        stamp, phase, took = (np.array(x, float) for x in list(zip(*self.history))[:3])
        x = stamp - stamp[0]
        turn = np.exp(2j * np.pi * x)
        mean = [ndimage.uniform_filter1d(v, 61, mode="reflect") for v in (turn.real, turn.imag)]
        x = x - np.unwrap(np.arctan2(mean[1], mean[0])) / (2 * np.pi)
        k = np.round(x)
        # A capture waits 0 to 1 ms for the grid. Without the scatter, all good answers lie within that millisecond.
        wait = took - phase - (x - k)
        s = np.sort(wait)
        first = s[np.argmax(np.searchsorted(s, s + 1, "right") - np.arange(len(s)))]
        return [(a + look.phase, look) for a, b, look in zip(k, wait, self.history) if first <= b <= first + 1]

    def envelope(self, z):
        t = np.arange(len(z)) / self.rate
        z = z * np.exp(-2j * np.pi * self.offset * t)
        w = max(1, round(self.rate / CHANNEL))
        z = np.convolve(z, np.ones(w) / w, "same")
        n = len(z) // self.step
        p = (z.real**2 + z.imag**2)[:n * self.step].reshape(n, self.step).mean(1)
        return np.convolve(p, np.ones(9) / 9, "same")       # odd: otherwise every pulse comes out 1 µs short

    def add(self, z, stamp, phase=0.0, took=0.0):
        """Takes in one snapshot.

        stamp: PC clock in s when the answer arrived, took: how long the answer took (s),
        phase: the capture starts this many ms after the board's grid.
        """
        p, starts, ends = self.envelope(z), [], []
        floor = float(np.percentile(p, 30))
        self.noise = floor if self.noise is None else self.noise + 0.05 * (min(floor, 4 * self.noise) - self.noise)
        on = p > 5 * self.noise
        d = np.diff(on.astype(int), prepend=0, append=0)
        a, b = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        merged = []
        for s, e in zip(a, b):
            if merged and s - merged[-1][1] < 15:
                merged[-1][1] = e
            else:
                merged.append([s, e])
        for s, e in merged:
            if e - s < MIN_PULSE:
                continue
            # edges at half power: there they do not depend on strength or smoothing
            high = np.flatnonzero(p[s:e] > np.median(p[s:e]) / 2)
            s, e = s + high[0], s + high[-1] + 1
            self.count += 1
            head, tail = s > 6, e < len(p) - 6              # start and end in the picture?
            if head:
                starts.append(s / 1e3)
            if tail:
                ends.append(e / 1e3)
            (self.lengths if head and tail else self.cut).append(e - s)
            self.trimmed = 0 if head and tail else self.trimmed + 1
            self.shown = (10 * np.log10(p / self.noise + 1e-3), int(s), int(e))
        self.history.append(Look(stamp * 1e3 - phase, phase, took * 1e3, p.astype(np.float32), starts, ends))

    def _proof(self, looks, period, origin, need):
        """Cross-check: how often should a pulse have fallen into the picture, and how often was it there?

        At that moment even a weak one counts that would go unnoticed elsewhere: the strength varies a lot.
        """
        expected = came = 0
        for k, look in looks:
            at = ((origin - k) % period) * 1e3
            if 6 < at < len(look.power) - need - 6:
                expected += 1
                came += bool(look.power[int(at):int(at + need)].mean() > 2 * self.noise)
        return expected, came

    def analyse(self):
        """Result for the display. Times in ms, levels in dB above the noise."""
        looks = self.timed()
        starts = [k + s for k, look in looks for s in look.starts]
        self.fit = find_period(starts)
        length = float(np.median(self.lengths)) if self.lengths else None
        if not self.fit:                                    # the start is always at the edge of the picture: use the end
            fit = find_period([k + e for k, look in looks for e in look.ends])
            if fit:
                self.fit = fit[0], fit[1] - (length or max(self.cut)) / 1e3
        need, expected, came = length or 100, 0, 0
        if self.fit:
            expected, came = self._proof(looks, *self.fit, need)
            if expected >= 6 and came < 0.6 * expected:     # too often nothing came: the period is a multiple of that
                tries = [(k * self.fit[0], self.fit[1] + i * self.fit[0]) for k in range(2, 7) for i in range(k)]
                for fit in tries:
                    e, c = self._proof(looks, *fit, need)
                    if e >= 3 and c >= 0.85 * e:
                        self.fit, expected, came = _refine(np.array(starts), fit[0]) or fit, e, c
                        break
        period, origin = self.fit or (10.0, 0.0)
        frame = period * np.ceil(10.0 / period - 1e-6)       # show at least 10 ms
        lead = 0.05 * frame if self.fit else 0.0
        total, count = np.zeros(FRAME_BINS), np.zeros(FRAME_BINS)
        for k, look in looks:
            p = look.power
            at = (((k - origin + lead + np.arange(len(p)) / 1e3) % frame) / frame * FRAME_BINS).astype(int)
            at = np.minimum(at, FRAME_BINS - 1)
            total += np.bincount(at, p, FRAME_BINS)
            count += np.bincount(at, None, FRAME_BINS)
        with np.errstate(divide="ignore", invalid="ignore"):
            level = 10 * np.log10(total / count / (self.noise or 1) + 1e-3)
        return {"period": period if self.fit else None, "frame": frame, "lead": lead, "level": level,
                "covered": float((count > 0).mean()), "pulses": self.count, "length": length,
                "expected": expected, "came": came, "shown": self.shown, "looks": len(self.history)}


def is_dect(result, freq_hz):
    return bool(result["period"]) and abs(result["period"] / 10 - 1) < 1e-3 and bands.group_at(freq_hz) == "dect"


def explain(result, freq_hz):
    """Says in one sentence what rhythm and frequency fit."""
    period = result["period"]
    if period is None:
        return (tr("No steady rhythm yet. It takes at least eight pulses.") if result["pulses"] < 8 else
                tr("There are pulses, but no steady rhythm. That is typical of data traffic such as Wi-Fi or Bluetooth."))
    if is_dect(result, freq_hz):
        channel, mid = bands.dect_channel(freq_hz, 20e6)
        return tr("This fits DECT, a cordless phone: one frame every 10 ms, divided into 24 time slots. "
                  "This is channel {n} at {frequency}.", n=channel, frequency=mhz(mid))
    if abs(period / 102.4 - 1) < 1e-3:
        return tr("This fits Wi-Fi: routers usually send a beacon every 102.4 ms.")
    for mains in (50, 60):
        if abs(period * mains / 1000 - 1) < 5e-3:
            return tr("This fits the {mains} Hz mains, for example a microwave oven.", mains=mains)
    return tr("A steady rhythm, so neither random data traffic nor Morse code.")


class Replay:
    """Rebuilds from the folded frame what the signal would sound like in AM."""

    def __init__(self, audio_rate):
        self.audio_rate, self.phase = audio_rate, 0.0

    def __call__(self, result, n):
        level = np.nan_to_num(result["level"], nan=0.0)
        wave = np.sqrt(np.maximum(10 ** (level / 10) - 2, 0))
        if result["period"] is None or wave.max() <= 0:
            return np.zeros(n, np.float32)
        wave = (wave - wave.mean()) / wave.max() * 0.4
        x = self.phase + np.arange(n) * 1e3 / self.audio_rate / result["frame"]
        self.phase = float((self.phase + n * 1e3 / self.audio_rate / result["frame"]) % 1)
        return np.interp((x % 1) * FRAME_BINS, np.arange(FRAME_BINS), wave).astype(np.float32)
