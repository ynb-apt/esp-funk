"""Receiver engine: fetches data in a thread of its own, turns it into audio, measures and records."""
import math
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, replace

import numpy as np

from . import bands
from .device import WIDE_RATES, DeviceError, EspDevice, NoFirmware
from .dsp import AUDIO_RATE, Demodulator, LookSound, Spectrum, look_spectra
from .i18n import tr
from .morse import MorseDecoder
from .packets import reader
from .pulse import PulseTracker, Replay
from .recorder import WavRecorder, open_iq
from .scene import Scene

VIEWS = ("panorama", "wide", "listen", "pulse")
SWEEP_BINS, WIDE_BINS, LIVE_BINS = 512, 1024, 256
LOUD, SOFT = -13.0, -4.0                                    # total level in dBFS from which it overloads
GHOST = 10 ** -2.6                                          # mirror images are at least 26 dB weaker
SPURS = 9.0                                                 # what overload makes up is at least 9 dB weaker


class DemoSource:
    """Practice mode: artificial transmitters, operated like an ESP32-S3."""

    port = None
    can_listen, tunable = True, True
    wide_rates = [80_000_000, 40_000_000, 16_000_000]
    pulse_rate = 16_000_000
    range = (1_850e6, 2_800e6)
    gain_range = (0, 82)
    usable = 80e6
    ppm = took = 0.0
    lost = 0
    ceiling = 1.0
    narrow = False

    def __init__(self):
        self.name = self.chip = tr("Practice mode")
        self.scene = Scene(world=True)
        self.rng = np.random.default_rng(2)
        self.born = time.perf_counter()
        self.gain = 60

    def set_gain(self, gain):
        self.gain = gain

    def _receive(self, z):
        """Gain, the converter's own noise and overload."""
        n = 1.2e-3 * (self.rng.standard_normal(z.shape) + 1j * self.rng.standard_normal(z.shape))
        z = z * 10 ** ((self.gain - 62) / 22) + n
        return (np.clip(z.real, -1, 1) + 1j * np.clip(z.imag, -1, 1)).astype(np.complex64)

    # Stream
    def start_iq(self, freq, rate, gain, headroom=False):
        self.center, self.rate, self.gain = freq, rate, gain
        self.t0, self.sent = time.monotonic(), 0
        return freq

    def _pace(self, n):
        self.sent += n
        wait = self.sent / self.rate - (time.monotonic() - self.t0)
        if wait > 0:
            time.sleep(wait)
        elif wait < -0.5:
            self.t0, self.sent = time.monotonic(), 0

    def read_iq(self):
        n = self.rate // 50
        self._pace(n)
        return self._receive(self.scene.render(self.center, self.rate, n))

    def stop_iq(self):
        pass

    # Spectra
    def start_spectra(self, freq, rate, gain, bins):
        self.center, self.rate, self.bins, self.gain = round(freq / 1e6) * 1e6, rate, bins, gain
        self.t0 = self.seen = time.perf_counter()
        return self.center

    def read_spectra(self, wait=0.03):
        time.sleep(wait)
        now = time.perf_counter()
        every = self.bins * 2.65e-6                          # as fast as an ESP32-C3
        t = np.arange(self.seen, now, every)[-200:]
        self.seen = now
        z = self._receive(self.scene.looks(self.center, self.rate, t - self.born, self.bins))
        return t - self.t0, look_spectra(z)

    def stop_spectra(self):
        pass

    def sweep_step(self, freq, rate, bins, ms):
        self.start_spectra(freq, rate, self.gain, bins)
        return self.center, self.read_spectra(ms / 1e3)[1]

    # Snapshots
    def set_phase(self, us):
        self.phase = us / 1000
        return True

    def start_wide(self, freq, rate, gain):
        self.center, self.gain, self.phase = round(freq / 1e6) * 1e6, gain, 0.0
        return self.center

    def snapshot(self, rate):
        time.sleep(0.045)
        ms = int((time.perf_counter() - self.born) * 1000)   # captures begin on a 1 ms grid
        ms += self.phase
        self.stamp, self.took = self.born + ms / 1000, self.phase / 1000
        return self._receive(self.scene.looks(self.center, rate, [ms / 1000], 16380))[0]

    def close(self):
        pass


class FileSource:
    """Plays an I/Q recording as if it were coming out of the air right now."""

    can_listen, tunable = True, False
    port = None
    wide_rates = []
    gain_range = (0, 0)
    ppm = 0.0
    lost = 0
    ceiling = 1.0
    narrow = False

    def __init__(self, path):
        self.wav, self.rate, self.center = open_iq(path)
        self.name, self.chip = str(path), tr("Recording")
        self.total = max(1, self.wav.getnframes())
        self.range = (self.center - self.rate / 2, self.center + self.rate / 2)
        self.lock = threading.Lock()
        self.paused = False

    @property
    def duration(self):
        return self.total / self.rate

    @property
    def position(self):
        with self.lock:
            return self.wav.tell() / self.rate

    def seek(self, seconds):
        with self.lock:
            self.wav.setpos(int(min(max(seconds, 0) * self.rate, self.total - 1)))

    def start_iq(self, freq, rate, gain, headroom=False):
        self.t0, self.sent = time.monotonic(), 0
        return self.center

    _pace = DemoSource._pace

    def read_iq(self):
        if self.paused:
            time.sleep(0.02)
            self.t0, self.sent = time.monotonic(), 0
            return np.empty(0, np.complex64)
        n = self.rate // 50
        self._pace(n)
        with self.lock:
            raw = self.wav.readframes(n)
            if len(raw) < 4 * n:
                self.wav.rewind()                           # endless loop
        return (np.frombuffer(raw, "<i2").astype(np.float32) / 32768).view(np.complex64)

    def stop_iq(self):
        pass

    def close(self):
        with self.lock:
            self.wav.close()


class EspSource(EspDevice):
    tunable = True

    def __init__(self, port):
        super().__init__(port)
        self.port = port
        self.name = tr("{name} on {port}", name=self.chip, port=port)

    @property
    def lost(self):
        return self.parser.lost if self.parser else 0


@dataclass(frozen=True)
class Settings:
    view: str = "panorama"
    tune: float = 2_437e6                # chosen frequency
    center: float = 2_437e6              # wanted center of the picture
    span: tuple = (1_850e6, 2_800e6)     # range of the panorama
    wide_rate: int = 80_000_000
    iq_rate: int = 250_000
    channel: float = 1_000_000           # width of the channel in the spectrum and for live sound
    gain: int | None = None              # None: automatic
    mode: str = "AM"
    bandwidth: float = 10_000.0
    squelch: float = 0.0                 # squelch while demodulating, dB above noise, 0 = off
    gate: float = 6.0                    # the same for the spectrum and live sound
    agc: str = "normal"
    blank: bool = False
    denoise: bool = False
    morse: bool = False
    skip: bool = False                   # do not record silence
    ppm: float = 0.0
    run: int = 0                         # counting up starts the measurement afresh

    def radio(self):
        """Everything that requires the receiver to be restarted."""
        extra = {"panorama": (self.span,), "wide": (self.center, self.wide_rate),
                 "listen": (self.center, self.iq_rate), "pulse": (self.tune,)}
        return self.view, self.ppm, self.run, *extra[self.view]


@dataclass(frozen=True)
class Frame:
    """A piece of spectrum for the display, all levels in dB above the noise."""

    center: float
    width: float
    mean: np.ndarray                     # average, for the line
    peak: np.ndarray                     # strongest look, for the waterfall
    seconds: float                       # how long this was measured
    looks: int = 0                       # number of looks behind `peak`, 0: averaged spectrum
    hold: np.ndarray | None = None       # panorama: peaks since the start
    busy: np.ndarray | None = None       # panorama: share of looks with a signal
    done: float = 1.0                    # panorama: progress of the sweep
    sweeps: int = 0


class AudioBuffer:
    """Ring buffer between receiver and sound card; roughly evens out differences between their clocks."""

    def __init__(self, prefill=0.12, limit=0.6):
        self.prefill, self.limit = int(prefill * AUDIO_RATE), int(limit * AUDIO_RATE)
        self.lock = threading.Lock()
        self.clear()

    def clear(self):
        with self.lock:
            self.blocks, self.size, self.primed = deque(), 0, False

    def put(self, a):
        with self.lock:
            self.blocks.append(a)
            self.size += len(a)
            if self.size > self.limit:                      # too far behind: shorten
                while self.size > self.prefill:
                    self.size -= len(self.blocks.popleft())
            self.primed = self.primed or self.size >= self.prefill

    def get(self, n):
        out = np.zeros(n, np.float32)
        with self.lock:
            if not self.primed:
                return out
            pos = 0
            while pos < n and self.blocks:
                b = self.blocks[0]
                k = min(n - pos, len(b))
                out[pos:pos + k] = b[:k]
                pos += k
                self.size -= k
                if k == len(b):
                    self.blocks.popleft()
                else:
                    self.blocks[0] = b[k:]
            if pos < n:
                self.primed = False
        return out


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-12))


class Engine:
    """Runs until stop(). `report(kind, value)` is called from inside the thread."""

    def __init__(self, open_source, settings, report):
        self.open_source, self.settings, self.report = open_source, settings, report
        self.audio = AudioBuffer()
        self.lock = threading.Lock()
        self.frames = deque(maxlen=10)
        self.text = ""                                      # newly decoded Morse text
        self.wpm = None
        self.pulses = None
        self.packets = {}                                   # identity -> [packet, count, time]
        self.level = 0.0                                    # channel in dB above the noise
        self.lost = 0
        self.gain = 60
        self.overload = False
        self.strong = None                                  # settings that need headroom although the gain is set by hand
        self.recorders = {}
        self.source = None
        self.center = settings.center
        self.refs = {}
        self.busy_until = 0.0
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # ---- called by the user interface -------------------------------------------------------
    def update(self, **changes):
        self.settings = replace(self.settings, **changes)

    def take_frames(self):
        with self.lock:
            out = list(self.frames)
            self.frames.clear()
        return out

    def take_pulses(self):
        with self.lock:
            p, self.pulses = self.pulses, None
        return p

    def take_text(self):
        with self.lock:
            t, self.text = self.text, ""
        return t

    @property
    def streaming(self):
        """Is a gapless I/Q stream running right now?"""
        return bool(self.source and self.source.can_listen and self.settings.view == "listen")

    def record(self, kind, folder):
        """kind: 'audio' or 'iq'. Returns the path of the file."""
        s = self.settings
        tag = s.mode if self.streaming else {"pulse": "Pulse"}.get(s.view, "Live")
        r = (WavRecorder(folder, s.tune, AUDIO_RATE, 1, tag) if kind == "audio"
             else WavRecorder(folder, self.center, getattr(self.source, "rate", s.iq_rate), 2, "IQ"))
        with self.lock:
            self.recorders[kind] = r
        return r.path

    def stop_recording(self, kind):
        with self.lock:
            r = self.recorders.pop(kind, None)
        if r:
            r.close()
        return r

    def stop(self):
        self.running = False
        self.thread.join(8)
        for kind in list(self.recorders):
            self.stop_recording(kind)

    # ---- Thread ----------------------------------------------------------------------------
    def _run(self):
        try:
            self.source = src = self.open_source()
            if not src.wide_rates:
                self.settings = replace(self.settings, view="listen", tune=src.center, center=src.center,
                                        iq_rate=src.rate)
            else:
                self._fit(src)
            self.best = round(0.8 * src.gain_range[1])
            self.report("connected", src)
            before = None
            while self.running:
                s = self.settings
                radio = s.radio()
                src.ppm = s.ppm
                if s.gain is not None:
                    self.gain = s.gain
                elif radio != before:                       # otherwise what the automatic gain has found applies
                    self.gain = self.best
                before = radio
                with self.lock:
                    self.frames.clear()
                    self.pulses = None
                self.level, self.overload = 0.0, False
                self.audio.clear()
                run = {"panorama": self._sweep, "wide": self._looks, "pulse": self._pulse,
                       "listen": self._listen if src.can_listen else self._looks}[s.view]
                run(radio)
        except NoFirmware as e:
            self.report("no firmware", str(e))
        except (DeviceError, ValueError, OSError) as e:
            self.report("error", str(e))
        except Exception as e:                              # the thread must not die silently
            self.report("error", tr("Internal error: {error}", error=f"{type(e).__name__}: {e}"))
        finally:
            if self.source:
                self.source.close()

    def _fit(self, src):
        """Adapts stored settings to what this board can do."""
        s, (lo, hi) = self.settings, src.range
        inside = lambda f: min(max(f, lo), hi)  # noqa: E731
        span = (inside(s.span[0]), inside(s.span[1]))
        self.settings = replace(
            s, tune=inside(s.tune), center=inside(s.center), span=span if span[1] - span[0] >= 100e6 else (lo, hi),
            wide_rate=s.wide_rate if s.wide_rate in src.wide_rates else src.wide_rates[0],
            gain=None if s.gain is None else min(max(s.gain, src.gain_range[0]), src.gain_range[1]))

    def _same(self, radio):
        gain = self.settings.gain
        return self.running and self.settings.radio() == radio and (gain is None or gain == self.gain)

    def _auto(self, loudest, step=4):
        """Automatic gain: goes down as soon as it overloads. Retuning starts it afresh."""
        self.overload = loudest > LOUD
        if self.settings.gain is None and self.overload and self.gain > self.source.gain_range[0]:
            self.gain = max(self.source.gain_range[0], self.gain - (2 * step if loudest > SOFT else step))
            return True
        return False

    def _push(self, frame):
        with self.lock:
            self.frames.append(frame)

    def _write(self, kind, data):
        with self.lock:
            r = self.recorders.get(kind)
            if r:
                r.write(data)
        if r and r.full:
            self.stop_recording(kind)
            self.report("full", str(r.path))

    def _sound(self, audio, active):
        """Puts out the audio and records it, on request without the silent parts."""
        self.audio.put(audio)
        now = time.monotonic()
        if active:
            self.busy_until = now + 1.0
        if not self.settings.skip or now < self.busy_until:
            self._write("audio", audio)

    def _decode(self, decoder, keying):
        if not self.settings.morse:
            return
        text = decoder.feed(keying)
        self.wpm = decoder.wpm
        if text:
            with self.lock:
                self.text += text

    def _reference(self, rate, bins, gain):
        """Noise per pixel in dBFS at this gain, measured at quiet spots of the spectrum.

        This keeps the zero line right even where a signal fills the whole picture, and the passband of the
        analog filter disappears from the display.
        """
        key = rate, bins, gain
        if key not in self.refs:
            src = self.source
            lo, hi = src.range
            spots = [f for f in bands.here.quiet if lo <= f <= hi] or [(lo + hi) / 2]
            src.start_wide(spots[0], rate, gain)
            looks = []
            for f in spots:
                p = 10 ** (src.sweep_step(f, rate, bins, 35)[1] / 10)
                looks.append(db(p.mean(0)) if len(p) else np.full(bins, -60.0))
            k = bins // 32 + 1
            ref = np.pad(np.median(looks, 0), k // 2, "edge")
            self.refs[key] = np.convolve(ref, np.ones(k) / k, "valid")[:bins].astype(np.float32)
        return self.refs[key]

    @staticmethod
    def _floor(known, key, p):
        """Noise depends a little on frequency: lowers the zero line where it is quieter, but never raises it."""
        low = min(1.0, float(np.percentile(p.mean(0), 30)))
        known[key] = low = low if key not in known else known[key] + 0.2 * (low - known[key])
        return low

    # ---- Panorama --------------------------------------------------------------------------
    def _sweep(self, radio):
        s, src = self.settings, self.source
        rate, (lo, hi) = src.wide_rates[0], s.span
        src.start_wide(lo, rate, self.gain)
        # Not more than 27 of 40 MHz to each side: further out, aliases of Wi-Fi are only about 10 dB weaker than itself
        width = max(10e6, min(0.68 * rate, 0.8 * src.usable) // 2e6 * 2e6)
        df = rate / SWEEP_BINS
        n = int((hi - lo) / df)
        half = int(width / df / 2)
        gains = {}                                          # gain per step, otherwise one Wi-Fi network dampens everything
        now, line, hold = (np.zeros(n, np.float32) for _ in range(3))
        total, count, busy, valid = (np.zeros(n) for _ in range(4))
        floors, sweeps = {}, 0
        while self._same(radio):
            # Every other sweep is shifted by half a step. That way neither the center of the picture nor mirror
            # images of strong transmitters always fall on the same frequency.
            shift = width / 2 if sweeps % 2 else 0.0
            steps = math.ceil((hi - lo + shift) / width)
            for i in range(steps):
                if not self._same(radio):
                    return
                gain = self.gain if self.settings.gain is not None else gains.get((sweeps % 2, i), self.best)
                ref = self._reference(rate, SWEEP_BINS, gain)
                src.set_gain(gain)
                started = time.monotonic()
                center, looks = src.sweep_step(lo + width * (i + 0.5) - shift, rate, SWEEP_BINS, 25)
                if not len(looks):
                    continue
                p = 10 ** (looks / 10)
                self.gain = gain
                level = db(p.sum(1) / 1.5)
                if self._auto(float(level.max())):
                    gains[sweeps % 2, i] = self.gain
                # What overloads the receiver makes signals that do not exist: at that moment only the strongest counts
                sure = (level <= LOUD)[:, None] | (looks >= looks.max(1, keepdims=True) - SPURS)
                p = 10 ** ((looks - ref) / 10)
                p /= self._floor(floors, (sweeps % 2, i, gain), p[:, SWEEP_BINS // 2 - half:SWEEP_BINS // 2 + half])
                p[:, 1:] = np.where(p[:, 1:] < p[:, :0:-1] * GHOST, 0, p[:, 1:])
                a = round((center - lo) / df) - half
                use = np.arange(max(0, a), min(n, a + 2 * half))
                use = use[np.abs(use - a - half) > 4]       # center of the picture: the device itself interferes there
                part = use - a + SWEEP_BINS // 2 - half
                x, sure = p[:, part], sure[:, part]
                total[use] = 0.7 * total[use] + x.sum(0)
                count[use] = 0.7 * count[use] + len(x)
                now[use] = db(x.max(0))
                line[use] = db(total[use] / count[use])
                x = x * sure
                hold[use] = np.maximum(hold[use], db(x.max(0)))
                busy[use] = 0.9 * busy[use] + (x > 6.3).sum(0)
                valid[use] = 0.9 * valid[use] + sure.sum(0)
                self._push(Frame((lo + hi) / 2, n * df, line.copy(), now.copy(), time.monotonic() - started,
                                 len(x), hold.copy(), busy / np.maximum(valid, 1e-9), (i + 1) / steps, sweeps))
            sweeps += 1

    # ---- Spectrum and live sound -----------------------------------------------------------
    def _looks(self, radio):
        s, src = self.settings, self.source
        live = s.view == "listen"
        rate, bins = (src.pulse_rate, LIVE_BINS) if live else (s.wide_rate, WIDE_BINS)
        ref = self._reference(rate, bins, self.gain)
        self.center = src.start_spectra(s.center, rate, self.gain, bins)
        sound, morse, last, floors = LookSound(s.agc), MorseDecoder(), None, {}
        while self._same(radio):
            try:
                t, looks = src.read_spectra(0.025 if live else 0.035)
            except TimeoutError:
                self.report("notice", tr("The connection is stalling, restarting …"))
                break
            if not len(t):
                continue
            s = self.settings
            p = 10 ** (looks / 10)
            loudest = float(db(p.sum(1).max() / 1.5))
            p = 10 ** ((looks - ref) / 10)                  # noise = 1
            p /= self._floor(floors, 0, p)
            seconds = float(t[-1] - (t[0] if last is None else last))
            last = t[-1]
            self._push(Frame(self.center, rate, db(p.mean(0)), db(p.max(0)), seconds, len(p)))
            mid = (s.tune - self.center) / rate * bins + bins / 2
            reach = max(0.5, s.channel / rate * bins / 2)
            a = min(bins - 1, max(0, round(mid - reach)))
            power = p[:, a:max(a + 1, round(mid + reach))].mean(1)
            self.level = max(float(db(power.max())), self.level - 25 * seconds)
            limit = 10 ** (s.gate / 10) if s.gate > 0 else 0.0
            heard = np.sqrt(np.maximum(power - limit, 0))
            self._sound(sound(t, heard), bool(heard.any()))
            self._decode(morse, sound.keying)
            if self._auto(loudest):
                break
        src.stop_spectra()

    # ---- Stream ----------------------------------------------------------------------------
    def _listen(self, radio):
        s, src = self.settings, self.source
        self.center = src.start_iq(s.center, s.iq_rate, self.gain, s.gain is None or self.strong == (radio, s.gain))
        rate = getattr(src, "rate", s.iq_rate)
        spec, key, demod, morse = Spectrum(4096), None, None, MorseDecoder()
        history, floor = np.empty(0, np.complex64), None
        while self._same(radio):
            try:
                iq = src.read_iq()
            except TimeoutError:
                self.report("notice", tr("The data stream was interrupted, restarting …"))
                break
            if not len(iq):
                continue
            s = self.settings
            self._write("iq", iq)
            history = np.concatenate([history, iq])
            if len(history) >= max(4096, rate // 25):
                p = spec(history)
                quiet = float(np.percentile(p, 30))
                floor = quiet if floor is None else floor + 0.1 * (quiet - floor)
                p -= floor
                self._push(Frame(self.center, rate, p, p, len(history) / rate))
                loudest = float(db(np.mean(history.real**2 + history.imag**2) / src.ceiling**2))
                history = history[:0]
                if self._auto(loudest):
                    break
                if self.overload and src.narrow:            # even at this gain too strong for 8 bits without headroom
                    self.strong = radio, s.gain
                    break
            offset = max(-0.48 * rate, min(0.48 * rate, s.tune - self.center))
            want = (s.mode, s.bandwidth, offset, s.agc, s.blank, s.denoise)
            if key != want:
                if key is None or key[:3] != want[:3]:
                    morse.reset()
                key, demod = want, Demodulator(rate, s.mode, offset, s.bandwidth, s.agc, s.blank, s.denoise)
            # noise in the channel: floor per pixel (the window is two points wide) times the channel width
            noise = (floor if floor is not None else -200) + 10 * math.log10(demod.bandwidth / (2 * rate / 4096))
            demod.squelch = noise + s.squelch if s.squelch > 0 else -200.0
            audio = demod(iq)
            self.level, self.lost = max(0.0, demod.level - noise) if floor is not None else 0.0, src.lost
            self._sound(audio, demod.open and s.squelch > 0)
            self._decode(morse, demod.keying)
        src.stop_iq()

    # ---- Pulses ----------------------------------------------------------------------------
    def _pulse(self, radio):
        s, src = self.settings, self.source
        rate, tune = src.pulse_rate, s.tune
        # put the channel beside the center: the device itself interferes there
        side = 1.5e6 if tune - 1.5e6 >= src.range[0] else -1.5e6
        self.center = src.start_wide(tune - side, rate, self.gain)
        read, self.packets = reader(tune), {}
        tracker, replay = PulseTracker(rate, tune - self.center), Replay(AUDIO_RATE)
        result, errors, last, shown, phase = None, 0, time.monotonic(), 0.0, 0
        while self.running and self.settings.radio() == radio:
            gain = self.settings.gain
            if gain is not None and gain != self.gain:      # possible here without a restart, the measurement goes on
                self.gain = gain
                src.set_gain(gain)
            # random pause: otherwise the board would always look at the same points of the period
            time.sleep(random.random() * 0.01)
            z = src.snapshot(rate)
            if z is None:
                errors += 1
                if errors > 20:
                    raise DeviceError(tr("Too many transmission errors. Try another cable or another port."))
                continue
            errors = 0
            n = len(z) // 160 * 160
            loudest = (z.real[:n]**2 + z.imag[:n]**2).reshape(-1, 160).mean(1).max()
            if self._auto(float(db(loudest))):
                src.set_gain(self.gain)
            before = tracker.count
            tracker.add(z, src.stamp, phase / 1e3, src.took)
            now = time.monotonic()
            if tracker.trimmed >= 3:                        # the pulse sits on the edge of the picture: shift the window
                phase = 500 - phase
                if not src.set_phase(phase):
                    phase = 0
                tracker.trimmed = 0 if phase else -40
            if read and tracker.count > before:
                for packet in read(z, rate, tune - self.center):
                    old = self.packets.get(packet.key)
                    # not every packet contains the name: keep the last one known
                    if old and old[0].name and not packet.name:
                        packet = replace(packet, name=old[0].name, detail=packet.detail or old[0].detail)
                    self.packets[packet.key] = [packet, old[1] + 1 if old else 1, now]
            if now - shown > 0.5:
                result, shown = tracker.analyse(), now
                self.level = float(result["shown"][0].max()) if result["shown"] else 0.0
                with self.lock:
                    self.pulses = tune, result
            n, last = int(min(now - last, 0.3) * AUDIO_RATE), now
            tone = replay(result, n) if result else np.zeros(n, np.float32)
            self._sound(tone, bool(tone.any()))


__all__ = ["VIEWS", "WIDE_RATES", "AudioBuffer", "DemoSource", "Engine", "EspSource", "FileSource", "Frame", "Settings"]
