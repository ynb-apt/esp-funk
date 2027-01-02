"""Math without a device: demodulation, Morse code, rhythm, packets, band plans, settings."""
import json
import time

import numpy as np
import pytest
from helpers import line, peaks

from esp_funk import bands, look, pulse, scene
from esp_funk.dsp import AUDIO_RATE, Demodulator, LookSound, Resampler
from esp_funk.morse import Keyer, MorseDecoder
from esp_funk.packets import ble_burst, dect_burst, reader
from esp_funk.pulse import PulseTracker, _shorten, find_period
from esp_funk.recorder import Playback, WavRecorder, describe_file
from esp_funk.store import Store


@pytest.mark.parametrize("n", [1, 7, 500, 5000])
def test_resampler_is_independent_of_block_size(n):
    x = np.random.default_rng(0).standard_normal(25_000).astype(np.float32)
    whole = Resampler(24, 125)(x)
    r = Resampler(24, 125)
    parts = np.concatenate([r(x[i:i + n]) for i in range(0, len(x), n)])
    assert len(parts) == len(whole) == 4800
    assert np.allclose(parts, whole, atol=1e-5)


def test_nfm_plays_the_melody():
    s = scene.Scene()
    audio = Demodulator(250_000, "NFM", 50_000)(s.render(2_400_000_000, 250_000, 100_000))
    assert abs(peaks(audio[4800:], 1)[0] - scene.MELODY[0]) < 6


def test_cw_carrier_becomes_a_700_hz_tone():
    z = 0.1 * np.exp(2j * np.pi * 12_000 * np.arange(125_000) / 250_000).astype(np.complex64)
    assert abs(peaks(Demodulator(250_000, "CW", 12_000)(z)[9600:], 1)[0] - 700) < 3


@pytest.mark.parametrize("mode", ["AM", "NFM", "WFM", "USB", "LSB", "CW"])
def test_every_mode_is_much_faster_than_real_time(mode):
    z = scene.Scene().render(2_400e6, 250_000, 5000)
    d = Demodulator(250_000, mode, 20_000, blank=True, denoise=True)
    t = time.perf_counter()
    for _ in range(50):
        d(z)
    assert time.perf_counter() - t < 0.6                    # 1 s of signal


def test_squelch_closes_without_signal():
    s = scene.Scene()
    d = Demodulator(250_000, "AM", 30_000, 10_000)
    d.squelch = -50
    out = np.concatenate([d(s.render(2_400e6, 250_000, 5000)) for _ in range(10)])
    assert not d.open and np.abs(out[-4800:]).max() < 1e-3


def test_denoiser_lowers_noise_and_keeps_the_tone():
    rng = np.random.default_rng(1)
    n = 500_000
    z = 0.02 * (1 + 0.6 * np.sin(2 * np.pi * 800 * np.arange(n) / 250_000))
    z = (z + 0.03 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))).astype(np.complex64)
    quiet = []
    for on in (False, True):
        d = Demodulator(250_000, "AM", 0, 10_000, denoise=on)
        a = np.concatenate([d(z[i:i + 5000]) for i in range(0, n, 5000)])[AUDIO_RATE:]
        f = np.abs(np.fft.rfft(a * np.hanning(len(a))))**2
        axis = np.fft.rfftfreq(len(a), 1 / AUDIO_RATE)
        quiet.append(f[np.abs(axis - 800) < 5].sum() / f[(axis > 1500) & (axis < 4500)].sum())
    assert 10 * np.log10(quiet[1] / quiet[0]) > 4


def test_blanker_removes_clicks():
    n = 250_000
    z = 0.05 * (1 + 0.5 * np.sin(2 * np.pi * 600 * np.arange(n) / n)) + 1e-3 * np.random.default_rng(2).standard_normal(n)
    z[np.random.default_rng(3).integers(0, n, 150)] = 1.0
    clean = []
    for on in (False, True):
        d = Demodulator(250_000, "AM", 0, 10_000, blank=on)
        a = np.concatenate([d(z[i:i + 5000].astype(np.complex64)) for i in range(0, n, 5000)])[9600:]
        f, axis = np.abs(np.fft.rfft(a * np.hanning(len(a))))**2, np.fft.rfftfreq(len(a), 1 / AUDIO_RATE)
        clean.append(f[np.abs(axis - 600) < 5].sum() / f[(axis > 1500) & (axis < 4500)].sum())
    assert 10 * np.log10(clean[1] / clean[0]) > 10


def test_sound_from_looks_contains_the_pulse_rate():
    """1480 looks per second at a pulse every 10 ms: the 100 Hz hum has to be audible."""
    t = np.arange(0, 3, 1 / 1480.0)
    level = ((t % 0.01) < 0.0007).astype(float)
    sound = LookSound()
    audio = np.concatenate([sound(t[i:i + 40], level[i:i + 40]) for i in range(0, len(t), 40)])[AUDIO_RATE:]
    assert all(line(audio, f) > 20 for f in (100, 200, 300))


# ---- Morse code ----------------------------------------------------------------------------
def keyed(text, wpm, snr=None, seed=0):
    t = np.arange(0, 10 + 400 / wpm, 1e-3)                  # a good two rounds: it has to learn the speed first
    a = Keyer(text, wpm, pause=30)(t)
    if snr is not None:
        rng = np.random.default_rng(seed)
        s = 10 ** (-snr / 20) / np.sqrt(2)
        a = np.abs(a + s * (rng.standard_normal(len(t)) + 1j * rng.standard_normal(len(t))))
    return a


@pytest.mark.parametrize("wpm", [8, 15, 25, 35])
@pytest.mark.parametrize("snr", [None, 14])
def test_morse_is_read_at_any_speed(wpm, snr):
    d, a = MorseDecoder(), keyed("PARIS TEST 73", wpm, snr)
    text = "".join(d.feed(a[i:i + 25]) for i in range(0, len(a), 25))
    assert "PARIS TEST 73" in text and d.wpm == pytest.approx(wpm, rel=0.15)


def test_noise_is_not_morse():
    rng = np.random.default_rng(3)
    d = MorseDecoder()
    a = np.abs(rng.standard_normal(30_000) + 1j * rng.standard_normal(30_000))
    assert not "".join(d.feed(a[i:i + 25]) for i in range(0, len(a), 25)).strip()


# ---- Rhythm --------------------------------------------------------------------------------
@pytest.mark.parametrize("period,count,jitter", [(10, 12, 0.001), (5, 30, 0.001), (20, 30, 0.02), (102.4, 14, 0.05)])
def test_period_is_found_despite_outliers(period, count, jitter):
    rng = np.random.default_rng(3)
    t = np.sort(rng.choice(2000 if period < 50 else 300, count, replace=False)) * period + rng.normal(0, jitter, count)
    t[::8] += rng.random(len(t[::8])) * period
    assert find_period(np.sort(t))[0] == pytest.approx(period, rel=2e-4)


def test_random_pulses_have_no_period():
    rng = np.random.default_rng(4)
    assert not [i for i in range(60) if find_period(np.sort(rng.random(40) * 20_000))]


def dect_look(start, rng, level=0.05):
    """Snapshot from `start` (ms) of a pulse every 10 ms."""
    us = (start * 1000 + np.arange(16380) / 16 - 300) % 10_000
    return 0.003 * (rng.standard_normal(16380) + 1j * rng.standard_normal(16380)) + level * (us < 368)


def test_missing_pulses_reveal_a_period_that_is_too_short(monkeypatch):
    """If all pulses also fit a third of the period, the cross-check reveals the right one."""
    rng, ms = np.random.default_rng(8), 0
    tr = PulseTracker(16_000_000, 0.0)
    for _ in range(200):
        ms += rng.integers(44, 55)
        tr.add(dect_look(ms, rng), ms / 1000)
    monkeypatch.setattr(pulse, "find_period", lambda t: (10 / 3, t[-1]))
    r = tr.analyse()
    assert r["period"] == pytest.approx(10, abs=1e-3) and r["came"] >= 0.85 * r["expected"] > 5


@pytest.mark.parametrize("length", [60, 368, 700])
@pytest.mark.parametrize("snr", [12, 25, 45])
def test_pulse_length_does_not_depend_on_strength(length, snr):
    rng, us = np.random.default_rng(1), np.arange(16380) / 16 - 200
    tr = PulseTracker(16_000_000, 0.0)
    for i in range(12):
        noise = 0.003 * (rng.standard_normal(16380) + 1j * rng.standard_normal(16380))
        tr.add(noise + 0.0042 * 10 ** (snr / 20) * ((us >= 0) & (us < length)), i * 0.05)
    assert np.median(tr.lengths) == pytest.approx(length, abs=1)


def answers(rng, late_share):
    """Time stamps as from a real board: ±0.35 ms scatter, drifting crystals, some answers up to 5 ms late.

    Yields the true start of the capture, the PC's time stamp, the shift of the start and how long the answer took, in ms.
    """
    ms = 0
    for i in range(300):
        ms += rng.integers(44, 55)
        late = rng.random() * 0.7 + (rng.uniform(0.8, 5) if i == 0 or rng.random() < late_share else 0)
        phase = 0.5 * (i // 40 % 2)                         # meanwhile the app shifts the window
        yield ms + phase, ms * (1 + 60e-6) + phase + late, phase, 8 + phase + late + rng.random()


def test_late_answers_leave_no_ghosts():
    rng = np.random.default_rng(9)
    tr = PulseTracker(16_000_000, 0.0)
    for start, stamp, phase, took in answers(rng, 0.05):
        tr.add(dect_look(start, rng), stamp / 1000, phase, took / 1000)
    r = tr.analyse()
    assert r["period"] == pytest.approx(10, abs=1e-3) and r["came"] == r["expected"] > 10
    assert (r["level"] > 6).sum() * r["frame"] / 1000 == pytest.approx(0.37, abs=0.03)


def test_busy_computer_does_not_mix_up_the_milliseconds():
    """Every seventh answer comes late. They are sorted out, and the others are in the right place."""
    wrong = used = 0
    for seed in range(40):
        tr, true = PulseTracker(16_000_000, 0.0), {}
        for start, stamp, phase, took in answers(np.random.default_rng(seed), 0.15):
            tr.history.append(pulse.Look(stamp - phase, phase, took, None, [], []))
            true[stamp - phase] = start
        off = np.array([k - true[look.stamp] for k, look in tr.timed()])
        wrong += (np.abs(off - np.median(off)) > 0.5).sum()
        used += len(off)
    assert wrong < 0.002 * used and used > 0.75 * 40 * 300


def test_faint_pulses_are_not_missing_ones():
    """The strength varies a lot from pulse to pulse. That must not look as if only every second one came."""
    rng, ms = np.random.default_rng(3), 0
    tr = PulseTracker(16_000_000, 0.0)
    for _ in range(300):
        ms += rng.integers(44, 55)
        tr.add(dect_look(ms, rng, rng.choice([0.05, 0.0012])), ms / 1000)
    r = tr.analyse()
    assert r["period"] == pytest.approx(10, abs=1e-3) and r["came"] >= 0.9 * r["expected"] > 9


def test_outliers_do_not_hide_the_period():
    """Measured on a C3 with a busy PC: the first pulse is in the wrong millisecond, the sixth is a mere blip."""
    starts = [196.81, 3445.815, 3785.816, 5975.819, 7865.825, 7866.182, 8875.824, 9795.825, 11025.868, 12285.83, 12395.83,
              12765.831]
    assert pulse.find_period(starts)[0] == pytest.approx(10, abs=1e-3)


def test_a_multiple_of_the_period_is_corrected():
    t = np.sort(np.random.default_rng(6).choice(900, 40, replace=False)) * 10.0
    assert _shorten(t, (30.0, 0.0))[0] == pytest.approx(10, abs=1e-6)


@pytest.mark.parametrize("start_us", [0, 3, 400, 700])
def test_pulse_position_in_the_picture_does_not_matter(start_us):
    """The period is found even if the pulse always begins right at the edge of the snapshot."""
    rng = np.random.default_rng(5)
    tr, stamp = PulseTracker(16_000_000, 0.0), 0.0
    for _ in range(250):
        stamp += rng.integers(44, 55) / 1000
        k = round(stamp * 1000)
        us = (k * 1000 + np.arange(16380) / 16 - start_us) % 10_000
        z = 0.003 * (rng.standard_normal(16380) + 1j * rng.standard_normal(16380)) + 0.05 * (us < 368)
        tr.add(z, stamp + rng.normal(0, 1e-4))
    assert tr.analyse()["period"] == pytest.approx(10, abs=1e-3)


# ---- Packets -------------------------------------------------------------------------------
def on_air(burst, freq, center, rate=16e6, level=0.1, noise=0.01, seed=0):
    t = np.arange(16380) / rate - 200e-6
    on = (t >= 0) & (t < burst.length)
    z = np.zeros(len(t), complex)
    z[on] = level * burst(t[on])
    rng = np.random.default_rng(seed)
    z = z * np.exp(2j * np.pi * (freq - center) * t)
    return z + noise * (rng.standard_normal(len(t)) + 1j * rng.standard_normal(len(t)))


def test_dect_identity_is_read():
    z = on_air(dect_burst("01 23 45 67 88"), 1_883.52e6, 1_885e6)
    packets = reader(1_883.52e6)(z, 16_000_000, 1_883.52e6 - 1_885e6)
    assert len(packets) == 1 and packets[0].kind == "DECT" and "01 23 45 67 88" in packets[0].detail + packets[0].key


def test_bluetooth_name_is_read_even_when_slightly_off():
    z = on_air(ble_burst("c0:ff:ee:00:00:01", "Headphones", 0x004C, 38), 2_426e6 + 25e3, 2_428e6)
    packets = reader(2_426.1e6)(z, 16_000_000, -1.9e6)
    assert [p.name for p in packets] == ["Headphones"] and packets[0].key == "c0:ff:ee:00:00:01"


def test_noise_and_broken_packets_give_nothing():
    rng = np.random.default_rng(1)
    noise = 0.05 * (rng.standard_normal(16380) + 1j * rng.standard_normal(16380))
    assert not reader(1_883.52e6)(noise, 16_000_000, 0.0) and not reader(2_402e6)(noise, 16_000_000, 0.0)
    z = on_air(dect_burst("01 23 45 67 88"), 1_883.52e6, 1_885e6)
    z[200 * 16 + 400:200 * 16 + 700] = 0                    # a hole in the middle of the identity
    assert not reader(1_883.52e6)(z, 16_000_000, -1.48e6)
    assert reader(2_140e6) is None


# ---- Band plan and list of signals ---------------------------------------------------------
def test_names_and_channels():
    assert bands.dect_channel(1_883.5e6) == (8, pytest.approx(1_883.52e6))
    assert "channel 8" in bands.describe(1_883.5e6) and bands.short_name(1_883.5e6) == "DECT channel 8"
    assert bands.describe(2_437e6).startswith("Wi-Fi channel 6") and bands.short_name(2_437e6) == "Wi-Fi channel 6"
    assert bands.describe(2_402e6) == "Bluetooth LE, channel 37"
    assert bands.snap(1_884.1e6) == pytest.approx(1_883.52e6) and bands.snap(2_140.3e6) == 2_140.3e6
    assert bands.channel_width(2_437e6) == 16e6 and bands.channel_width(1_883.5e6) == 1.2e6
    assert all(a[1] <= b[0] for a, b in zip(bands.here.plan, bands.here.plan[1:]))


def spectrum(*signals, low=1_850e6, high=2_800e6, step=156_250, seed=0):
    f = np.arange(low, high, step)
    x = np.random.default_rng(seed).normal(0, 1, len(f))
    busy = np.zeros(len(f))
    for a, b, level, share in signals:
        on = (f >= a * 1e6) & (f <= b * 1e6)
        x[on], busy[on] = level, share
    return f, x, busy


def test_signals_are_found_and_named():
    f, x, busy = spectrum((1882.8, 1884.2, 30, 0.05), (2130.5, 2139.5, 25, 1), (2428, 2446, 30, 0.3))
    names = {s.name: s for s in bands.find_signals(f, x, busy)}
    assert set(names) == {"DECT phone, channel 8", "Cell tower", "Wi-Fi, about channel 6"}
    assert names["DECT phone, channel 8"].at == pytest.approx(1_883.52e6)


def test_own_spurs_and_aliases_are_hidden():
    f, x, busy = spectrum((1879.8, 1880.2, 25, 1), (2130, 2140, 45, 1), (2210, 2220, 15, 1))
    assert [s.name for s in bands.find_signals(f, x, busy)] == ["Cell tower"]


def test_aliases_of_bluetooth_are_hidden_wherever_it_was_last_seen():
    f, x, busy = spectrum((2450, 2451.4, 50, 0.05), (2372, 2373.2, 28, 0.03), (2531, 2532.2, 27, 0.03),
                          (2510, 2520, 30, 0.6), (1950, 1951, 27, 0.03))    # an upload at 2515, and someone far from all that
    assert [(s.name, round(s.at / 1e6)) for s in bands.find_signals(f, x, busy)] == [
        ("Bluetooth or similar", 2451), ("Phone nearby", 2515), ("Phone nearby", 1950)]


def test_own_line_within_a_signal_says_nothing_about_how_often_it_transmits():
    for low in 1882.8, 1883.3:                              # 1884 MHz is a multiple of 12 MHz
        f, x, busy = spectrum((low, 1884.4, 30, 0.04), (1883.75, 1884.25, 30, 1))
        assert [(s.name, s.busy) for s in bands.find_signals(f, x, busy)] == [("DECT phone, channel 8", 0.04)]


def test_bluetooth_is_one_entry_even_next_to_something_strong():
    f, x, busy = spectrum((2399.5, 2400.4, 50, 1), (2425.4, 2426.6, 20, 0.05), (2479.4, 2480.6, 22, 0.05))
    found = bands.find_signals(f, x, busy)
    assert any("hopping" in s.name for s in found) and len(found) <= 2


# ---- Input, settings, files ----------------------------------------------------------------
@pytest.mark.parametrize("text,hz", [("1883,52", 1_883.52e6), ("2.4 GHz", 2.4e9), ("2,437", 2_437e6), ("2437 MHz", 2_437e6),
                                     ("433920 kHz", 433.92e6), ("abc", None), ("", None)])
def test_frequency_input(text, hz):
    got = look.parse_mhz(text)
    assert got is None if hz is None else got == pytest.approx(hz)


def test_store_survives_nonsense(tmp_path):
    path = tmp_path / "a" / "conf.json"
    s = Store(path)
    s.set(volume=30, auto=False, marks=[1])
    s = Store(path)
    assert s.get("volume", 50) == 30 and s.get("auto", True) is False and s.get("fehlt", 7) == 7
    path.write_text(json.dumps({"volume": "laut", "auto": 3}))
    s = Store(path)
    assert s.get("volume", 50) == 50 and s.get("auto", True) is True
    path.write_text("{broken")
    assert Store(path).get("volume", 50) == 50
    assert path.with_suffix(".broken").read_text() == "{broken"


def test_recording_is_described_and_played(tmp_path):
    r = WavRecorder(tmp_path, 1_883.52e6, 48_000, 1, "Live")
    r.write(np.full(24_000, 0.25, np.float32))
    r.close()
    assert describe_file(r.path) == ("audio", 1_883_520_000.0, "Live", 0.5)
    p = Playback(r.path)
    a = p.take(20_000)
    assert a[0] == pytest.approx(0.25, abs=1e-3) and p.position == pytest.approx(20 / 48, abs=1e-3) and not p.done
    b = p.take(20_000)
    assert p.done and b[3_000] > 0.2 and b[5_000] == 0
    p.close()
    (tmp_path / "ESP-Funk_broken.wav").write_bytes(b"x")
    assert describe_file(tmp_path / "ESP-Funk_broken.wav") is None
