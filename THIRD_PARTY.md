# Third-party components

ESP-Funk is free software under the [GPL-3.0-or-later](LICENSE). It stands on the work of others:

| Component | Used for | License |
| --- | --- | --- |
| [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by ESPARGOS | receiver firmware on the board, included as ready-made images ([source](esp_funk/firmware/SOURCE.md)) | GPL-3.0-or-later |
| [Qt](https://www.qt.io) and [Qt for Python](https://doc.qt.io/qtforpython-6/) | windows, drawing, sound output | LGPL-3.0 |
| [pyqtgraph](https://www.pyqtgraph.org) | spectrum and waterfall | MIT |
| [NumPy](https://numpy.org) and [SciPy](https://scipy.org) | signal processing | BSD-3-Clause |
| [pySerial](https://github.com/pyserial/pyserial) | connection to the board | BSD-3-Clause |
| [esptool](https://github.com/espressif/esptool) by Espressif | installing the firmware | GPL-2.0-or-later |
| [Python](https://www.python.org) | included in the ready-made packages | PSF-2.0 |
| [PyInstaller](https://pyinstaller.org) | starts the ready-made packages | GPL-2.0-or-later with an exception |

The ready-made packages contain these components as separate files, and their license texts in the folder `licenses`. Qt is
linked dynamically: its libraries are in the folder `PySide6` of the package and can be replaced with your own build.

The packages for Linux also contain libraries of Ubuntu, the system they are built on, for example those of X11, PulseAudio
and GLib. The folder `licenses/system` describes where each of them comes from and under which license.

ESP-Funk is an independent project. It is not affiliated with Espressif, ESPARGOS or The Qt Company.
