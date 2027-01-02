"""Who transmits where? Band plans between 1.85 and 2.9 GHz, tips for exploring, and names for signals."""
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QLocale

from .i18n import N_, tr
from .look import num

F_MIN, F_MAX = 1_846e6, 2_900e6          # the PLL of most chips locks onto any frequency in between
ADVERTISING = {37: 2_402e6, 38: 2_426e6, 39: 2_480e6}           # Bluetooth channels
HOPPING = 2_400e6, 2_483.5e6                                    # Bluetooth and Wi-Fi
TINT = {"tower": "#6ea8ff", "phone": "#4bd0c0", "dect": "#ffb000", "wifi": "#c58bff", "ham": "#7fdc6a",
        "space": "#8c8c8c", "radar": "#ff7a6b", "other": "#8c8c8c"}


@dataclass(frozen=True)
class Region:
    name: str
    plan: list                           # (from, to, short name, long name, group) in MHz
    dect: dict                           # channel -> center in Hz
    wifi: range                          # channels in use
    towers: tuple                        # ((label, MHz), ...) where the tips lead
    phones: tuple
    ham: float
    quiet: tuple                         # Hz, hardly anyone transmits here


REGIONS = {
    "eu": Region(N_("Europe"), [
        (1805, 1880, N_("Cell towers"), N_("Mobile band 3, tower to phone"), "tower"),
        (1880, 1900, "DECT", N_("Cordless phones (DECT)"), "dect"),
        (1900, 1910, N_("Railway"), N_("Railway radio, being introduced"), "other"),
        (1920, 1980, N_("Phones"), N_("Mobile band 1, phone to tower"), "phone"),
        (1980, 2010, N_("Satellite"), N_("Satellite service, Earth to satellite"), "space"),
        (2025, 2110, N_("Space"), N_("Space operations, Earth to satellite"), "space"),
        (2110, 2170, N_("Cell towers"), N_("Mobile band 1, tower to phone"), "tower"),
        (2170, 2200, N_("Satellite"), N_("Satellite service, satellite to Earth"), "space"),
        (2200, 2300, N_("Space"), N_("Space operations, satellite to Earth"), "space"),
        (2300, 2320, N_("Radio cameras"), N_("Wireless cameras, in some countries mobile band 40"), "other"),
        (2320, 2400, N_("Amateur radio"), N_("Amateur radio 13 cm, also wireless cameras or mobile band 40"), "ham"),
        (2400, 2483.5, N_("Wi-Fi · Bluetooth"), N_("Wi-Fi, Bluetooth, Zigbee, microwave ovens"), "wifi"),
        (2483.5, 2500, N_("Satellite"), N_("Satellite phones, satellite to Earth"), "space"),
        (2500, 2570, N_("Phones"), N_("Mobile band 7, phone to tower"), "phone"),
        (2570, 2620, N_("Mobile"), N_("Mobile band 38, both directions"), "tower"),
        (2620, 2690, N_("Cell towers"), N_("Mobile band 7, tower to phone"), "tower"),
        (2700, 2900, N_("Radar"), N_("Airport radar"), "radar"),
    ], {n: 1_897_344_000 - 1_728_000 * n for n in range(10)}, range(1, 14),
        ((3, 1860.0), (1, 2140.0), (7, 2655.0)), ((1, 1950.0), (7, 2535.0)), 2320.2, (2015e6, 2245e6, 2285e6)),
    "na": Region(N_("North America"), [
        (1850, 1915, N_("Phones"), N_("Mobile band 2/25 (PCS), phone to tower"), "phone"),
        (1920, 1930, "DECT", N_("Cordless phones (DECT 6.0)"), "dect"),
        (1930, 1995, N_("Cell towers"), N_("Mobile band 2/25 (PCS), tower to phone"), "tower"),
        (1995, 2020, N_("Cell towers"), N_("Mobile band 70 (AWS), tower to phone"), "tower"),
        (2025, 2110, N_("TV links"), N_("Links of TV crews, space operations"), "other"),
        (2110, 2200, N_("Cell towers"), N_("Mobile band 66 (AWS), tower to phone"), "tower"),
        (2200, 2290, N_("Space"), N_("Space operations, satellite to Earth"), "space"),
        (2300, 2305, N_("Amateur radio"), N_("Amateur radio 13 cm"), "ham"),
        (2305, 2320, N_("Phones"), N_("Mobile band 30 (WCS), phone to tower"), "phone"),
        (2320, 2345, N_("Satellite radio"), N_("Satellite radio (SiriusXM)"), "space"),
        (2345, 2360, N_("Cell towers"), N_("Mobile band 30 (WCS), tower to phone"), "tower"),
        (2360, 2390, N_("Telemetry"), N_("Aircraft telemetry, medical sensors"), "other"),
        (2390, 2400, N_("Amateur radio"), N_("Amateur radio 13 cm"), "ham"),
        (2400, 2483.5, N_("Wi-Fi · Bluetooth"), N_("Wi-Fi, Bluetooth, Zigbee, microwave ovens"), "wifi"),
        (2483.5, 2495, N_("Satellite"), N_("Satellite phones, satellite to Earth"), "space"),
        (2496, 2690, N_("Mobile"), N_("Mobile band 41, in Canada band 7"), "tower"),
        (2700, 2900, N_("Radar"), N_("Airport and weather radar"), "radar"),
    ], {n: 1_881_792_000 + 1_728_000 * n for n in range(23, 28)}, range(1, 12),
        ((2, 1960.0), (66, 2140.0), (41, 2593.0)), ((2, 1880.0), (41, 2593.0)), 2304.1, (2060e6, 2245e6, 2285e6)),
}
region, here = "eu", REGIONS["eu"]


def use(key):
    """Switches the band plan."""
    global region, here
    region = key if key in REGIONS else "eu"
    here = REGIONS[region]


def system():
    """The region that fits the country set in the operating system."""
    c = QLocale.Country
    home = (c.UnitedStates, c.Canada, c.Mexico, c.PuertoRico)
    return "na" if QLocale.system().territory() in home else "eu"


@dataclass(frozen=True)
class Tip:
    title: str
    text: str
    targets: list                        # [(label, MHz), ...]
    view: str = "wide"
    mode: str = "AM"
    bandwidth: float = 50_000


def tips():
    phones = next(b for b in here.plan if b[4] == "dect")
    base = sorted(here.dect.values())[len(here.dect) // 2 + 1]
    band = lambda spots: [(tr("Band {n}", n=n), f) for n, f in spots]  # noqa: E731
    return [
        Tip(tr("Cordless phones"),
            tr("Even when idle, a DECT base station sends a short pulse 100 times per second. Look for blinking dashes in "
               "the spectrum, then examine them under “Pulses”. Calls are encrypted."),
            [(f"{phones[0]}–{phones[1]} MHz", base / 1e6)]),
        Tip(tr("Wi-Fi"),
            tr("Every router announces itself about ten times per second. Start a download, and the ticking turns into a "
               "rattle and the single stripes into a wide block."),
            [(tr("Channel {n}", n=n), 2407.0 + 5 * n) for n in (1, 6, 11)]),
        Tip(tr("Bluetooth"),
            tr("Headphones, watches and trackers advertise on three fixed frequencies. Connected devices hop through the "
               "whole band up to 1600 times per second: lots of small dots in the waterfall."),
            [(f"{f / 1e6:.0f}", f / 1e6) for f in ADVERTISING.values()]),
        Tip(tr("Cell towers"),
            tr("Wide, permanent blocks with sharp edges, one per network and frequency. The data is encrypted; in AM it "
               "sounds like noise with a beat in it."), band(here.towers)),
        Tip(tr("Your own phone"),
            tr("Put the phone next to the board, switch off Wi-Fi and upload a photo. If it is using one of these bands "
               "right now, it lights up here."), band(here.phones)),
        Tip(tr("Microwave oven"),
            tr("A running oven interferes broadly around 2450 MHz and pulses in step with the mains. Under “Listen” you "
               "can hear it hum."), [("2455 MHz", 2455.0)]),
        Tip(tr("Amateur radio"),
            tr("Here you find real speech and real Morse code, but rarely, and weak. Without a directional antenna and an "
               "amplifier there is usually nothing. Everyone may listen."),
            [(f"{num(here.ham, 1)} MHz", here.ham)], "listen", "USB", 2_700),
        Tip(tr("Airport radar"),
            tr("Near large airports: a short burst of pulses every four to five seconds, whenever the antenna sweeps "
               "past."), [("2750 MHz", 2750.0), ("2800 MHz", 2800.0)]),
    ]


def dect_channel(hz, reach=0.87e6):
    """(channel number, center) of the nearest DECT channel, or None."""
    n, mid = min(here.dect.items(), key=lambda x: abs(x[1] - hz))
    return (n, float(mid)) if abs(hz - mid) <= reach else None


def band_at(hz):
    return next((b for b in here.plan if b[0] * 1e6 <= hz < b[1] * 1e6), None)


def group_at(hz):
    band = band_at(hz)
    return band[4] if band else ""


def _advertising(hz, reach):
    return next((n for n, f in ADVERTISING.items() if abs(hz - f) <= reach), None)


def channel_name(hz):
    """Name of the channel that is centered on this frequency, or an empty string."""
    group = group_at(hz)
    if group == "dect" and dect_channel(hz):
        return tr("DECT channel {n}", n=dect_channel(hz)[0])
    if group == "wifi":
        n = _advertising(hz, 0.6e6)
        if n:
            return tr("Bluetooth LE, channel {n}", n=n)
        n = round((hz / 1e6 - 2407) / 5)
        if n in here.wifi and abs(hz / 1e6 - 2407 - 5 * n) <= 0.6:
            return tr("Wi-Fi channel {n}", n=n)
    return ""


def describe(hz):
    """One line: who can be expected on this frequency?"""
    band, channel = band_at(hz), channel_name(hz)
    if not band:
        return tr("No known service")
    if not channel:
        return tr(band[3])
    if band[4] == "dect":
        return tr("{service}, channel {n}", service=tr(band[3]), n=dect_channel(hz)[0])
    return channel if _advertising(hz, 0.6e6) else tr("{channel}, also Bluetooth", channel=channel)


def short_name(hz):
    """Short name for a bookmark."""
    band = band_at(hz)
    return channel_name(hz) or (tr(band[2]) if band else tr("Unknown"))


def snap(hz, reach=0.9e6):
    """Moves a frequency to the nearest channel center if one is at most `reach` away."""
    spots = list(ADVERTISING.values())
    if group_at(hz) == "dect":
        spots += map(float, here.dect.values())
    if group_at(hz) == "wifi":
        spots += [2_407e6 + 5e6 * n for n in here.wifi]
    best = min(spots, key=lambda f: abs(f - hz))
    return best if abs(best - hz) <= reach else hz


def channel_width(hz):
    """Usual width of a channel at this point, for level, sound and marker."""
    group = group_at(hz)
    if group == "wifi" and any(abs(hz - f) < 0.6e6 for f in range(2_412_000_000, 2_473_000_000, 5_000_000)):
        return 16e6
    return {"dect": 1.2e6, "wifi": 1.2e6, "tower": 4.5e6, "phone": 4.5e6}.get(group, 1e6)


def auto_step(view, mode, hz):
    """Sensible step for the arrow keys."""
    if view == "listen":
        return {"CW": 50, "USB": 100, "LSB": 100, "NFM": 12_500, "WFM": 50_000}.get(mode, 5_000)
    if dect_channel(hz, 0.96e6):
        return 1_728_000
    return 5_000_000 if view == "panorama" else 1_000_000 if group_at(hz) == "wifi" else 500_000


@dataclass(frozen=True)
class Signal:
    low: float
    high: float
    peak: float                          # dB above noise
    name: str
    busy: float | None = None            # share of the time in which it transmits
    at: float = 0.0                      # the best place to hear and measure it

    @property
    def center(self):
        return (self.low + self.high) / 2


def name_signal(low, high):
    mid, width = (low + high) / 2, (high - low) / 1e6
    band, group = band_at(mid), group_at(mid)
    if group == "wifi" and width > 28:
        return tr("Wi-Fi and Bluetooth, several channels")
    if group == "dect":
        dect = dect_channel(mid)
        return tr("DECT phone, channel {n}", n=dect[0]) if dect and width < 3 else tr("DECT phones")
    if group == "wifi":
        if width > 9:
            return tr("Wi-Fi, about channel {n}", n=min(here.wifi[-1], max(1, round((mid / 1e6 - 2407) / 5))))
        n = _advertising(mid, 1.2e6)
        return tr("Bluetooth LE, channel {n}", n=n) if n and width < 4 else tr("Bluetooth or similar")
    if group == "tower":
        return tr("Cell tower") if width > 2 else tr("Cell tower (part)")
    if group == "phone":
        return tr("Phone nearby")
    return tr(band[3]) if band else tr("Unknown")


def _own_line(hz):
    """The board itself makes narrow, steady lines at multiples of 40 MHz (crystal) and 12 MHz (USB)."""
    return np.min([np.abs(hz - np.round(hz / f) * f) for f in (40e6, 12e6)], axis=0) < 0.3e6


def find_signals(freqs, db, busy=None, known=(), threshold=8.0, limit=30):
    """Looks for connected signals in a spectrum (dB above noise), strongest first.

    `busy` is the share of looks with a signal. Interference made by the board and aliases (strong transmitters
    show up a second time, weaker and 80 MHz away) are left out.
    """
    ok = np.isfinite(db)
    if ok.sum() < 20:
        return []
    f, x = np.asarray(freqs)[ok], np.asarray(db)[ok]
    use, own = None if busy is None else np.asarray(busy)[ok], _own_line(f)
    df = float(np.median(np.diff(f)))
    x = x - np.percentile(x, 30)
    hopping = x[(f >= HOPPING[0]) & (f <= HOPPING[1])].max(initial=-np.inf)
    fine = f[-1] - f[0] < 2e6                               # narrow picture: single stations instead of services
    join = 3e3 if fine else 0.4e6
    d = np.diff((x > threshold).astype(int), prepend=0, append=0)
    groups = []
    for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
        gap = (a - groups[-1][1]) * df if groups else np.inf
        wide = groups and (groups[-1][1] - groups[-1][0]) * df > 2e6 and (b - a) * df > 1e6
        if gap <= max(join, 2 * df) or (wide and gap <= 1.5e6):
            groups[-1][1] = b
        else:
            groups.append([a, b])
    found, hops = [], []
    for a, b in groups:
        low, high = f[a] - df / 2, f[b - 1] + df / 2
        peak, steady, share = float(x[a:b].max()), True, None
        if use is not None:                                 # lines of the board do not count for how often a signal transmits
            steady, rest = use[a:b].max() >= 0.2, use[a:b][~own[a:b]]
            share = float(np.median(rest if len(rest) else use[a:b]))
        if fine:
            if peak > threshold + 6:
                found.append(Signal(float(low), float(high), peak, tr("Transmitter"), None,
                                    float(f[a + int(np.argmax(x[a:b]))])))
            continue
        narrow, mid = high - low < 0.5e6, (low + high) / 2
        if narrow and peak < threshold + 3 or steady and high - low <= 0.7e6 and _own_line(mid):
            continue
        aside = [d for d in (-80e6, 80e6) if band_at(mid + d) != band_at(mid)]
        twin = [x[(f >= low + d) & (f <= high + d)] for d in aside]
        if any(len(t) and t.max() > peak + 6 for t in twin):
            continue
        # Bluetooth never stays in one place: its alias can show up before it was seen at the place that belongs to it
        if share is not None and share < 0.2 and peak < hopping - 6 and any(
                HOPPING[0] <= mid + d <= HOPPING[1] for d in aside):
            continue
        ours = [k for k in known if low <= k <= high] if high - low < 3e6 else []
        name = tr("Practice transmitter") if ours else name_signal(low, high)
        signal = Signal(float(low), float(high), peak, name, share, float(ours[0]) if ours else snap(float(mid), 0.4e6))
        (hops if group_at(mid) == "wifi" and high - low <= 9e6 and not ours else found).append(signal)
    if len(hops) > 1:                                       # Bluetooth hops through the whole band: one entry, not many
        best = max(hops, key=lambda s: s.peak)
        hops = [Signal(min(s.low for s in hops), max(s.high for s in hops), best.peak,
                       tr("Bluetooth, hopping channels"),
                       None if busy is None else max(s.busy or 0 for s in hops), best.at)]
    return sorted(found + hops, key=lambda s: -s.peak)[:limit]
