"""Simulated ESP32 with ESP-SDR firmware behind a pseudo terminal (protocol 6).

Imitates the quirks of the real firmware: (I, -Q) pairs, LO fs/4 below the center of the band, 5/6 divider below
2210 MHz, IQS1 and SPC1 frames with CRC32, abort through any byte. And those of the board: in spectra it sees itself.

    python tests/fake_esp32.py            # prints the name of the port and runs until Ctrl+C
"""
import os
import struct
import sys
import threading
import time
import zlib
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from esp_funk.dsp import look_spectra  # noqa: E402
from esp_funk.scene import Scene  # noqa: E402

if sys.platform == "darwin":                                # a pseudo terminal has no speed there, unlike a real port
    from serial.serialposix import PlatformSpecific
    PlatformSpecific._set_special_baudrate = lambda self, baudrate: None

RATES = {0: 80e6, 1: 40e6, 6: 16e6}
CAPS = "CAPS VERSION GPIO SPEC SPECN SPECCAPS SPECSTAT DCT RXLIMITS RX40 RX16 GAIN HWAGC IQ8 CAPPHASE"
OFF_PHASE = 770e-6                       # without CAPPHASE a real C3 starts here within the millisecond
LATENCY = 0.0008                         # the answer takes this long after the capture, as steadily as the real one


class FakeEsp32:
    def __init__(self, chip="S3", usb=True, drop_frame=None, corrupt_frame=None, stall_after=None,
                 world=False, level=0.2, late=0.3e-3):
        self.level = level                                  # strength of all transmitters in the stream
        pty, tty = (pytest.importorskip(name, reason="Windows has no pseudo terminals") for name in ("pty", "tty"))
        self.master, slave = pty.openpty()
        tty.setraw(self.master)
        tty.setraw(slave)
        self.port = os.ttyname(slave)
        self._slave = slave
        self.chip, self.usb = chip, usb
        self.drop_frame, self.corrupt_frame, self.stall_after = drop_frame, corrupt_frame, stall_after
        self.mhz, self.fofs, self.gain, self.phase = 2412, 0, "HARDWARE", OFF_PHASE
        self.scene = Scene(world=world)
        self.scene.late = late                              # the DECT pulse begins here within the millisecond
        self.rng = np.random.default_rng(4)
        self.born = time.perf_counter()
        self.log = []
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def close(self):
        self.running = False
        self.thread.join(2)
        os.close(self._slave)
        os.close(self.master)

    def lo_hz(self):
        if 1842 <= self.mhz < 2210:                         # PLL = 6/5 * LO, FOFS shifts the PLL
            return (self.mhz * 1.2e6 + self.fofs * 1e3) / 1.2
        return self.mhz * 1e6 + self.fofs * 1e3

    def _send(self, data):
        view = memoryview(data)
        while view and self.running:
            view = view[os.write(self.master, view):]

    def _ready(self, timeout):
        import select
        return bool(select.select([self.master], [], [], timeout)[0])

    def _run(self):
        buf = b""
        while self.running:
            if not self._ready(0.1):
                continue
            buf += os.read(self.master, 4096)
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                self._handle(line.decode())

    def _handle(self, line):
        self.log.append(line)
        w = line.split()
        r = "ERR command"
        if not w:
            pass
        elif w[0] == "SYNC":
            r = line
        elif line == "INFO":
            r = f"{'ESP32' if self.chip == 'ESP32' else self.chip}SDR 6 burst 16380"
        elif line == "CAPS":
            r = CAPS
        elif line == "LIMITS?":
            r = 'LIMITS {"gain":[0,82,1],"bandwidth":[13,69,1,0],"rates":[80000000,40000000,16000000],"bits":[8,10]}'
        elif line == "TRANSPORT?":
            r = "TRANSPORT USB 0" if self.usb else "TRANSPORT UART 2000000"
        elif line == "RELEASE":
            r = "OK"
        elif w[0] == "FREQ" and 100 <= int(w[1]) <= 6000:
            self.mhz, r = int(w[1]), "OK"
        elif w[0] == "BANDWIDTH" and (w[1] == "0" or 13 <= int(w[1]) <= 69) or line == "LPF AUTO":
            r = "OK"
        elif w[0] == "CAPPHASE":
            self.phase, r = float(w[2]) / 1e6 if w[1] == "FIXED" else {"OFF": OFF_PHASE, "RANDOM": None}[w[1]], "OK"
        elif w[0] == "SPEC":
            return self._spec(*map(int, w[1:]))
        elif w[0] == "GAIN":
            self.gain, r = " ".join(w[1:]), "OK"
        elif w[0] == "FOFS" and self.chip == "S3":
            r = "ERR args"
            if -1000 <= int(w[1]) <= 1000:
                self.fofs, r = int(w[1]), "OK"
        elif w[0] == "IQS" and self.chip == "S3":
            return self._iqs(*map(int, w[1:]))
        elif w[0] == "CAP16":
            return self._capture(int(w[1]), int(w[2]))
        self._send(r.encode() + b"\n")

    @staticmethod
    def _pack(z, bits, scale):
        a = np.empty(2 * len(z))
        a[0::2], a[1::2] = z.real, -z.imag                  # format on the wire: (I, -Q)
        lim = 2 ** (bits - 1) - 1
        return np.clip(np.rint(a * scale), -lim, lim).astype(np.int8 if bits == 8 else "<i2").tobytes()

    def _capture(self, n, code):
        """Captures begin on a 1 ms grid, shifted by CAPPHASE on request."""
        start = np.ceil((time.perf_counter() - self.born) * 1000) / 1000
        start += self.rng.integers(1000) / 1e6 if self.phase is None else self.phase
        data = self._pack(self.scene.looks(self.lo_hz(), RATES[code], [start], n)[0] + 0.05, 8, 128)
        planned = self.born + start + n / RATES[code] + LATENCY + 0.012
        while (rest := planned - time.perf_counter()) > 0:  # sleeping is inexact, on GitHub's Macs by more than 20 ms
            time.sleep(0 if rest < 3e-3 or sys.platform == "darwin" else rest - 3e-3)
        late = time.perf_counter() - planned
        if late > 0.3e-3:       # This computer was busy. A real board is on time, so make it late enough to be noticed.
            time.sleep(max(0, 4e-3 - late))
        self._send(b"DATA %d %08x 1000\n" % (n, zlib.crc32(data)) + data)

    def _own_lines(self, z, rate, first):
        """Interference as on a real C3: steady lines at multiples of 12 MHz, in the first look also at those of 40 MHz."""
        lo, t = self.lo_hz(), np.arange(z.shape[1]) / rate
        for step, level, looks in (12e6, 5.5e-4, len(z)), (40e6, 1.5e-3, int(first)):
            for k in range(int(np.ceil((lo - rate / 2) / step)), int((lo + rate / 2) / step) + 1):
                z[:looks] += level * np.exp(2j * np.pi * (k * step - lo) * t)
        return z

    def _spec(self, ms, stride, units, peak, code, n, stats=0):
        """Spectra from snapshots as on the ESP32-C3: one look per frame, in between the chip computes."""
        rate, every = RATES[code], n * 2.65e-6
        self._send(b"SPEC %d %d %d %d\n" % (n, rate, n, self.mhz))
        start = time.perf_counter()
        count, stopped = 0, 0
        while self.running and not (ms and count * every >= ms / 1000):
            if self._ready(0.01):
                os.read(self.master, 1)
                stopped = 1
                break
            now = time.perf_counter() - start
            t = np.arange(count, int((min(now, ms / 1000) if ms else now) / every) + 1)[:64] * every
            if not len(t):
                continue
            z = self._own_lines(self.scene.looks(self.lo_hz(), rate, t + start - self.born, n), rate, not count)
            z = np.clip(z.real, -1, 1) + 1j * np.clip(z.imag, -1, 1)        # overload
            codes = np.clip(np.rint((look_spectra(z) + 84.3) * 2), 0, 255).astype(np.uint8)
            codes = codes[:, (n // 2 - np.arange(n)) % n]   # order and mirroring as in the firmware
            for i, row in enumerate(codes):
                head = struct.pack("<4sIQIHBBHBB", b"SPC1", count, int(t[i] * rate), n, 1, 9, 60, 0,
                                   int(np.log2(n)), 2) + row.tobytes()
                blob = bytearray(head + struct.pack("<I", zlib.crc32(head)))
                if count == self.corrupt_frame:
                    blob[60] ^= 0xFF
                self._send(blob)
                count += 1
        self._send(b"SPECEND 0 0 %d %d 0 0 0 %d 0 0 %d %d\n" % (count, count * n, count, count, stopped))

    def _iqs(self, ms, dec, bits, code, shift=None, mode=0):
        if not self.usb:
            return self._send(b"ERR transport\n")
        if dec not in (64, 128, 256, 512, 1024) or bits not in (4, 8, 16):
            return self._send(b"ERR args\n")
        rate = RATES[code] / dec
        center = self.lo_hz() + (RATES[code] / 4 if mode == 2 else 0)
        self._send(b"IQS %d %d %d %d %d %d\n" % (RATES[code], dec, bits, shift, mode, self.mhz))
        per = 1024 // (bits // 4)
        frame = index = 0
        start = time.monotonic()
        while self.running and not self._ready(0):
            if self.stall_after and frame >= self.stall_after:
                self.stall_after = None
                break
            z = self.scene.render(center, rate, per)
            gain = 10 ** ((int(self.gain.split()[-1]) - 66) / 20)
            payload = self._pack(z * self.level * gain, bits, 32768 / (1 << shift))
            head = struct.pack("<IIQHBBHBB", 0x31535149, frame, index, per, bits, 0, dec, 60, shift)
            blob = bytearray(head + payload + struct.pack("<I", zlib.crc32(head + payload)))
            if frame == self.corrupt_frame:
                blob[100] ^= 0xFF
            if frame != self.drop_frame:
                self._send(blob)
            frame += 1
            index += per
            ahead = index / rate - (time.monotonic() - start)
            if ahead > 0.005:
                time.sleep(ahead)
        if self._ready(0):
            os.read(self.master, 1)
        self._send(b"IQSEND 0 0 0 0 0 0 0 0 0 0 0 1\n")


if __name__ == "__main__":
    fake = FakeEsp32(*(sys.argv[1:2] or ["S3"]))
    print(fake.port, flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        fake.close()
