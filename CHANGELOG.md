# Changelog

## 1.0.1 (2027-01-02)

Fixes what only shows up with a real board.

- The panorama now recognizes what does not really exist and keeps it out of the list: lines made by the board itself,
  from the first second on, aliases of Wi-Fi and Bluetooth 80 MHz away, and what an overloaded receiver makes up. The
  price: a sweep takes 0.1 s longer, and rare signals within 80 MHz of the Bluetooth band are left out too, unless they
  come close to its strength.
- The list now tells from the first sweep on how often a signal transmits. Interference within its channel no longer
  counts.
- The pulse view no longer puts single pulses into the wrong millisecond when the computer is busy. Pulses that arrive
  faintly no longer count as missing, which could double the period shown.
- Buttons that are switched off also look switched off.

## 1.0.0 (2027-01-01)

First public release.

- **Panorama** searches 1.85 to 2.8 GHz and lists what it finds by name: cordless phones, Wi-Fi channels, Bluetooth,
  cell towers.
- **Spectrum** shows one place up close with waterfall, zoom and markers.
- **Listen** turns signals into sound: AM, FM, SSB and CW with filters, squelch, automatic volume, noise reduction and a
  Morse decoder.
- **Pulses** measures rhythm and length of short transmissions and reads the identities of DECT base stations and
  Bluetooth Low Energy devices.
- Recording as sound (WAV) and as raw radio signal (I/Q), with playback, bookmarks, pictures and tables.
- Practice mode with artificial transmitters: works without any hardware.
- Installs the ESP-SDR firmware on nine ESP32 families with one click.
- English and German, band plans for Europe and North America.
- Packages for Windows, macOS (Apple silicon and Intel) and Linux (AppImage and .deb for x86-64 and ARM64).
