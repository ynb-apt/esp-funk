"""Installs the ESP-SDR firmware on an ESP32 board.

    esp-funk flash [--port /dev/ttyACM0] [--yes]
"""
import argparse
import os
from pathlib import Path

from . import i18n
from .device import list_ports
from .i18n import tr

FIRMWARE = Path(__file__).resolve().parent / "firmware"


def detect(port):
    """Asks the bootloader for the chip: 'esp32s3', 'esp32', ..."""
    from esptool.cmds import detect_chip
    try:
        with detect_chip(port) as esp:
            return esp.CHIP_NAME.lower().replace("-", "")
    except Exception as e:
        raise RuntimeError(tr("The chip was not recognized. Hold down the BOOT button while plugging in the board and try "
                              "again.") + f"\n\n{e}") from e


def flash_arguments(port, chip, native_usb):
    """Arguments for esptool; the file names count from inside the folder of the firmware."""
    if not (FIRMWARE / chip / "flash_args").is_file():
        have = ", ".join(sorted(p.name for p in FIRMWARE.iterdir() if p.is_dir()))
        raise RuntimeError(tr("There is no firmware for {chip}. Available: {list}", chip=chip, list=have))
    after = "watchdog-reset" if chip == "esp32s3" and native_usb else "hard-reset"
    return ["--chip", chip, "--port", port, "--after", after, "write-flash", f"@{chip}/flash_args"]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="esp-funk flash", description="Installs the ESP-SDR firmware on an ESP32 board.")
    ap.add_argument("--port", help="serial port of the board; can be left out if there is only one")
    ap.add_argument("--yes", action="store_true", help="do not ask before overwriting")
    ap.add_argument("--language", default=i18n.system(), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    i18n.use(a.language)
    ports = list_ports()
    if a.port is None:
        if len(ports) != 1:
            return (tr("No ESP32 found. Is it a data cable and not just a charging cable?") if not ports else
                    tr("There are several boards, please choose one with --port:") +
                    "".join(f"\n  {p}  {d}" for p, d, _ in ports))
        a.port = ports[0][0]
    try:
        print(tr("Looking for the chip at {port} …", port=a.port), flush=True)
        chip = detect(a.port)
        arguments = flash_arguments(a.port, chip, any(p == a.port and d == "ESP32" for p, d, _ in ports))
    except RuntimeError as e:
        return str(e)
    print(tr("Found: {chip}. The program that is on it now will be overwritten.", chip=chip), flush=True)
    if not a.yes and input(tr("Continue? [y/N]") + " ").strip().lower() not in ("y", "yes", "j", "ja"):
        return tr("Canceled, nothing was changed.")
    import esptool
    os.chdir(FIRMWARE)
    try:
        esptool.main(arguments)
    except (Exception, SystemExit) as e:
        return f"{e}\n" + tr("The installation failed.")
    print(tr("Done. If the board stays silent, press RESET or plug it in again."), flush=True)
    return 0
