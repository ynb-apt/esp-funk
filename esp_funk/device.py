"""Connection to an ESP32 running the ESP-SDR firmware (protocol: docs/protocol.md in the esp-sdr project).

Three ways of receiving:
  * stream    - gapless I/Q at 62.5 to 250 kS/s (only ESP32-S3 on its native USB port)
  * spectra   - the board does the math itself: 170 to 1500 short looks per second, depending on resolution
  * snapshots - single captures of the raw samples, about 1 ms long at most

All samples come out as complex64, full scale = 1.0, frequencies above the center = positive.
"""
import errno
import random
import re
import struct
import time
import zlib

import numpy as np

from .i18n import N_, tr

IF_KHZ = 4000                    # the LO sits fs/4 below the wanted frequency (IQS mode 2 at 16 MS/s)
IQ_RATES = {250000: (64, 8), 125000: (128, 16), 62500: (256, 16)}   # rate -> (decimation, bits)
WIDE_RATES = {80_000_000: 0, 40_000_000: 1, 32_000_000: 7, 20_000_000: 2, 16_000_000: 6}   # rate -> rate code
HEADER = struct.Struct("<IIQHBBHBB")
MAX_PAYLOAD = 1024
# Receiving ranges in MHz, measured by the authors of the firmware (docs/rx-controls.md) and on our own C3
RANGES = {"ESP32-C3": (1850, 2800), "ESP32-S3": (1850, 2800), "ESP32-S2": (1850, 2800), "ESP32-C2": (1850, 2900),
          "ESP32": (1850, 2880), "ESP32-C6": (1900, 2880), "ESP32-C61": (2200, 2880), "ESP32-C5": (2200, 2680),
          "ESP32-S31": (2150, 2880), "ESP32-H2": (2300, 2680)}
LOST = N_("The connection to the board was lost. Is the cable still plugged in?")


class DeviceError(Exception):
    pass


class NoFirmware(DeviceError):
    pass


def lo_plan(lo_khz):
    """Splits an LO frequency into FREQ (whole MHz) and FOFS (kHz). Returns mhz, fofs, true LO in Hz.

    Between 1842 and 2209 MHz the chip divides the PLL by 6/5. FOFS shifts the PLL *before* this divider,
    so the offset has to be multiplied by 6/5 there.
    """
    mhz = int(round(lo_khz / 1000))
    delta = lo_khz - mhz * 1000
    ratio = 1.2 if 1842 <= mhz < 2210 else 1.0
    fofs = int(round(delta * ratio))
    return mhz, fofs, mhz * 1e6 + fofs * 1e3 / ratio


def decode_pairs(payload, bits, scale):
    """The firmware sends (I, -Q); this turns it back into I + jQ."""
    a = np.frombuffer(payload, np.int8 if bits == 8 else "<i2").astype(np.float32) * scale
    return (a[0::2] - 1j * a[1::2]).astype(np.complex64)


class IqParser:
    """Finds valid IQS1 frames in the byte stream. feed() yields tuples (lost samples, samples)."""

    def __init__(self, decimation):
        self.buf = bytearray()
        self.decimation = decimation
        self.next_index = None
        self.fresh = True
        self.crc_errors = 0
        self.lost = 0
        self.ended = False

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            i = self.buf.find(b"IQS1")
            if i < 0:
                if re.search(rb"IQSEND [^\n]*\n", self.buf):
                    self.ended = True
                del self.buf[:max(0, len(self.buf) - 200)]
                return out
            if len(self.buf) < i + HEADER.size:
                del self.buf[:i]
                return out
            _, frame, index, n, bits, _flags, dec, _gain, shift = HEADER.unpack_from(self.buf, i)
            size = n * bits // 4
            if bits not in (8, 16) or size > MAX_PAYLOAD or shift > 24:
                del self.buf[:i + 4]
                continue
            total = HEADER.size + size + 4
            if len(self.buf) < i + total:
                del self.buf[:i]
                return out
            blob = bytes(self.buf[i:i + total])
            if zlib.crc32(blob[:-4]) != struct.unpack("<I", blob[-4:])[0]:
                self.crc_errors += 1
                del self.buf[:i + 4]
                continue
            del self.buf[:i + total]
            if self.fresh and (frame != 0 or dec != self.decimation):
                continue                                    # rest of an old stream
            self.fresh = False
            gap = 0 if self.next_index is None else max(0, index - self.next_index)
            self.next_index = index + n
            self.lost += gap
            out.append((gap, decode_pairs(blob[HEADER.size:-4], bits, (1 << shift) / 32768.0)))


class SpecParser:
    """Finds SPC1 frames in the byte stream. One frame is the spectrum of one look."""

    def __init__(self, rate, bins):
        self.rate, self.bins, self.size = rate, bins, 32 + bins
        self.crc_errors = 0
        self.ended = False
        # natural FFT order and a mirrored axis, because the firmware computes (I, -Q)
        self.order = (bins // 2 - np.arange(bins)) % bins

    def feed(self, buf):
        """Takes all complete frames out of the buffer: [(sample index, bytes)], without the very first look."""
        out = []
        while True:
            i = buf.find(b"SPC1")
            end = buf.find(b"SPECEND")
            if 0 <= end and (i < 0 or end < i):
                stop = buf.find(b"\n", end)
                if stop >= 0:
                    del buf[:stop + 1]
                    self.ended = True
                return out
            if i < 0:
                del buf[:max(0, len(buf) - 8)]
                return out
            if len(buf) < i + self.size:
                del buf[:i]
                return out
            blob = bytes(buf[i:i + self.size])
            if zlib.crc32(blob[:-4]) != struct.unpack("<I", blob[-4:])[0]:
                self.crc_errors += 1
                del buf[:i + 4]
                continue
            del buf[:i + self.size]
            number, start = struct.unpack_from("<IQ", blob, 4)
            if number:                                      # look 0 shows lines of the crystal, multiples of 40 MHz,
                out.append((start, blob[28:-4]))            # that are gone in all later ones (measured on a C3)

    def collect(self, rows):
        if not rows:
            return np.empty(0), np.empty((0, self.bins), np.float32)
        codes = np.frombuffer(b"".join(b for _, b in rows), np.uint8).reshape(-1, self.bins)
        db = codes[:, self.order].astype(np.float32) / 2 - 84.3
        # The center holds what the receiver itself leaves behind: bridge it
        c = self.bins // 2
        k = 2 if self.bins < 1024 else 3
        db[:, c - k + 1:c + k] = np.maximum(db[:, [c - k]], db[:, [c + k]])
        return np.array([i for i, _ in rows], float) / self.rate, db


class EspDevice:
    def __init__(self, port):
        import serial
        try:
            self.ser = serial.Serial(port, 2_000_000, timeout=0.05, write_timeout=2)
        except (serial.SerialException, OSError) as e:
            # Windows gives no error number, and there "access denied" means that someone else has the port open
            why = e.errno or next((n for word, n in (("PermissionError", errno.EBUSY), ("FileNotFound", errno.ENOENT))
                                   if word in str(e)), None)
            raise DeviceError({
                errno.EACCES: tr("No access to {port}. On Linux your user has to be in the group “dialout” (Arch: “uucp”). "
                                "In a terminal: sudo usermod -aG dialout $USER, then log in again.", port=port),
                errno.EBUSY: tr("{port} is being used by another program.", port=port),
                errno.ENOENT: tr("{port} is gone. Is the cable still plugged in?", port=port),
            }.get(why, tr("{port} cannot be opened: {error}", port=port, error=e))) from e
        self.buf = bytearray()
        self.parser = None
        self.dc = 0j
        self.ppm = 0.0                                      # error of the crystal on the board
        self.usable = 0.0                                   # usable width behind the analog filter in Hz
        self.spec = None
        try:
            self._identify()
        except BaseException:
            self.ser.close()
            raise

    # ---- Lines and binary data -------------------------------------------------------------
    def _write(self, line):
        try:
            self.ser.write(line.encode() + b"\n")
        except OSError as e:
            raise DeviceError(tr(LOST)) from e

    def _fill(self):
        try:
            data = self.ser.read(max(1, min(65536, self.ser.in_waiting)))
        except (OSError, TypeError) as e:
            raise DeviceError(tr(LOST)) from e
        self.buf += data
        return data

    def _line(self, timeout=2.0):
        end = time.monotonic() + timeout
        while True:
            i = self.buf.find(b"\n")
            if i >= 0:
                line = self.buf[:i].decode("ascii", "replace").strip()
                del self.buf[:i + 1]
                return line
            if time.monotonic() > end:
                raise DeviceError(tr("The ESP32 does not answer."))
            self._fill()

    def _exact(self, n, timeout):
        end = time.monotonic() + timeout
        while len(self.buf) < n:
            if time.monotonic() > end:
                raise DeviceError(tr("The transfer was incomplete."))
            self._fill()
        data = bytes(self.buf[:n])
        del self.buf[:n]
        return data

    def command(self, line, timeout=2.0):
        self._write(line)
        return self._line(timeout)

    def _expect_ok(self, line):
        answer = self.command(line)
        if answer.startswith("ERR"):
            raise DeviceError(tr("The ESP32 refuses “{line}”: {answer}", line=line, answer=answer))
        return answer

    def sync(self, timeout=6.0):
        """Gets host and firmware back in step after a reset, an abort or a running stream."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            nonce = str(random.randrange(10**7, 10**8))
            want = f"SYNC {nonce}\n".encode()
            self._write("")                                 # ends a running stream
            self._write(f"SYNC {nonce}")
            step = time.monotonic() + 1.0
            while time.monotonic() < step:
                self._fill()
                i = self.buf.find(want)
                if i >= 0:
                    del self.buf[:i + len(want)]
                    self.parser = None
                    self.spec = None
                    return
                del self.buf[:max(0, len(self.buf) - 4096)]
        raise NoFirmware(tr("No ESP-SDR firmware found. Is it on the board, and is the cable in the right USB port?"))

    # ---- Properties ------------------------------------------------------------------------
    def _identify(self):
        self.sync()
        info = self.command("INFO")
        m = re.match(r"(\S+)SDR (\d+) burst (\d+)", info)
        if not m:
            raise DeviceError(tr("Unexpected answer: {answer}", answer=repr(info)))
        self.chip = "ESP32" if m[1] in ("ESP32", "ESP") else f"ESP32-{m[1]}"
        self.max_samples = int(m[3])
        self.caps = self.command("CAPS").split()[1:]
        limits = self.command("LIMITS?")
        g = re.search(r'"gain":\[(\d+),(\d+)', limits)
        self.gain_range = (int(g[1]), int(g[2])) if g else (0, 82)
        b = re.search(r'"bandwidth":\[(\d+),(\d+)', limits)
        self.filter_range = (int(b[1]), int(b[2])) if b else None
        r = re.search(r'"rates":\[([\d.,e+ ]+)\]', limits)
        self.range = tuple(x * 1e6 for x in RANGES.get(self.chip, (1850, 2880)))
        have = {round(float(x)) for x in r[1].split(",")} if r else set(WIDE_RATES)
        self.wide_rates = [x for x in WIDE_RATES if x in have] or [80_000_000]
        self.pulse_rate = next((x for x in (16_000_000, 20_000_000) if x in self.wide_rates), self.wide_rates[-1])
        self.usb = "USB" in self.command("TRANSPORT?")
        # Deliberately invalid arguments: "ERR args" means that command and transport are supported.
        self.can_listen = self.command("IQS 0 0 0 0") == "ERR args"

    def _true(self, hz):
        return hz * (1 + self.ppm * 1e-6)

    def set_gain(self, gain):
        lo, hi = self.gain_range
        self._expect_ok(f"GAIN MANUAL {min(hi, max(lo, int(gain)))}")

    # ---- Stream ----------------------------------------------------------------------------
    def start_iq(self, freq_hz, rate, gain, headroom=False):
        """Starts the stream and returns the true center frequency.

        At 8 bits only a part of the level range fits into a sample. headroom moves that part up as far as
        possible; then less gain helps against overload.
        """
        if not self.can_listen:
            raise DeviceError(tr("Continuous reception only works with an ESP32-S3 on its native USB port."))
        dec, bits = IQ_RATES[rate]
        mhz, fofs, lo = lo_plan(freq_hz / (1 + self.ppm * 1e-6) / 1e3 - IF_KHZ)
        self._expect_ok(f"FREQ {mhz}")
        self._expect_ok(f"FOFS {fofs}")
        self.set_gain(gain)
        self.command("LPF AUTO")                            # analog filter as shipped
        # 8 bits: shift less at low gain, so that the noise stays above 1 LSB
        shift = 0 if bits == 16 else 4 if headroom else max(0, min(4, round(4 - (60 - gain) / 6)))
        self.ceiling = 1.0 if bits == 16 else 127 * 2**shift / 32768    # largest value that can be represented
        self.narrow = bits == 8 and shift < 4               # headroom would raise it
        answer = self.command(f"IQS 0 {dec} {bits} 6 {shift} 2")
        if not answer.startswith("IQS "):
            raise DeviceError(tr("The stream does not start: {answer}", answer=answer))
        self.parser = IqParser(dec)
        self.last_data = time.monotonic()
        self.dc = None
        return self._true(lo + IF_KHZ * 1e3)

    def read_iq(self):
        """Returns the next samples; gaps are filled with zeros so that the timing stays right."""
        self._fill()
        frames = self.parser.feed(bytes(self.buf))
        self.buf.clear()
        now = time.monotonic()
        if frames:
            self.last_data = now
        elif self.parser.ended or now - self.last_data > 2.5:
            raise TimeoutError("the stream broke off")
        parts = []
        for gap, z in frames:
            if gap:
                parts.append(np.zeros(min(gap, 250_000), np.complex64))
            mean = complex(z.mean())
            self.dc = mean if self.dc is None else 0.98 * self.dc + 0.02 * mean
            parts.append(z - np.complex64(self.dc))
        return np.concatenate(parts) if parts else np.empty(0, np.complex64)

    def stop_iq(self):
        if self.parser:
            self.sync()

    # ---- Snapshots -------------------------------------------------------------------------
    def _filter(self, rate):
        """Analog filter to match the width: wide open at 80 MS/s, otherwise tight enough against aliases.

        At 40 and 16 MS/s some chips simply leave out samples; whatever the filter then lets through outside
        the bandwidth shows up in the wrong place.
        """
        if self.filter_range:
            lo, hi = self.filter_range
            mhz = 0 if rate >= 80_000_000 else min(hi, max(lo, int(0.8 * rate / 1e6)))
            self._expect_ok(f"BANDWIDTH {mhz}")
            self.usable = min(rate, 1.3e6 * hi if mhz == 0 else 0.85e6 * mhz)
        else:
            self.usable = 0.8 * rate

    def set_phase(self, us):
        """Starts snapshots `us` microseconds after the board's 1 ms grid. Returns False if that is impossible.

        Even zero has to be set explicitly: without CAPPHASE the board starts at a different, unknown point of
        the millisecond (measured on a C3: about 230 µs before the grid).
        """
        if "CAPPHASE" not in self.caps:
            return False
        self._expect_ok(f"CAPPHASE FIXED {us}")
        return True

    def tune(self, freq_hz):
        """Only retunes, everything else stays. Returns the true center."""
        mhz = int(round(freq_hz / (1 + self.ppm * 1e-6) / 1e6))
        self._expect_ok(f"FREQ {mhz}")
        return self._true(mhz * 1e6)

    def start_wide(self, freq_hz, rate, gain):
        if self.can_listen:
            self._expect_ok("FOFS 0")
        center = self.tune(freq_hz)
        self.set_gain(gain)
        self._filter(rate)
        self.set_phase(0)
        return center

    def snapshot(self, rate, samples=16380):
        n = min(samples, self.max_samples)
        sent = time.perf_counter()
        answer = self.command(f"CAP16 {n} {WIDE_RATES[rate]}", timeout=3)
        self.stamp = time.perf_counter()                    # for the pulse view
        self.took = self.stamp - sent
        parts = answer.split()
        if len(parts) != 4 or parts[0] != "DATA":
            raise DeviceError(tr("The capture failed: {answer}", answer=answer))
        n = int(parts[1])
        data = self._exact(2 * n, timeout=4)
        if zlib.crc32(data) != int(parts[2], 16):
            return None                                     # a single transmission error
        z = decode_pairs(data, 8, 1 / 128)
        return z - z.mean()

    # ---- Spectra computed by the board itself ----------------------------------------------
    def start_spectra(self, freq_hz, rate, gain, bins):
        """Starts hundreds of short looks per second: on a C3 about 360 with 1024 or 1500 with 256 points."""
        center = self.start_wide(freq_hz, rate, gain)
        self._spectra(rate, bins, 0)
        return center

    def _spectra(self, rate, bins, ms):
        answer = self.command(f"SPEC {ms} 1 1 1 {WIDE_RATES[rate]} {bins}")
        if not answer.startswith("SPEC "):
            raise DeviceError(tr("The board delivers no spectrum: {answer}", answer=answer))
        self.spec = SpecParser(rate, bins)
        self.last_data = time.monotonic()

    def read_spectra(self, wait=0.03):
        """Collects for about `wait` seconds: (times in s, levels in dBFS as a matrix looks x points)."""
        end = time.monotonic() + wait
        rows = []
        while time.monotonic() < end and not self.spec.ended:
            self._fill()
            rows += self.spec.feed(self.buf)
        now = time.monotonic()
        if rows:
            self.last_data = now
        elif self.spec.ended or now - self.last_data > 2.5:
            raise TimeoutError("the spectrum broke off")
        return self.spec.collect(rows)

    def stop_spectra(self):
        if self.spec:
            self.sync()

    def sweep_step(self, freq_hz, rate, bins, ms):
        """One step of the panorama: retune and watch for `ms` milliseconds."""
        center = self.tune(freq_hz)
        self._spectra(rate, bins, ms)
        rows, end = [], time.monotonic() + ms / 1e3 + 3
        while not self.spec.ended:
            if time.monotonic() > end:
                raise DeviceError(tr("The board no longer answers."))
            self._fill()
            rows += self.spec.feed(self.buf)
        found = self.spec.collect(rows)
        self.spec = None
        return center, found[1]

    def close(self):
        try:
            if self.parser or self.spec:
                self._write("")
                time.sleep(0.05)
                self.ser.reset_input_buffer()
            self._write("RELEASE")
        except (DeviceError, OSError):
            pass
        self.ser.close()


def list_ports():
    """Serial ports that look like an ESP32 board: [(port, description, serial number)]."""
    from serial.tools import list_ports as lp
    known = {0x303A: "ESP32", 0x10C4: "USB-UART CP210x", 0x1A86: "USB-UART CH34x",
             0x0403: "USB-UART FTDI", 0x067B: "USB-UART PL2303"}
    return [(p.device, known[p.vid], p.serial_number or p.device) for p in sorted(lp.comports()) if p.vid in known]
