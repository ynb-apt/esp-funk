"""Installing the firmware, without touching a board."""
import pytest

from esp_funk import flash


def test_firmware_is_complete():
    """Every file that flash_args mentions is there."""
    chips = [p.name for p in flash.FIRMWARE.iterdir() if p.is_dir()]
    assert {"esp32", "esp32c3", "esp32s3"} <= set(chips)
    for chip in chips:
        parts = [x.split() for x in (flash.FIRMWARE / chip / "flash_args").read_text().splitlines() if x.startswith("0x")]
        assert len(parts) >= 3 and all((flash.FIRMWARE / name).stat().st_size for _, name in parts), chip


def test_arguments_for_esptool():
    args = flash.flash_arguments("COM7", "esp32s3", True)
    assert args[:4] == ["--chip", "esp32s3", "--port", "COM7"] and "watchdog-reset" in args
    assert "hard-reset" in flash.flash_arguments("COM7", "esp32s3", False)
    with pytest.raises(RuntimeError, match="no firmware for esp32p4"):
        flash.flash_arguments("COM7", "esp32p4", True)


def test_without_or_with_too_many_boards(monkeypatch):
    monkeypatch.setattr(flash, "list_ports", list)
    assert "No ESP32 found" in flash.main(["--language", "en"])
    monkeypatch.setattr(flash, "list_ports", lambda: [("COM7", "ESP32", "1"), ("COM8", "ESP32", "2")])
    assert "--port" in flash.main(["--language", "en"])


def test_order_of_events(monkeypatch, capsys):
    import esptool
    calls = []
    monkeypatch.setattr(flash, "list_ports", lambda: [("COM7", "ESP32", "1")])
    monkeypatch.setattr(flash, "detect", lambda port: "esp32c3")
    monkeypatch.setattr(flash.os, "chdir", lambda path: calls.append(path))
    monkeypatch.setattr(esptool, "main", lambda args: calls.append(args))
    monkeypatch.setattr("builtins.input", lambda text: "n")
    assert "Canceled" in flash.main(["--language", "en"]) and not calls
    assert flash.main(["--language", "en", "--yes"]) == 0
    assert calls == [flash.FIRMWARE, flash.flash_arguments("COM7", "esp32c3", True)] and "Done" in capsys.readouterr().out
    monkeypatch.setattr(esptool, "main", lambda args: (_ for _ in ()).throw(SystemExit(2)))
    assert "failed" in flash.main(["--language", "en", "--yes"])


def test_a_silent_board_is_explained(monkeypatch):
    monkeypatch.setattr("esptool.cmds.detect_chip", lambda port: (_ for _ in ()).throw(OSError("no answer")))
    with pytest.raises(RuntimeError, match="BOOT"):
        flash.detect("COM7")
