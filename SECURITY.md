# Security policy

## Reporting a vulnerability

Please report it **privately**:
[Report a vulnerability](https://github.com/ynb-apt/esp-funk/security/advisories/new) (tab *Security* → *Report a
vulnerability*), not in a public issue. English and German are both fine. Helpful to include: the version
(`esp-funk --version`), how to reproduce it, and what an attacker could gain from it.

Fixes go into the newest release.

## What is in scope

- ESP-Funk reads data that strangers send by radio (DECT and Bluetooth packets), data from the board, and recordings that
  somebody may have given you. None of that may crash the app or make it run anything.
- The release workflow and the published files.

Problems in the firmware itself belong to [ESP-SDR](https://github.com/ESPARGOS/esp-sdr).

---

**Deutsch:** Sicherheitslücken bitte nicht in einem öffentlichen Issue melden, sondern privat über
[Report a vulnerability](https://github.com/ynb-apt/esp-funk/security/advisories/new). Deutsch und Englisch sind beide
willkommen.
