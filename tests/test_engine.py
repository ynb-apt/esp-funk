"""The receiver thread: all views with simulated boards, recording, playback, automatic gain."""
import os
import sys
from contextlib import contextmanager

import numpy as np
import pytest
from fake_esp32 import FakeEsp32
from helpers import DECT, line, peaks, read_wav, wait_for

from esp_funk import bands, scene
from esp_funk.dsp import Demodulator
from esp_funk.engine import DemoSource, Engine, EspSource, FileSource, Settings
from esp_funk.pulse import explain
from esp_funk.recorder import WavRecorder, open_iq

exact = pytest.mark.skipif(sys.platform == "darwin" and "CI" in os.environ, reason=(
    "GitHub's Macs let threads wait for up to 60 ms, the simulated board has to answer to the millisecond"))


@contextmanager
def running(source, allow_errors=False, **settings):
    events = []
    e = Engine(source, Settings(**settings), lambda *a: events.append(a))
    e.events = events
    try:
        assert wait_for(lambda: events), "no answer"
        yield e
    finally:
        e.stop()
    assert allow_errors or not [x for x in events if x[0] == "error"], events


@contextmanager
def board(**kw):
    f = FakeEsp32(**kw)
    try:
        yield f, lambda: EspSource(f.port)
    finally:
        f.close()


def frame(e, check=lambda f: True, timeout=6):
    """The next frame that meets the condition."""
    return wait_for(lambda: next((f for f in e.take_frames() if check(f)), None), timeout)


def record(e, kind, folder, seconds):
    path = e.record(kind, folder)
    assert wait_for(lambda: e.recorders[kind].seconds >= seconds, seconds * 2 + 4)
    e.stop_recording(kind)
    return path


def test_streaming_records_retunes_and_recovers(tmp_path):
    """ESP32-S3: the stream breaks off once after 0.3 s, and then everything has to go on by itself."""
    with board(stall_after=150) as (_, source), running(
            source, view="listen", tune=2_400_090_000, center=2_400_080_000, mode="AM") as e:
        assert wait_for(lambda: ("notice", "The data stream was interrupted, restarting …") in e.events)
        assert frame(e) and wait_for(lambda: e.level > 15)
        assert e.streaming and e.lost == 0
        audio, iq = e.record("audio", tmp_path), e.record("iq", tmp_path)
        assert wait_for(lambda: e.recorders["iq"].seconds > 1.2)
        a, b = e.stop_recording("audio"), e.stop_recording("iq")
        assert a.seconds == pytest.approx(b.seconds, abs=0.25)
        e.update(tune=1_890_000_000, center=1_890_000_000)
        f = frame(e, lambda f: abs(f.center - 1_890e6) < 600)
        assert f and f.width == 250_000 and len(f.mean) == 4096
    assert np.allclose(peaks(read_wav(audio), 2), [600, 900], atol=3)
    assert open_iq(iq)[2] == pytest.approx(2_400_080_000, abs=600)
    src = FileSource(iq)                                    # demodulate the same recording once more
    src.start_iq(0, 0, 0)
    z = np.concatenate([src.read_iq() for _ in range(50)])
    src.close()
    audio = Demodulator(250_000, "AM", 2_400_090_000 - src.center)(z)
    assert np.allclose(peaks(audio[4800:], 2), [600, 900], atol=3)


def test_auto_gain_backs_off_until_nothing_clips(tmp_path):
    with board(level=1.5) as (f, source), running(source, view="listen", tune=2_400_090_000, center=2_400_080_000,
                                                  mode="AM") as e:
        gains = lambda: [int(x.split()[-1]) for x in f.log if x.startswith("GAIN MANUAL")]  # noqa: E731
        assert wait_for(lambda: len(gains()) >= 4 and not e.overload and e.level > 10, 8)
        assert gains()[0] == 66 and gains()[-1] < 55
        assert np.allclose(peaks(read_wav(record(e, "audio", tmp_path, 1.0)), 2), [600, 900], atol=3)


def test_manual_gain_is_respected():
    with board(level=1.5) as (f, source), running(source, view="listen", tune=2_400_090_000, center=2_400_080_000,
                                                  gain=70) as e:
        assert wait_for(lambda: e.overload) and e.gain == 70
        e.update(gain=40)                                   # now only the 8 bits of the stream are too few
        assert wait_for(lambda: "GAIN MANUAL 40" in f.log and e.level > 10 and not e.overload) and e.gain == 40
        assert [x.split()[5] for x in f.log if x.startswith("IQS 0 64")] == ["4", "1", "4"]


def test_live_sound_on_a_c3_hums_with_100_hz(tmp_path):
    """Without a stream: short looks still have to produce the 100 Hz hum of the base station."""
    with board(chip="C3") as (_, source), running(source, view="listen", tune=DECT, center=1_892e6,
                                                  channel=1.2e6) as e:
        assert wait_for(lambda: e.level > 15) and not e.streaming
        audio = read_wav(record(e, "audio", tmp_path, 4.0))
        f = frame(e)
        assert f.width == 16e6 and abs(f.center - 1_892e6) < 1
    assert all(line(audio, hz) > 10 for hz in (100, 200, 300))


def test_silence_can_be_skipped(tmp_path):
    with board(chip="C3") as (_, source), running(source, view="listen", tune=1_875e6, center=1_877e6, skip=True,
                                                  gate=12.0) as e:
        assert frame(e)
        path = e.record("audio", tmp_path)
        assert not wait_for(lambda: e.recorders["audio"].frames, 1.0)
        e.update(tune=DECT, center=1_892e6)
        assert wait_for(lambda: e.recorders["audio"].seconds > 0.5)
    assert np.abs(read_wav(path)).max() > 0.05


@pytest.mark.parametrize("make", ["demo", "board"])
def test_panorama_lists_what_is_there(make):
    """And nothing else, from the first picture on. The board also receives its own interference, like a real one."""
    on_air = [(1855, 1865), (1889, 1892), (2130, 2140), (2150, 2170), (2399, 2482), (2640, 2660)]   # MHz, see scene.py
    with board(chip="C3", world=True) as (_, source), running(source if make == "board" else DemoSource) as e:
        f = None
        while not f or f.sweeps < 4:
            f = frame(e)
            x = f.center + ((np.arange(len(f.hold)) + 0.5) / len(f.hold) - 0.5) * f.width
            found = bands.find_signals(x, np.where(f.hold > 0, f.hold, np.nan), f.busy)
            for s in found:
                assert any(a <= s.at / 1e6 <= b for a, b in on_air), (f.sweeps, f.done, s)
                assert s.busy > 0.5 or s.name != "Cell tower", (f.sweeps, f.done, s)        # towers never pause
        names = " | ".join(s.name for s in found)
        assert "DECT phone, channel 4" in names and "Cell tower" in names and "Wi-Fi" in names, names
        assert f.width == pytest.approx(950e6, rel=0.01) and f.busy.max() <= 1


def test_panorama_does_not_fall_for_what_overload_makes_up():
    """A transmitter right beside the board: clipping adds dozens of others, as strong as on a real C3 (12 dB weaker)."""
    with board(chip="C3") as (f, source):
        f.scene.stations, f.scene.amp = [(1_946_000_000, "BURST", "")], 1.6
        with running(source, span=(1_850e6, 2_030e6)) as e:
            seen = set()
            while (p := frame(e)).sweeps < 6:
                x = p.center + ((np.arange(len(p.hold)) + 0.5) / len(p.hold) - 0.5) * p.width
                seen |= {round(s.at / 1e6) for s in bands.find_signals(x, np.where(p.hold > 0, p.hold, np.nan), p.busy)}
    assert seen == {1946}


def test_panorama_leaves_out_the_edges_of_each_picture():
    """Further than 27 MHz from the center, aliases of Wi-Fi are only about 10 dB weaker than itself (measured on a C3)."""
    with board(chip="C3") as (f, source), running(source, span=(1_850e6, 2_200e6)) as e:
        frame(e, lambda p: p.sweeps >= 1)
        places = [int(line.split()[1]) for line in f.log if line.startswith("FREQ")]
    assert 40 < np.median(np.diff(places)) <= 54            # a few other places come first, to measure the filter


def test_panorama_can_be_narrowed_and_restarted():
    with running(DemoSource, span=(1_850e6, 2_200e6)) as e:
        assert frame(e, lambda f: f.sweeps >= 1).width == pytest.approx(350e6, rel=0.01)
        e.update(run=1)
        assert frame(e, lambda f: f.sweeps == 0)


def test_overview_follows_width_and_place():
    with board(chip="C3") as (f, source), running(source, view="wide", tune=2_410e6, center=2_416e6) as e:
        assert frame(e, lambda x: x.width == 80e6 and x.center == 2_416e6)
        e.update(wide_rate=16_000_000, center=2_412e6)
        x = frame(e, lambda x: x.width == 16e6)
        top = x.center + (np.argmax(x.mean) / len(x.mean) - 0.5) * x.width
        assert abs(top - 2_410e6) < 3e5
        e.update(ppm=20.0)                                  # the crystal is 20 ppm fast: the scale shifts
        assert frame(e, lambda x: abs(x.center - 2_412e6 * (1 + 20e-6)) < 2e3)


@pytest.mark.parametrize("make,late", [("demo", 0), pytest.param("board", 0.55e-3, marks=exact),
                                       pytest.param("board", 0.8e-3, marks=exact)])
def test_pulse_view_measures_beat_and_reads_identity(tmp_path, make, late):
    """If the pulse begins 0.8 ms after the grid, it does not fit into the picture. Then the app has to shift the window.

    At 0.55 ms that would only happen without a fixed start, and after the shift the time axis would no longer fit.
    """
    with board(chip="C3", late=late) as (_, source), running(source if make == "board" else DemoSource, view="pulse",
                                                             tune=DECT) as e:
        got = {}

        def on_show(r):
            return (r["level"] > 15).sum() * r["frame"] / 1000      # ms with a signal in the picture

        def ready():
            """With the first few pulses, chance still plays a part: the result has to become right, not to start so."""
            p = e.take_pulses()
            got["r"] = p or got.get("r")
            r = p and p[1]
            return (r and r["period"] == pytest.approx(10, abs=0.002) and r["expected"] > 3 and len(e.packets)
                    and r["length"] and on_show(r) == pytest.approx(r["length"] / 1000, abs=0.05))
        wait_for(ready, 25)
        tune, r = got["r"]
        audio = read_wav(record(e, "audio", tmp_path, 1.5))
        packet, count, _ = next(iter(e.packets.values()))
    assert r["period"] == pytest.approx(10, abs=0.002) and "DECT" in explain(r, tune) and "channel 4" in explain(r, tune)
    assert r["length"] == pytest.approx(363, abs=2) and r["came"] >= 0.85 * r["expected"]
    peak = np.nanargmax(r["level"]) * r["frame"] / 1000
    assert r["lead"] < peak < r["lead"] + 0.4
    assert on_show(r) == pytest.approx(r["length"] / 1000, abs=0.05)        # no ghost pulse
    assert packet.kind == "DECT" and scene.RFPI in packet.key + packet.detail and count >= 1
    assert line(audio, 100) > 20                            # rebuilt sound


def test_bluetooth_callers_are_listed_by_name():
    with board(chip="C3", world=True) as (_, source), running(source, view="pulse", tune=2_426e6) as e:
        assert wait_for(lambda: any(p.name.startswith("Practice ") for p, *_ in list(e.packets.values())), 25)


@pytest.mark.parametrize("live", [False, True])
def test_morse_is_decoded_from_the_air(live, monkeypatch):
    """With a stream (practice mode) and from the looks of a C3, which cannot separate close neighbors."""
    hz = 2_399_985_000
    if live:
        monkeypatch.setattr(scene, "STATIONS", [s for s in scene.STATIONS if s[1] == "CW"])
    text = []
    with board(chip="C3") as (_, source), running(
            source if live else DemoSource, view="listen", tune=hz, center=hz + (1.3e6 if live else 0), mode="CW",
            bandwidth=500.0, channel=30e3, morse=True) as e:
        assert wait_for(lambda: text.append(e.take_text()) or "CQ" in "".join(text), 16), "".join(text)
        assert e.wpm == pytest.approx(15, abs=2)


def test_iq_file_pauses_seeks_and_loops(tmp_path):
    r = WavRecorder(tmp_path, 2_400e6, 62_500, 2, "IQ")
    s = scene.Scene()
    for _ in range(12):
        r.write(s.render(2_400e6, 62_500, 15_625))
    r.close()
    with running(lambda: FileSource(r.path)) as e:
        src = e.source
        assert e.settings.view == "listen" and e.settings.iq_rate == 62_500 and src.duration == pytest.approx(3, abs=0.01)
        assert frame(e).width == 62_500
        src.paused = True
        wait_for(lambda: False, 0.1)
        at = src.position
        wait_for(lambda: False, 0.2)
        assert src.position == at
        src.seek(2.9)
        src.paused = False
        assert wait_for(lambda: src.position < 1.0, 2)      # starts over at the end


def test_unplugging_is_reported():
    f = FakeEsp32(chip="C3")
    with running(lambda: EspSource(f.port), allow_errors=True, view="wide") as e:
        assert frame(e)
        f.close()
        assert wait_for(lambda: any(k == "error" and "cable" in v for k, v in e.events), 6), e.events
