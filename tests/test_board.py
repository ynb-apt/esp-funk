"""Protocol and frequency accuracy against the simulated ESP32."""
import os

import numpy as np
import pytest
from fake_esp32 import FakeEsp32
from helpers import DECT, peaks

from esp_funk import scene
from esp_funk.device import DeviceError, EspDevice, IqParser, SpecParser, lo_plan
from esp_funk.dsp import Demodulator, Spectrum


def receive(dev, freq, rate, seconds):
    center = dev.start_iq(freq, rate, 60)
    parts, n = [], 0
    while n < rate * seconds:
        z = dev.read_iq()
        parts.append(z)
        n += len(z)
    dev.stop_iq()
    return center, np.concatenate(parts)


@pytest.fixture
def fake():
    f = FakeEsp32()
    yield f
    f.close()


@pytest.fixture
def c3():
    f = FakeEsp32(chip="C3")
    yield f
    f.close()


@pytest.mark.parametrize("khz", [2_396_020, 2_440_500, 1_886_310, 1_886_499, 1_999_501, 2_209_700, 2_210_400])
def test_lo_plan_within_half_khz_and_range(khz):
    mhz, fofs, lo = lo_plan(khz)
    assert abs(lo - khz * 1e3) <= 500 and -1000 <= fofs <= 1000


@pytest.mark.parametrize("rate", [250_000, 125_000, 62_500])
@pytest.mark.parametrize("mode,station,expect", [("AM", 2_400_090_000, [600, 900]),
                                                 ("USB", 2_399_960_000, [500, 1000, 1500])])
def test_tones_come_out_right(fake, rate, mode, station, expect):
    dev = EspDevice(fake.port)
    center, iq = receive(dev, station - 10_000, rate, 1.0)
    dev.close()
    assert dev.parser is None or dev.parser.crc_errors == 0
    audio = Demodulator(rate, mode, station - center)(iq)
    assert np.allclose(peaks(audio[4800:], len(expect)), expect, atol=3)


def test_lsb_rejects_upper_sideband(fake):
    dev = EspDevice(fake.port)
    center, iq = receive(dev, 2_399_950_000, 250_000, 0.5)
    dev.close()
    usb, lsb = (Demodulator(250_000, m, 2_399_960_000 - center) for m in ("USB", "LSB"))
    usb(iq), lsb(iq)
    assert usb.level - lsb.level > 25


def test_1_9_ghz_bursts_have_the_100_hz_raster(fake):
    """The 5/6 divider including the FOFS correction: the pulse transmitter has to sit exactly in the center."""
    dev = EspDevice(fake.port)
    center, iq = receive(dev, DECT, 250_000, 1.0)
    dev.close()
    assert abs(center - DECT) < 600
    env = np.abs(iq).astype(float)
    half = 0.5 * env.max()
    starts = np.flatnonzero((env[1:] > half) & (env[:-1] <= half)) / 250_000
    starts = starts[np.concatenate([[True], np.diff(starts) > 0.002])]
    assert np.allclose(np.diff(starts), 0.01, atol=1.5e-4)


def test_frequency_offset_is_right_below_2210_mhz(fake):
    """A carrier at 1890 MHz has to show up in the right place even when the center is an odd frequency."""
    dev = EspDevice(fake.port)
    center = dev.start_iq(1_890_000_000 - 40_310, 250_000, 60)
    assert abs(fake.lo_hz() + 4e6 - center) < 1
    assert abs(center - (1_890_000_000 - 40_310)) < 600
    dev.close()


def test_wide_snapshot_shows_station_at_its_frequency(fake):
    dev = EspDevice(fake.port)
    center = dev.start_wide(2_405e6, 80_000_000, 60)
    p = Spectrum(2048)(dev.snapshot(80_000_000))
    dev.close()
    axis = center + (np.arange(2048) / 2048 - 0.5) * 80e6
    assert min(abs(axis[np.argmax(p)] - f) for f, *_ in scene.stations()) < 100e3
    assert p[1024] < p.max() - 20                           # the DC offset is gone


@pytest.mark.parametrize("rate,bins", [(80_000_000, 1024), (16_000_000, 256)])
def test_board_spectra_have_the_right_axis_and_pace(c3, rate, bins):
    """The board delivers mirrored spectra in FFT order; the transmitter still has to end up in the right place."""
    dev = EspDevice(c3.port)
    center = dev.start_spectra(2_412e6, rate, 60, bins)    # at a width of 16 MHz only the transmitter at 2410 is in view
    times, rows = zip(*(dev.read_spectra(0.05) for _ in range(8)))
    dev.stop_spectra()
    t, looks = np.concatenate(times), np.concatenate(rows)
    assert dev.command("INFO").startswith("C3SDR")          # responsive again
    dev.close()
    axis = center + (np.arange(bins) / bins - 0.5) * rate
    top = axis[np.argmax(looks.mean(0))]
    stations = [2_410e6] if rate == 16_000_000 else [f for f, *_ in scene.stations()]
    assert min(abs(top - f) for f in stations) < 2.5 * rate / bins
    assert np.all(np.diff(t) > 0) and 1 / np.diff(t).mean() == pytest.approx(1 / (bins * 2.65e-6), rel=0.15)


def test_broken_spectrum_is_dropped():
    f = FakeEsp32(chip="C3", corrupt_frame=3)
    dev = EspDevice(f.port)
    dev.start_spectra(2_406e6, 16_000_000, 60, 256)
    n = sum(len(dev.read_spectra(0.05)[1]) for _ in range(4))
    assert dev.spec.crc_errors == 1 and n > 50
    dev.close()
    f.close()


def test_spectrum_parser_survives_garbage():
    p, buf = SpecParser(16e6, 256), bytearray(np.random.default_rng(0).bytes(200_000) + b"SPC1" + b"x" * 400)
    assert p.feed(buf) == [] and len(buf) < 400


def test_sweep_step_looks_at_the_wanted_place(c3):
    dev = EspDevice(c3.port)
    dev.start_wide(2_300e6, 80_000_000, 60)
    for want in (2_400e6, 1_890e6):
        center, looks = dev.sweep_step(want, 80_000_000, 512, 150)    # long enough for a pulse of the base station
        axis = center + (np.arange(512) / 512 - 0.5) * 80e6
        assert abs(center - want) <= 1e6 and len(looks) > 10
        assert min(abs(axis[np.argmax(looks.max(0))] - f) for f, *_ in scene.stations()) < 0.6e6
    dev.close()


def test_very_first_look_is_left_out(c3):
    """It shows lines of the board's crystal that are gone in all later looks."""
    dev = EspDevice(c3.port)
    dev.start_wide(2_300e6, 80_000_000, 60)
    center, looks = dev.sweep_step(2_290e6, 80_000_000, 512, 30)
    dev.close()
    k = round((2_320e6 - center) / 80e6 * 512) + 256
    assert len(looks) > 10 and looks[:, k - 1:k + 2].max() < np.median(looks) + 14


def test_filter_follows_the_width(fake):
    dev = EspDevice(fake.port)
    for rate in (80_000_000, 40_000_000, 16_000_000):
        dev.start_wide(2_405e6, rate, 60)
    dev.close()
    assert [x for x in fake.log if x.startswith("BANDWIDTH")] == ["BANDWIDTH 0", "BANDWIDTH 32", "BANDWIDTH 13"]


def test_ppm_shifts_the_scale(fake):
    dev = EspDevice(fake.port)
    dev.ppm = 10.0
    center = dev.start_iq(2_400e6, 250_000, 60)
    assert abs(center - 2_400e6) < 600 and abs(fake.lo_hz() + 4e6 - 2_400e6 / (1 + 10e-6)) < 600
    dev.close()


def test_lost_frame_is_counted_and_filled():
    f = FakeEsp32(drop_frame=5, corrupt_frame=9)
    dev = EspDevice(f.port)
    dev.start_iq(2_400e6, 250_000, 60)
    n = 0
    while n < 20 * 512:
        n += len(dev.read_iq())
    assert dev.parser.lost == 1024 and dev.parser.crc_errors == 1
    dev.close()
    f.close()


def test_parser_survives_garbage():
    p = IqParser(64)
    assert p.feed(np.random.default_rng(0).bytes(200_000)) == []


def test_other_chips_cannot_stream(c3):
    dev = EspDevice(c3.port)
    assert dev.chip == "ESP32-C3" and not dev.can_listen and dev.range == (1_850e6, 2_800e6)
    with pytest.raises(DeviceError):
        dev.start_iq(2_400e6, 250_000, 60)
    assert len(dev.snapshot(16_000_000)) == 16380
    dev.close()


def test_s3_on_uart_port_cannot_stream():
    f = FakeEsp32(usb=False)
    dev = EspDevice(f.port)
    assert not dev.can_listen
    dev.close()
    f.close()


def test_silent_board_gives_clear_error():
    m, s = pytest.importorskip("pty", reason="Windows has no pseudo terminals").openpty()
    with pytest.raises(DeviceError, match="firmware"):
        EspDevice(os.ttyname(s))
    os.close(m), os.close(s)


def test_missing_port_gives_clear_error():
    with pytest.raises(DeviceError, match="is gone"):
        EspDevice("/dev/ttyACM_does_not_exist")
