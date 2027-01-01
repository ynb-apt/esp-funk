"""Prints the text for a release: what is new, and which file is for whom. python packaging/notes.py 1.0.0"""
import re
import sys
from pathlib import Path

version = sys.argv[1]
changes = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text("utf-8")
found = re.search(rf"^## {re.escape(version)} \(.*?\)\n(.*?)(?=^## |\Z)", changes, re.M | re.S)
if not found:
    sys.exit(f"CHANGELOG.md has no section about {version}")
page = "https://github.com/ynb-apt/esp-funk"
picture = f"https://raw.githubusercontent.com/ynb-apt/esp-funk/v{version}/docs/screenshots/panorama.png"
text = f"""<p align="center"><img src="{picture}" width="720" alt="ESP-Funk"></p>

{found[1].strip()}

## Which file is for me?

| System | File |
| --- | --- |
| **Windows** 10, 11 | `ESP-Funk-Windows-Setup.exe`, or `ESP-Funk-Windows-Portable.zip` to run it without installing |
| **macOS** 15 or newer | `ESP-Funk-macOS-Apple-Silicon.dmg` for M1 and newer, `ESP-Funk-macOS-Intel.dmg` for older Macs |
| **Linux** | `ESP-Funk-Linux-x86_64.AppImage`, on a Raspberry Pi `ESP-Funk-Linux-aarch64.AppImage` |
| **Debian, Ubuntu, Mint** | `esp-funk-amd64.deb`, on a Raspberry Pi `esp-funk-arm64.deb` |
| **Python** 3.11 or newer | `esp_funk-{version}-py3-none-any.whl` with pipx or uv |

The packages are not signed with a paid certificate, so Windows and macOS warn at the first start:
[what to do then]({page}#download). Every file was built by GitHub Actions, `gh attestation verify FILE --repo
ynb-apt/esp-funk` proves it.

**Kein Board zur Hand?** Der Übungsmodus funktioniert ohne Hardware. Die App spricht auch Deutsch, siehe
[README auf Deutsch]({page}/blob/main/README.de.md)."""
print(re.sub(r"(?<!\n)\n *(?=[^\s|#-])", " ", text))          # on a release page every line break would be visible
