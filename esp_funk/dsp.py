"""Signal processing: resampler, demodulators, spectrum. Everything works block by block with continuous phase."""
import math

import numpy as np
from scipy import ndimage, signal

AUDIO_RATE = 48000
CW_TONE = 700                    # Hz, the pitch of Morse code
AGC = {"fast": 0.96, "normal": 0.985, "slow": 0.997}
MODES = {  # name -> (default bandwidth, smallest, largest)
    "AM": (10_000, 2_000, 50_000),
    "NFM": (12_500, 5_000, 30_000),
    "WFM": (180_000, 40_000, 220_000),
    "USB": (2_700, 500, 6_000),
    "LSB": (2_700, 500, 6_000),
    "CW": (500, 100, 2_000),
}


class Resampler:
    """Rational polyphase resampler L/M that remembers its state between blocks."""

    def __init__(self, up, down, cutoff=0.45, half=16):
        """cutoff is relative to the lower of the two rates."""
        g = math.gcd(up, down)
        self.up, self.down = up // g, down // g
        big = max(self.up, self.down)
        if big == 1:
            self.h = None
            return
        self.h = signal.firwin(2 * half * big + 1, 2 * cutoff / big, window=("kaiser", 7.0)) * self.up
        k = math.ceil(len(self.h) / self.up)
        self.k = math.ceil(k / self.down) * self.down
        self.hist = None
        self.tail = None

    def __call__(self, x):
        if self.h is None:
            return x
        if self.hist is None:
            self.hist = np.zeros(self.k, x.dtype)
            self.tail = x[:0]
        x = np.concatenate([self.tail, x])
        n = len(x) // self.down * self.down
        self.tail = x[n:]
        if not n:
            return x[:0]
        buf = np.concatenate([self.hist, x[:n]])
        self.hist = buf[-self.k:]
        skip = self.k * self.up // self.down
        y = signal.upfirdn(self.h, buf, self.up, self.down)[skip:skip + n * self.up // self.down]
        return y.astype(x.dtype, copy=False)


class Fir:
    def __init__(self, taps):
        self.h = taps
        self.hist = None

    def __call__(self, x):
        if self.hist is None:
            self.hist = np.zeros(len(self.h) - 1, x.dtype)
        buf = np.concatenate([self.hist, x])
        self.hist = buf[len(buf) - (len(self.h) - 1):]
        return signal.oaconvolve(buf, self.h, "valid").astype(x.dtype, copy=False)


class Mixer:
    def __init__(self, freq, rate):
        self.step = 2 * math.pi * freq / rate
        self.phase = 0.0

    def __call__(self, x):
        p = self.phase + self.step * np.arange(len(x))
        self.phase = (self.phase + self.step * len(x)) % (2 * math.pi)
        return (x * np.exp(1j * p)).astype(np.complex64)


class Agc:
    """Evens out the volume: quick to turn down, slow to turn up again."""

    def __init__(self, speed="normal"):
        self.env, self.keep = 1e-3, AGC[speed]

    def __call__(self, a):
        out = np.empty_like(a)
        for i in range(0, len(a), 480):
            block = a[i:i + 480]
            peak = float(np.max(np.abs(block)))
            old = self.env
            self.env = max(peak, old * self.keep, 1e-6)
            out[i:i + 480] = block * 0.5 / np.linspace(old if old > peak else self.env, self.env, len(block))
        return out


class Blanker:
    """Cuts out short clicks before the narrow filter stretches them."""

    def __init__(self):
        self.level = None

    def __call__(self, z):
        a = np.abs(z)
        m = float(np.median(a))
        self.level = m if self.level is None else 0.9 * self.level + 0.1 * m
        bad = a > 6 * self.level
        if not bad.any() or bad.mean() > 0.05:              # this many would not be clicks but a signal
            return z
        return np.where(np.convolve(bad, np.ones(3), "same") > 0, 0, z).astype(np.complex64)


class Denoiser:
    """Reduces steady noise in the audio: dampens frequencies where nothing rises above the noise."""

    SIZE = 1024

    def __init__(self):
        self.win = np.sqrt(signal.windows.hann(self.SIZE, sym=False))
        self.buf = np.zeros(self.SIZE // 2)
        self.tail = np.zeros(self.SIZE // 2)
        self.noise = self.gain = None

    def __call__(self, a):
        hop = self.SIZE // 2
        buf = np.concatenate([self.buf, a])
        out = []
        while len(buf) >= self.SIZE:
            f = np.fft.rfft(buf[:self.SIZE] * self.win)
            p = np.abs(f)**2 + 1e-20
            if self.noise is None:
                self.noise, self.gain = p.copy(), np.ones(len(p))
            self.noise += (p - self.noise) * np.where(p < self.noise, 0.15, 0.01)
            # Noise is smooth across frequency. What sticks out narrowly is a steady tone and stays.
            noise = np.minimum(self.noise, ndimage.median_filter(self.noise, 31, mode="nearest"))
            want = np.maximum(1 - 3.0 * noise / p, 0.08)
            self.gain += (want - self.gain) * np.where(want > self.gain, 0.6, 0.25)
            y = np.fft.irfft(f * self.gain) * self.win
            out.append(self.tail + y[:hop])
            self.tail = y[hop:]
            buf = buf[hop:]
        self.buf = buf
        return np.concatenate(out) if out else np.empty(0)


class Demodulator:
    """I/Q at rate fs -> 48 kHz audio. `offset` is the distance from the center of the band in Hz."""

    def __init__(self, fs, mode, offset=0.0, bandwidth=None, agc="normal", blank=False, denoise=False):
        default, lo, hi = MODES[mode]
        self.fs, self.mode = fs, mode
        self.bandwidth = bw = min(max(bandwidth or default, lo), hi, 0.9 * fs)
        self.offset = offset
        self.squelch = -200.0        # dBFS
        self.level = -200.0          # measured channel power in dBFS
        self.open = True
        down = 1 if mode == "WFM" else max(1, int(fs // 50_000))
        self.ifs = fs / down
        shift = {"USB": bw / 2, "LSB": -bw / 2}.get(mode, 0.0)  # center of the filter relative to the carrier
        self.mix = Mixer(-(offset + shift), fs)
        self.unmix = Mixer(CW_TONE if mode == "CW" else shift, self.ifs)
        self.agc = Agc(agc)
        self.blank = Blanker() if blank else None
        self.denoise = Denoiser() if denoise else None
        self.keying = np.empty(0)                           # envelope at about 1 kHz for the Morse decoder
        self.rest = np.empty(0, np.complex64)
        self.pre = Resampler(1, down)
        width = max(bw * 0.3, 100) if mode == "CW" else max(bw * 0.15, 400)
        taps = int(4.0 * self.ifs / width) | 1
        cut = min(bw / 2, 0.47 * self.ifs)
        self.channel = Fir(signal.firwin(taps, cut, fs=self.ifs, window="hamming"))
        out = AUDIO_RATE / self.ifs
        frac = next((u, d) for d in range(1, 1000) for u in [round(out * d)] if abs(u / d - out) < 1e-9)
        self.post = Resampler(*frac)
        self.last = np.complex64(0)
        self.dc_b, self.dc_a = signal.butter(1, 60 if mode != "AM" else 20, "highpass", fs=AUDIO_RATE)
        self.dc_z = np.zeros(1)
        # de-emphasis: 50 µs as in European broadcasts, milder for narrow FM
        a = math.exp(-1 / (AUDIO_RATE * (50e-6 if mode == "WFM" else 150e-6)))
        self.de = ([1 - a], [1, -a]) if mode in ("WFM", "NFM") else None
        self.de_z = np.zeros(1)

    def __call__(self, iq):
        if not len(iq):
            return np.empty(0, np.float32)
        if self.blank:
            iq = self.blank(iq)
        z = self.channel(self.pre(self.mix(iq)))
        if not len(z):
            return np.empty(0, np.float32)
        power = float(np.mean(z.real**2 + z.imag**2))
        db = 10 * math.log10(power + 1e-20)
        self.level = db if self.level < -190 else 0.7 * self.level + 0.3 * db
        # 3 dB of hysteresis against chatter
        self.open = self.level > self.squelch - (3 if self.open else 0)
        if self.mode == "CW":
            k = int(self.ifs // 1000)
            part = np.concatenate([self.rest, z])
            n = len(part) // k * k
            self.keying, self.rest = np.abs(part[:n]).reshape(-1, k).mean(1), part[n:]
        if self.mode in ("NFM", "WFM"):
            prev = np.concatenate([[self.last], z[:-1]])
            self.last = z[-1]
            dev = self.bandwidth * (0.2 if self.mode == "NFM" else 0.42)
            x = np.angle(z * np.conj(prev)) * (self.ifs / (2 * math.pi * dev))
        elif self.mode == "AM":
            x = np.abs(z)
        else:
            x = self.unmix(z).real
        a = self.post(x.astype(np.float32))
        if not len(a):
            return a
        a, self.dc_z = signal.lfilter(self.dc_b, self.dc_a, a, zi=self.dc_z)
        if self.de:
            a, self.de_z = signal.lfilter(*self.de, a, zi=self.de_z)
            a = a * 0.5
        else:
            a = self.agc(a)
        if self.denoise:
            a = self.denoise(a)
        if not self.open:
            a = np.zeros_like(a)
        return np.clip(a, -1, 1).astype(np.float32)


class LookSound:
    """Audio from a few hundred short looks per second: every level holds until the next one arrives.

    This is AM reception on a coarse time grid. It is enough for the humming, ticking and rattling of digital
    services (tones up to about 700 Hz at 1480 looks per second), but not for speech.
    """

    def __init__(self, agc="normal"):
        self.t = self.a = None
        ramp = signal.windows.hann(26)[1:-1]
        self.smooth = Fir(ramp / ramp.sum())                # soft transitions of 0.5 ms instead of steps
        self.agc = Agc(agc)
        self.dc_b, self.dc_a = signal.butter(1, 25, "highpass", fs=AUDIO_RATE)
        self.dc_z = np.zeros(1)
        self.keying, self.rest = np.empty(0), np.empty(0)

    def __call__(self, t, level):
        if self.t is not None:
            t, level = np.concatenate([[self.t], t]), np.concatenate([[self.a], level])
        self.t, self.a = t[-1], level[-1]
        at = np.round(t * AUDIO_RATE).astype(np.int64)
        x = np.repeat(level[:-1], np.clip(np.diff(at), 0, AUDIO_RATE // 5))
        if not len(x):
            self.keying = np.empty(0)
            return np.empty(0, np.float32)
        part = np.concatenate([self.rest, x])               # 1 kHz for the Morse decoder
        n = len(part) // 48 * 48
        self.keying, self.rest = part[:n].reshape(-1, 48).mean(1), part[n:]
        a, self.dc_z = signal.lfilter(self.dc_b, self.dc_a, self.smooth(x), zi=self.dc_z)
        return np.clip(self.agc(a), -1, 1).astype(np.float32)


def look_spectra(z):
    """One spectrum in dBFS per row, computed the way the board does it (Hann window, full-scale sine = 0 dB)."""
    n = z.shape[1]
    f = np.fft.fftshift(np.fft.fft(z * signal.windows.hann(n, sym=False), axis=1), axes=1) / (n / 2)
    return 10 * np.log10(f.real**2 + f.imag**2 + 1e-12)


class Spectrum:
    """Averaged power spectrum in dBFS (a full-scale sine gives 0 dB)."""

    def __init__(self, size):
        self.size = size
        self.win = signal.windows.blackmanharris(size, sym=False).astype(np.float32)
        self.norm = float(np.sum(self.win)) ** 2

    def __call__(self, z, peak=False):
        if len(z) < self.size:
            return None
        seg = np.lib.stride_tricks.sliding_window_view(z, self.size)[::self.size // 2]
        f = np.fft.fftshift(np.fft.fft(seg * self.win, axis=1), axes=1)
        p = f.real**2 + f.imag**2
        return 10 * np.log10((p.max(0) if peak else p.mean(0)) / self.norm + 1e-20)
