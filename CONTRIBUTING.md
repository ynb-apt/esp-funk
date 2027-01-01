# Contributing to ESP-Funk

Thanks for wanting to help! English and German are both welcome everywhere.

## Without programming

- **Report a board.** So far only an ESP32-C3 on Linux has received real signals. Every
  [report](https://github.com/ynb-apt/esp-funk/issues/new?template=board_report.yml) about another board or system helps,
  also when everything simply works.
- **Translate.** A language is one file, [`esp_funk/languages/de.json`](esp_funk/languages/de.json) shows how: on the left the
  English text, on the right the translation. Copy it to, say, `fr.json`, change `name` (how the language calls itself) and
  `decimal` (the decimal separator), and translate the right side. Placeholders such as `{frequency}` stay as they are. The
  app finds the file by itself, and a test tells you what is missing.
- **Add a band plan.** [`esp_funk/bands.py`](esp_funk/bands.py) contains one `Region` for Europe and one for North America: who
  transmits where, the DECT and Wi-Fi channels, and places worth a visit. Another region is one more entry.
- **Ask and suggest** in the [discussions](https://github.com/ynb-apt/esp-funk/discussions).

## Setting up

You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/ynb-apt/esp-funk && cd esp-funk
uv run esp-funk --practice      # the app with artificial transmitters
uv run pytest                   # all tests, about two minutes, no board needed
uv run ruff check
```

The tests operate the real window without a screen and talk to a simulated ESP32 that imitates the quirks of the real one.
You can use it yourself: `uv run python tests/fake_esp32.py S3` prints a serial port, and
`uv run python tests/board_check.py PORT FOLDER` takes the app through its views with it, or with a real board.

## Where is what?

| File in `esp_funk/` | Task |
| --- | --- |
| `device.py`, `flash.py` | protocol of the board, installing the firmware |
| `engine.py` | reception in its own thread, one loop for each view |
| `dsp.py`, `morse.py`, `pulse.py`, `packets.py` | demodulation, Morse code, pulse timing, identities from DECT and Bluetooth |
| `bands.py` | band plans, tips, names for the signals found |
| `scene.py` | the artificial transmitters of practice mode |
| `window.py` | the window; holds everything together |
| `spectrum.py`, `pulseview.py`, `controls.py`, `panels.py`, `widgets.py`, `look.py` | the parts of the window |
| `recorder.py`, `store.py`, `i18n.py` | recordings, settings, languages |
| `selftest.py` | `esp-funk --self-test FOLDER` checks a finished package |

`packaging/build.py` makes the packages for the system it runs on, `tools/pictures.py` the pictures in `docs/`.

## Pull requests

- Small and focused ones are reviewed fastest. For anything bigger, please open an issue or a discussion first.
- New texts in the window go through `tr("…")` and into every file in `languages/`. If you do not speak the language, say so
  in the pull request.
- The app is meant for people who have never used a radio. If a setting needs a manual, it is not finished yet.
- ESP-Funk only receives. It will not learn to transmit, to jam or to get around encryption.

## Releases

1. Raise `__version__` in `esp_funk/__init__.py` and describe the changes in `CHANGELOG.md`.
2. Push a tag: `git tag v1.2.3 && git push origin v1.2.3`. GitHub Actions builds the packages, tests each of them and
   publishes the release.
3. Sometimes GitHub has no free Mac with Apple silicon. It then cancels that job after 15 minutes, and nothing is
   published. “Re-run failed jobs” on the page of the run repeats only what is missing.
