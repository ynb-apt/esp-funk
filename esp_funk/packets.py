"""Reads short radio packets from a snapshot that lasts one millisecond.

Two services announce publicly and unencrypted who they are:
  * DECT base stations regularly send their identity (RFPI), protected by a 16-bit checksum.
  * Bluetooth devices advertise on 2402, 2426 and 2480 MHz, often with a name, protected by 24 bits.

Calls and connected devices are encrypted; nothing of that can be read here.
"""
import math
from dataclasses import dataclass

import numpy as np
from scipy import signal

from . import bands
from .i18n import N_, tr

DECT_RATE, DECT_SYNC = 1_152_000, "1010101010101010" + format(0xE98A, "016b")
BLE_RATE, BLE_ACCESS, BLE_CRC = 1_000_000, 0x8E89BED6, 0x555555
BLE_CHANNELS = {2_402_000_000: 37, 2_426_000_000: 38, 2_480_000_000: 39}
MAKERS = {0x004C: "Apple", 0x0006: "Microsoft", 0x0075: "Samsung", 0x00E0: "Google", 0x0087: "Garmin", 0x012D: "Sony",
          0x009E: "Bose", 0x038F: "Xiaomi", 0x027D: "Huawei", 0x0171: "Amazon", 0x00C4: "LG", 0x02E5: "Espressif",
          0x0059: "Nordic Semiconductor"}
SERVICES = {0xFD5A: "Samsung SmartTag", 0xFEED: "Tile", 0xFEEC: "Tile", 0xFE2C: "Google Fast Pair", 0xFE95: "Xiaomi",
            0xFEAA: N_("Eddystone beacon"), 0x180D: N_("Heart rate"), 0x181A: N_("Environment sensor"), 0xFE9F: "Google"}


@dataclass(frozen=True)
class Packet:
    kind: str                            # "DECT" or "Bluetooth"
    key: str                             # identity or address
    name: str                            # plain text, empty if the packet does not give one away
    detail: str = ""


def _bits(text):
    return np.array([int(c) for c in text], np.uint8)


def _lsb(value, count):
    return np.array([value >> i & 1 for i in range(count)], np.uint8)


def _number(bits):
    """Bits in the order they are sent, least significant first (Bluetooth)."""
    return int(sum(int(b) << i for i, b in enumerate(bits)))


def _find(z, rate, offset, bitrate, pattern, count):
    """Demodulates FSK, looks for the bit pattern and yields the bits that follow each match."""
    sps = rate / bitrate
    z = z * np.exp(-2j * np.pi * offset / rate * np.arange(len(z)))
    z = signal.oaconvolve(z, signal.firwin(33, 0.65 * bitrate, fs=rate), "same")
    w = int(5 * sps)
    p = np.convolve(z.real**2 + z.imag**2, np.ones(w) / w, "same")
    floor = np.percentile(p, 30)
    at = np.round((np.arange(len(pattern)) + 0.5) * sps).astype(int)
    n = len(z) - 1 - at[-1]
    if n <= 0 or p.max() < 8 * floor:
        return []
    f = np.angle(z[1:] * np.conj(z[:-1]))
    f[p[1:] < 4 * floor] = 0
    k = max(1, int(0.55 * sps))
    f = np.convolve(f, np.ones(k) / k, "same")
    rows = np.stack([f[i:i + n] for i in at])
    middle = rows.mean(0)
    want = pattern * 2.0 - 1
    want -= want.mean()
    match = np.einsum("i,ij->j", want, rows - middle) / (np.linalg.norm(rows - middle, axis=0) * np.linalg.norm(want) + 1e-9)
    out = []
    for i in signal.find_peaks(match, height=0.85, distance=int(20 * sps))[0]:
        pos = np.round(i + (np.arange(len(pattern), len(pattern) + count) + 0.5) * sps).astype(int)
        out.append((f[pos[pos < len(f)]] > middle[i]).astype(np.uint8))
    return out


# ---- DECT ----------------------------------------------------------------------------------
def dect_crc(bits):
    """R-CRC of the A-field: generator x^16+x^10+x^8+x^7+x^3+1, last bit inverted."""
    r = 0
    for b in [*bits, *[0] * 16]:
        r = r << 1 | int(b)
        if r & 0x10000:
            r ^= 0x10589
    return r ^ 1


def read_dect(z, rate, offset):
    out = []
    for bits in _find(z, rate, offset, DECT_RATE, _bits(DECT_SYNC), 64):
        if len(bits) < 64 or dect_crc(bits[:48]) != int("".join(map(str, bits[48:])), 2):
            continue
        kind = bits[0] * 4 + bits[1] * 2 + bits[2]          # type of the message in the header
        if kind in (2, 3):
            key = np.packbits(bits[8:48]).tobytes().hex(" ").upper()
            out.append(Packet("DECT", key, tr("DECT base station"), tr("Identity (RFPI) {key}", key=key)))
    return out


# ---- Bluetooth -----------------------------------------------------------------------------
def ble_whitening(channel, count):
    s = [1] + [channel >> (5 - i) & 1 for i in range(6)]
    out = np.empty(count, np.uint8)
    for i in range(count):
        out[i] = s[6]
        s = [s[6], *s[:6]]
        s[4] ^= s[0]
    return out


def ble_crc(bits):
    s = [BLE_CRC >> i & 1 for i in range(24)]
    for b in bits:
        x = s[23] ^ int(b)
        s = [x, *s[:23]]
        for t in (1, 3, 4, 6, 9, 10):
            s[t] ^= x
    return np.array(s[::-1], np.uint8)


WHITE = {c: ble_whitening(c, 8 * 42) for c in BLE_CHANNELS.values()}


def describe_ble(data):
    """Name and maker from the advertising data: (name, details)."""
    name, facts, i = "", [], 0
    while i + 1 < len(data) and data[i]:
        kind, body = data[i + 1], data[i + 2:i + 1 + data[i]]
        if kind in (8, 9):
            name = "".join(c for c in body.decode("utf-8", "replace") if c.isprintable()).strip()
        elif kind == 0xFF and len(body) >= 2:
            maker = int.from_bytes(body[:2], "little")
            facts.append(MAKERS.get(maker, tr("Maker {code}", code=f"{maker:#06x}")))
        elif kind in (2, 3, 0x16) and len(body) >= 2:
            service = SERVICES.get(int.from_bytes(body[:2], "little"))
            facts += [tr(service)] if service else []
        i += 1 + data[i]
    return name, ", ".join(dict.fromkeys(facts))


def read_ble(z, rate, offset, channel):
    out = []
    pattern = np.concatenate([_bits("01010101"), _lsb(BLE_ACCESS, 32)])
    for bits in _find(z, rate, offset, BLE_RATE, pattern, 8 * 42):
        bits = bits ^ WHITE[channel][:len(bits)]
        size = _number(bits[8:16]) if len(bits) >= 16 else 0
        end = 16 + 8 * size
        if not 6 <= size <= 37 or len(bits) < end + 24 or np.any(ble_crc(bits[:end]) != bits[end:end + 24]):
            continue
        kind = _number(bits[:4])
        if kind not in (0, 2, 4, 6):                        # only advertisements, no requests to other devices
            continue
        body = np.packbits(bits[16:end], bitorder="little").tobytes()
        name, detail = describe_ble(body[6:])
        out.append(Packet("Bluetooth", body[5::-1].hex(":"), name, detail))
    return out


def reader(freq_hz):
    """Suitable reader for this frequency: function(z, rate, offset) or None."""
    if bands.group_at(freq_hz) == "dect":
        return read_dect
    for f, channel in BLE_CHANNELS.items():
        if abs(freq_hz - f) < 0.6e6:
            return lambda z, rate, offset: read_ble(z, rate, offset + f - freq_hz, channel)
    return None


# ---- Sending (for practice mode and tests) -------------------------------------------------
class Burst:
    """One FSK packet: phase and envelope at arbitrary times since its start."""

    STEPS = 16

    def __init__(self, bits, bitrate):
        self.length = len(bits) / bitrate
        x = np.repeat(np.asarray(bits) * 2.0 - 1, self.STEPS)
        g = signal.windows.gaussian(3 * self.STEPS, self.STEPS * math.sqrt(math.log(2)) / (2 * math.pi * 0.5))
        x = np.convolve(np.pad(x, 2 * self.STEPS, "edge"), g / g.sum(), "same")[2 * self.STEPS:-2 * self.STEPS]
        self.phase = np.concatenate([[0], np.cumsum(x)]) * math.pi / 2 / self.STEPS
        self.rate = bitrate * self.STEPS

    def __call__(self, t):
        edge = np.clip(np.minimum(t, self.length - t) / 4e-6, 0, 1)
        return (0.5 - 0.5 * np.cos(np.pi * edge)) * np.exp(1j * np.interp(t * self.rate, np.arange(len(self.phase)),
                                                                         self.phase))


def dect_burst(rfpi, seed=0):
    a = np.concatenate([_bits("01101100"), np.unpackbits(np.frombuffer(bytes.fromhex(rfpi), np.uint8))])
    crc = _bits(format(dect_crc(a), "016b"))
    speech = np.random.default_rng(seed).integers(0, 2, 328)
    return Burst(np.concatenate([_bits(DECT_SYNC), a, crc, speech]), DECT_RATE)


def ble_burst(address, name, maker, channel):
    text = name.encode()
    data = bytes([len(text) + 1, 9]) + text + bytes([5, 0xFF]) + maker.to_bytes(2, "little") + b"\1\2"
    body = bytes.fromhex(address.replace(":", ""))[::-1] + data
    head = bytes([0x40, len(body)])
    bits = np.unpackbits(np.frombuffer(head + body, np.uint8), bitorder="little")
    bits = np.concatenate([bits, ble_crc(bits)])
    bits ^= WHITE[channel][:len(bits)]
    return Burst(np.concatenate([_bits("01010101"), _lsb(BLE_ACCESS, 32), bits]), BLE_RATE)
