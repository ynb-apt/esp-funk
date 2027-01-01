# PyInstaller: one folder with everything, and an app bundle on macOS.
#     python packaging/icons.py build/icons && pyinstaller --noconfirm packaging/esp-funk.spec
import os
import re
import subprocess
import sys
import sysconfig
from importlib.metadata import distributions
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
ICONS = ROOT / "build" / "icons"
VERSION = re.search(r'__version__ = "(.+)"', (ROOT / "esp_funk" / "__init__.py").read_text("utf-8"))[1]

# The license of every library that comes along
LICENSES = [(str(p), "licenses") for p in (ROOT / "packaging" / "licenses").iterdir()]
LICENSES += [(str(p), "licenses/python") for p in (Path(sysconfig.get_path("stdlib")) / "LICENSE.txt",) if p.exists()]
for d in distributions():
    LICENSES += [(str(d.locate_file(f)), "/".join(["licenses", d.name, *(x for x in f.parts[1:-1] if x != "licenses")]))
                 for f in d.files or ()
                 if ".dist-info" in str(f) and re.search("LICEN[CS]E|COPYING|NOTICE", f.name.upper())]

a = Analysis(
    [str(ROOT / "packaging" / "start.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "esp_funk" / "firmware"), "esp_funk/firmware"),
           (str(ROOT / "esp_funk" / "languages"), "esp_funk/languages"),
           (str(ROOT / "esp_funk" / "*.svg"), "esp_funk"),
           (str(ROOT / "esp_funk" / "*.desktop"), "esp_funk"),
           (str(ROOT / "LICENSE"), "."), (str(ROOT / "THIRD_PARTY.md"), "."),
           *LICENSES, *collect_data_files("esptool")],
    excludes=["tkinter", "matplotlib", "PIL", "IPython", "pyqtgraph.opengl", "pyqtgraph.examples", "PySide6.QtQml",
              "PySide6.QtQuick", "PySide6.QtPdf"],
)
# Parts of Qt that nobody needs here: the keyboard on the screen, output without a desktop, the internet, players for videos
# (Qt's sound output works without them, but needs libva and libva-drm to start at all)
SPARE = re.compile(r"virtualkeyboard|Qt6?(Qml|Quick|Pdf|EglFS|FFmpeg)|egldeviceintegrations|opengl32sw"
                   r"|plugins.(multimedia|tls|networkinformation)|libq(eglfs|linuxfb|minimalegl|vnc|vkkhr|gtk3)"
                   r"|(^|[/\\])(lib)?(av(codec|format|util)|sw(scale|resample))[.-]|lib(va-x11|gbm)\.so"
                   r"|lib(gtk|gdk|atk|atspi|cairo|pango|cloudproviders|epoxy|thai|datrie|fribidi)", re.IGNORECASE)
a.binaries = [b for b in a.binaries if not SPARE.search(b[0])]
a.datas = [d for d in a.datas if not SPARE.search(d[0])]
if sys.platform == "darwin":                                # libraries of Homebrew only run on the macOS of this computer
    a.binaries = [b for b in a.binaries if not b[1].startswith(("/opt/homebrew/", "/usr/local/"))]
# The translations of Qt's own dialogs are needed in our languages only
a.datas = [d for d in a.datas if "translations" not in d[0] or re.search(r"qt(base)?_(de|en)\.qm$", d[0])]
if sys.platform == "linux":                                 # libraries of the system: licenses as Debian and Ubuntu describe them
    names = {"*/" + os.path.basename(os.path.realpath(b[1])) for b in a.binaries if b[1].startswith(("/lib", "/usr/lib"))}
    found = subprocess.run(["dpkg", "-S", *names], capture_output=True, text=True).stdout
    for package in sorted({line.split(":")[0] for line in found.splitlines()}):
        if os.path.exists(f"/usr/share/doc/{package}/copyright"):
            a.datas.append((f"licenses/system/{package}.txt", f"/usr/share/doc/{package}/copyright", "DATA"))
pyz = PYZ(a.pure)
version = None
if sys.platform == "win32":                                 # what Windows shows under Properties
    from PyInstaller.utils.win32 import versioninfo as vi
    number = (*map(int, VERSION.split(".")), 0)
    words = {"ProductName": "ESP-Funk", "FileDescription": "ESP-Funk", "ProductVersion": VERSION, "FileVersion": VERSION,
             "CompanyName": "ynb-apt", "LegalCopyright": "GPL-3.0-or-later", "OriginalFilename": "esp-funk.exe"}
    version = vi.VSVersionInfo(ffi=vi.FixedFileInfo(filevers=number, prodvers=number), kids=[
        vi.StringFileInfo([vi.StringTable("040904B0", [vi.StringStruct(k, v) for k, v in words.items()])]),
        vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])])])
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="esp-funk", console=False, upx=False, version=version,
          icon=str(ICONS / ("esp-funk.icns" if sys.platform == "darwin" else "esp-funk.ico")))
folder = COLLECT(exe, a.binaries, a.datas, name="esp-funk", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(folder, name="ESP-Funk.app", icon=str(ICONS / "esp-funk.icns"), version=VERSION,
                 bundle_identifier="io.github.ynb-apt.esp-funk",
                 info_plist={"NSHighResolutionCapable": True, "NSRequiresAquaSystemAppearance": False,
                             "LSMinimumSystemVersion": "14.4", "LSApplicationCategoryType": "public.app-category.utilities",
                             "CFBundleShortVersionString": VERSION})
