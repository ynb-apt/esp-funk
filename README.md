<p align="center"><img src="esp_funk/icon.svg" width="88" alt=""></p>

<h1 align="center">ESP-Funk</h1>

<p align="center">
  <b>See, hear and record the radio signals around you, with an ESP32 board for about $3.</b><br>
  A desktop app for Windows, macOS and Linux. Made for beginners, free and open source.
</p>

<p align="center">
  <a href="https://github.com/ynb-apt/esp-funk/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/ynb-apt/esp-funk?color=ffb000&labelColor=111"></a>
  <a href="https://github.com/ynb-apt/esp-funk/actions/workflows/ci.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/ynb-apt/esp-funk/ci.yml?branch=main&label=tests&labelColor=111"></a>
  <img alt="Windows, macOS, Linux" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-ffb000?labelColor=111">
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-ffb000?labelColor=111"></a>
</p>

<p align="center"><b>English</b> · <a href="README.de.md">Deutsch</a></p>

<p align="center">
  <img src="docs/demo.gif" width="100%" alt="Tour: the panorama finds a cordless phone, a click shows it up close, the pulse view measures it and reads its identity, then a melody is received and recorded">
</p>

Your Wi-Fi, the cordless phone in the hallway, wireless headphones, the cell tower down the road: their signals are in
the air around you right now. ESP-Funk makes them visible. It turns a small ESP32 board into a spectrum analyzer and
radio receiver from **1.85 to 2.8 GHz**, tells you what it found, and explains it in plain words.

**No board yet?** Practice mode comes with artificial transmitters, so you can try everything right away. The tour above
was recorded in it.

## Download

| System | File |
| --- | --- |
| **Windows** 10, 11 | [**Installer**](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Windows-Setup.exe) · [portable zip](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Windows-Portable.zip) |
| **macOS** 14 or newer | [**Apple silicon**](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-macOS-Apple-Silicon.dmg) · [Intel](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-macOS-Intel.dmg) |
| **Linux** x86-64 | [**AppImage**](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Linux-x86_64.AppImage) · [.deb](https://github.com/ynb-apt/esp-funk/releases/latest/download/esp-funk-amd64.deb) for Debian 12+, Ubuntu 22.04+, Mint |
| **Linux** ARM64, e.g. Raspberry Pi | [AppImage](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Linux-aarch64.AppImage) · [.deb](https://github.com/ynb-apt/esp-funk/releases/latest/download/esp-funk-arm64.deb) for Debian 13+, Ubuntu 24.04+ |
| **Python** 3.11+ | `pipx install git+https://github.com/ynb-apt/esp-funk` |

<details>
<summary><b>The first start:</b> Windows or macOS warns about an unknown developer?</summary><br>

Certificates for developers cost money every year, so the packages are not signed. Your system warns about that once:

- **Windows:** *More info*, then *Run anyway*.
- **macOS:** open the app once and close the message. Then *System Settings → Privacy & Security*, scroll down and
  click *Open Anyway*.
- **Linux:** the AppImage has to be allowed to run: `chmod +x ESP-Funk-Linux-*.AppImage`. If the app has no access to the
  board, add yourself to the group `dialout` (Arch: `uucp`) with `sudo usermod -aG dialout $USER` and log in again. The
  .deb package takes care of that by itself.

All packages are built in the open by [GitHub Actions](.github/workflows/release.yml). You can check where a file comes
from with `gh attestation verify FILE --repo ynb-apt/esp-funk`.

</details>

## Getting started

1. **Plug in an ESP32 board** with a USB data cable. Anything with Wi-Fi from the [list below](#which-board) works; a
   development board costs a few dollars.
2. **Install the firmware:** the app notices when it is missing and offers to install it. That takes less than a
   minute and [overwrites the program](#firmware-and-backup) that is on the board now.
3. **Look around:** the panorama starts by itself and lists what it finds. Click a signal to see it up close.

## The four views

| | |
| --- | --- |
| <img src="docs/screenshots/panorama.png" alt="Panorama with signals from cell towers, a cordless phone, Wi-Fi and Bluetooth"> | <img src="docs/screenshots/spectrum.png" alt="Spectrum of the 2.4 GHz band with three Wi-Fi networks and Bluetooth"> |
| **Panorama** sweeps the whole range and lists every signal by name. | **Spectrum** shows 16 to 80 MHz live, with waterfall and zoom. |
| <img src="docs/screenshots/listen.png" alt="A melody in narrow FM being received"> | <img src="docs/screenshots/pulses.png" alt="Pulses of a cordless phone: 10 ms period, 363 µs length, identity decoded"> |
| **Listen** makes signals audible: AM, FM, SSB, CW, with a Morse decoder. | **Pulses** measures short bursts and reads the identities that devices announce. |

And everything you expect from an SDR app: recording as sound or as raw I/Q, playback, bookmarks, filters, squelch,
automatic gain, noise reduction, peak hold, frequency correction, pictures and tables of what you see, keyboard
shortcuts. In English and German, with band plans for Europe and North America.

<details>
<summary><b>That was practice mode. What does it look like with a real $3 board?</b></summary><br>

![Panorama with a real ESP32-C3: a DECT phone, a cell tower, Wi-Fi and Bluetooth](docs/screenshots/real-esp32-c3.png)

An ESP32-C3 on a desk, no extra antenna, German interface. It found a cordless phone, a cell tower, Wi-Fi and Bluetooth.
The many thin lines come from the board itself (multiples of its clocks); the list of signals leaves them out.

</details>

## What is there to find?

| Signal | Where | What you see |
| --- | --- | --- |
| Cordless phones (DECT) | 1880–1900 MHz, in North America 1920–1930 MHz | a pulse every 10 ms, even when nobody is calling |
| Cell towers | 1805–1880, 2110–2170, 2620–2690 MHz | wide blocks that never stop |
| Wi-Fi | 2400–2483 MHz | blocks 20 MHz wide that flicker with the traffic |
| Bluetooth, Zigbee | 2400–2483 MHz | small dots that jump back and forth |
| Microwave ovens | around 2450 MHz | a wandering carrier, humming at the mains frequency |
| Amateur radio | 2300–2450 MHz | with luck a voice or Morse code |

The app explains each of them under *Discover* and takes you there with one click.

## Which board?

| Board | Receives from | Panorama, Spectrum, Pulses | Listen | Tested with |
| --- | --- | --- | --- | --- |
| **ESP32-S3** on its native USB port | 1.85 GHz | ✅ | ✅ everything, speech too, up to 250 kHz wide | a simulated board |
| **ESP32-C3** | 1.85 GHz | ✅ | 🔸 humming, ticking and rattling, slow Morse code | ✅ a real board |
| **ESP32**, S2, C2 | 1.85 GHz | ✅ | 🔸 same | nothing yet |
| **ESP32-C6** | 1.9 GHz | ✅ | 🔸 same | nothing yet |
| **ESP32-C5**, C61 | 2.2 GHz | ✅ | 🔸 same | nothing yet |
| **ESP32-H2** | 2.3 GHz | ✅ | 🔸 same | nothing yet |

Only the S3 delivers a signal without gaps. All others take many hundred short looks per second, which is plenty for the
eye but not for speech. If you want to buy one, **get an ESP32-S3**.

So far only an ESP32-C3 on Linux has heard real signals with this app, and nobody has used a board with the Windows and
macOS packages yet. If you try one, please
[tell me how it went](https://github.com/ynb-apt/esp-funk/issues/new?template=board_report.yml). Two sentences are enough.

## What it cannot do

- **FM radio, air band, walkie-talkies, 433 MHz:** far below what the radio in an ESP32 can tune to. Get an RTL-SDR stick
  for that.
- **Phone calls, messages, Wi-Fi traffic:** all encrypted. You see *that* something is transmitting, not what it says.
- **Precise level measurements:** the ESP32 is not calibrated. The app shows decibels above the noise.

ESP-Funk only receives, it never transmits. It works offline, without an account, and sends nothing anywhere.

## Tips and troubleshooting

<details>
<summary><b>Keyboard shortcuts</b></summary><br>

| Key | Effect | Key | Effect |
| --- | --- | --- | --- |
| 1 to 4 | switch the view | R | record sound |
| F | type in a frequency | M | bookmark the frequency |
| ← → | one step further, ten with Shift | S | save a picture |
| , and . | previous or next signal | T | sound on and off |
| + − 0 | zoom, whole picture | Space | freeze the picture |
| H | hold peaks | F11 | full screen |

Each digit of the frequency can be changed with the mouse wheel or a click.

</details>

<details>
<summary><b>Recordings</b></summary><br>

*Record* saves what you hear. *Record I/Q* (only ESP32-S3) saves the raw radio signal, so that you can open it later and
demodulate it differently. Both are WAV files in the folder `ESP-Funk` inside your music folder. With *Skip silence*, only
what rises above the threshold ends up in the file.

</details>

<a name="firmware-and-backup"></a>
<details>
<summary><b>Firmware and backup</b></summary><br>

The app installs [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by ESPARGOS. It replaces the program on the board. If you
still need that one, save it first (`pipx install esptool`, and adjust the port, for example `COM5` on Windows):

```
esptool --port /dev/ttyACM0 read-flash 0 ALL backup.bin
```

And this puts it back:

```
esptool --port /dev/ttyACM0 write-flash 0 backup.bin
```

From a terminal, `esp-funk flash` installs the firmware.

</details>

<details>
<summary><b>Something does not work</b></summary><br>

- **The board does not show up:** many USB cables can only charge. Try another one.
- **The board does not answer:** press RESET. If installing the firmware fails, hold down BOOT while plugging it in.
- **The board keeps restarting on Linux:** ModemManager takes it for a modem. Test: `sudo systemctl stop ModemManager`.
  The .deb package prevents this by itself.
- **Everything is overloaded:** leave the gain on *Auto*, or move away from the router.
- **Frequencies are slightly off:** *Settings → Correct frequency*. The app remembers the value for each board.
- **Anything else:** run `esp-funk --self-test FOLDER` and attach the report to
  [an issue](https://github.com/ynb-apt/esp-funk/issues/new/choose).

</details>

## How it works

The radio in an ESP32 is made for Wi-Fi and Bluetooth and normally keeps its raw samples to itself. The firmware
[ESP-SDR](https://github.com/ESPARGOS/esp-sdr) gets hold of them through an undocumented path and sends them over USB.
ESP-Funk does the rest on your computer: spectra, demodulation, pulse timing, decoding, naming. It is written in Python
with Qt, NumPy and SciPy.

```
git clone https://github.com/ynb-apt/esp-funk && cd esp-funk
uv run esp-funk --practice
```

The [contributing guide](CONTRIBUTING.md) has a map of the source code. New languages and band plans need no programming,
and every report about a board helps.

## Is this legal?

Watching the spectrum is allowed almost everywhere. Listening is a different matter: many countries only permit it for
transmissions meant for the public or for you, such as amateur radio, and forbid passing on anything else. Please look up
the rules where you live.

## Thanks

To the [ESPARGOS](https://espargos.net) project for [ESP-SDR](https://github.com/ESPARGOS/esp-sdr), without which none of
this would exist. They also have a [viewer that runs in the browser](https://espargos.net/espsdr/app/).

ESP-Funk is licensed under the [GPL-3.0-or-later](LICENSE), see [third-party components](THIRD_PARTY.md). It is an
independent project, not affiliated with Espressif or ESPARGOS. *Funk* is German for radio.
