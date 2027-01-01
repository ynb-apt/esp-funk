"""Starts ESP-Funk."""
import argparse
import os
import signal
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from . import __version__, bands, i18n, look
from .store import Store, default_path
from .window import Window


def style(app):
    """Black everywhere, even in the windows that Qt opens itself."""
    app.setStyle("Fusion")
    role = QtGui.QPalette.ColorRole
    colors = QtGui.QPalette()
    for r, c in ((role.Window, look.BLACK), (role.Base, look.BLACK), (role.AlternateBase, look.RAISED),
                 (role.Button, look.RAISED), (role.Text, look.TEXT), (role.WindowText, look.TEXT),
                 (role.ButtonText, look.TEXT), (role.Highlight, look.AMBER), (role.HighlightedText, look.BLACK),
                 (role.PlaceholderText, look.FAINT), (role.ToolTipBase, look.RAISED), (role.ToolTipText, look.TEXT)):
        colors.setColor(r, QtGui.QColor(c))
    app.setPalette(colors)
    app.setStyleSheet(look.STYLE)


def create(argv):
    app = QtWidgets.QApplication(argv)
    app.setApplicationName("ESP-Funk")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("esp-funk")
    clean_environment(app)
    style(app)
    return app


def clean_environment(app):
    """A finished package tells its own libraries where to look. Programs it opens, like the file manager, must not see that."""
    if getattr(sys, "frozen", False):
        app.libraryPaths()                                  # Qt reads the variable once and remembers it
        for name in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
            os.environ.pop(name, None)
        if sys.platform == "linux":
            before = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            os.environ.pop("LD_LIBRARY_PATH", None)
            if before:
                os.environ["LD_LIBRARY_PATH"] = before


def open_window(folder=None, config=None):
    """Opens the window in the language and with the band plan from the settings."""
    store = Store(config or default_path())
    i18n.use(store.get("language", "") or i18n.system())
    bands.use(store.get("region", "") or bands.system())
    window = Window(folder, config)
    window.outdated.connect(lambda: open_again(window, config))
    window.show()
    return window


def open_again(old, config):
    """Language or band plan changed: a new window takes over, along with the receiver."""
    port, practising = old.source.port if old.source else None, old.practising
    old.leave()
    old.save()
    new = open_window(old.folder, config)
    new.drawer.open("settings")
    if practising:
        new.connect_demo()
    elif port:
        new.connect_board(port)
    old.close()
    old.deleteLater()
    return new


def main(argv=None):
    ap = argparse.ArgumentParser(prog="esp-funk", description="See, hear and record radio signals with an ESP32.",
                                 epilog="'esp-funk flash' installs the receiver firmware on a board.")
    ap.add_argument("--version", action="version", version=f"ESP-Funk {__version__}")
    ap.add_argument("--practice", action="store_true", help="start with artificial transmitters, no hardware needed")
    ap.add_argument("--self-test", metavar="FOLDER", help="check whether everything works on this computer and save a "
                                                          "report with pictures in this folder")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    # Messages from Qt that have nothing to do with the app do not belong in the terminal
    QtCore.QLoggingCategory.setFilterRules("qt.multimedia.ffmpeg*=false\nqt.qpa.services*=false")
    app = create(sys.argv[:1])
    if a.self_test:
        from .selftest import run
        return run(app, a.self_test)
    window = open_window()
    if a.practice:
        window.connect_demo()
    return app.exec()
