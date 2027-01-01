"""Builds the packages for the computer this runs on and puts them into the folder dist:

    uv run --group build packaging/build.py

Windows: an installer (needs Inno Setup 6) and a zip file. macOS: a disk image. Linux: an AppImage and a .deb package.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD, DIST = ROOT / "build", ROOT / "dist"
LINUX = ROOT / "packaging" / "linux"
VERSION = re.search(r'__version__ = "(.+)"', (ROOT / "esp_funk" / "__init__.py").read_text("utf-8"))[1]
MACHINE = {"amd64": "x86_64", "arm64": "aarch64"}.get(platform.machine().lower(), platform.machine().lower())

# Tools for the AppImage, pinned to the files that were used for the last release
TOOL = "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-{}.AppImage"
RUNTIME = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-{}"
SHA256 = {
    TOOL.format("x86_64"): "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
    TOOL.format("aarch64"): "f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158",
    RUNTIME.format("x86_64"): "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    RUNTIME.format("aarch64"): "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444",
}
# What every Linux with a desktop has. Anything else must be in the package
SYSTEM = {"ld-linux-x86-64.so.2", "ld-linux-aarch64.so.1", "libc.so.6", "libdl.so.2", "libm.so.6", "libpthread.so.0",
          "libresolv.so.2", "librt.so.1", "libutil.so.1", "libEGL.so.1", "libGL.so.1", "libdrm.so.2", "libxcb.so.1",
          "libwayland-client.so.0", "libwayland-cursor.so.0", "libwayland-egl.so.1"}
MACOS = 14, 4                                               # what Qt needs at least, as in esp-funk.spec


def run(*command, **kw):
    print("+", *command, flush=True)
    return subprocess.run([str(c) for c in command], check=True, cwd=ROOT, **kw)


def download(url):
    path = BUILD / "tools" / url.rsplit("/", 1)[1]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != SHA256[url]:
            sys.exit(f"{url} is not the expected file")
        path.write_bytes(data)
        path.chmod(0o755)
    return path


def program():
    """Everything in one folder, or in an app on macOS."""
    run(sys.executable, ROOT / "packaging" / "icons.py", BUILD / "icons", env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    log = BUILD / "pyinstaller.log"
    with open(log, "w", encoding="utf-8") as f:
        done = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", BUILD / "package",
                               "--workpath", BUILD / "work", ROOT / "packaging" / "esp-funk.spec"], cwd=ROOT, stdout=f, stderr=f)
    text = log.read_text("utf-8", "replace")
    if done.returncode:
        sys.exit(f"{text[-5000:]}\nPyInstaller failed")
    folder = BUILD / "package" / "esp-funk"
    if sys.platform == "linux":
        missing = needed_by(folder) - SYSTEM
    else:
        missing = {x for x in text.splitlines() if "could not resolve" in x}
    if missing:
        sys.exit("The package is not complete, it lacks:\n" + "\n".join(sorted(missing)))
    return folder


def describe(folder, tool, *magic):
    """What a tool says about all programs and libraries in a folder, which are recognized by their first four bytes."""
    files = []
    for path in folder.rglob("*"):
        if path.is_file() and not path.is_symlink():
            with open(path, "rb") as f:
                if f.read(4) in magic:
                    files.append(path)
    return subprocess.run([*tool, *files], check=True, capture_output=True, text=True).stdout


def needed_by(folder):
    """Libraries that the programs in the folder need, but that are not in it."""
    text = describe(folder, ["objdump", "-p"], b"\x7fELF")
    return set(re.findall(r"^\s+NEEDED\s+(\S+)", text, re.M)) - {p.name for p in folder.rglob("*")}


def mac_problems(app):
    """Files that are missing in the app or need a newer macOS than Qt does."""
    kinds, wrong, name = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"), set(), ""
    for line in describe(app, ["otool", "-l"], *kinds).splitlines():
        if line.startswith("/"):
            name = line.replace(f"{app}/", "")
        version = re.match(r"\s+minos (\d+)\.(\d+)", line)
        if re.search(r"\.abi3\.so|lib(pyside|shiboken)6", name):  # marked for macOS 26 by mistake: they run on 15, too
            continue
        if version and (int(version[1]), int(version[2])) > MACOS:
            wrong.add(f"{name} needs macOS {version[1]}.{version[2]}")
    names = {p.name for p in app.rglob("*")}
    for used in re.findall(r"^\t(\S+) \(compat", describe(app, ["otool", "-L"], *kinds), re.M):
        if not used.startswith(("/usr/lib/", "/System/")) and used.rsplit("/", 1)[-1] not in names:
            wrong.add(f"{used} is missing")
    return wrong


def windows(folder):
    iscc = shutil.which("iscc") or Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6" / "ISCC.exe"
    run(iscc, "/Qp", f"/DVersion={VERSION}", ROOT / "packaging" / "windows" / "esp-funk.iss")
    portable = BUILD / "portable"
    shutil.rmtree(portable, ignore_errors=True)
    shutil.copytree(folder, portable / "ESP-Funk")
    shutil.make_archive(str(DIST / "ESP-Funk-Windows-Portable"), "zip", portable)


def macos(folder):
    app, stage = folder.parent / "ESP-Funk.app", BUILD / "image"
    run("codesign", "--verify", "--deep", "--strict", app)
    wrong = mac_problems(app)
    if wrong:
        sys.exit("The app would not run everywhere:\n" + "\n".join(sorted(wrong)))
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    run("ditto", app, stage / "ESP-Funk.app")
    (stage / "Applications").symlink_to("/Applications")
    image = DIST / f"ESP-Funk-macOS-{'Apple-Silicon' if MACHINE == 'aarch64' else 'Intel'}.dmg"
    for attempt in range(5):
        try:                                                # now and then the system is still busy with the files
            return run("hdiutil", "create", "-volname", "ESP-Funk", "-srcfolder", stage, "-ov", "-format", "ULFO", image)
        except subprocess.CalledProcessError:
            if attempt == 4:
                raise
            time.sleep(5)


def linux_tree(root, folder):
    """The program together with menu entry, icon and description, as Linux expects it below /usr."""
    shutil.rmtree(root, ignore_errors=True)
    share = root / "usr" / "share"
    shutil.copytree(folder, root / "usr" / "lib" / "esp-funk", symlinks=True)
    source = ROOT / "esp_funk"
    info = (LINUX / "io.github.ynb_apt.esp-funk.metainfo.xml").read_text("utf-8")
    for path, data in {
        "applications/esp-funk.desktop": (source / "esp-funk.desktop").read_bytes(),
        "icons/hicolor/scalable/apps/esp-funk.svg": (source / "icon.svg").read_bytes(),
        "icons/hicolor/256x256/apps/esp-funk.png": (BUILD / "icons" / "esp-funk.png").read_bytes(),
        "metainfo/io.github.ynb_apt.esp-funk.metainfo.xml":
            info.replace("@VERSION@", VERSION).replace("@DATE@", release_date()).encode(),
    }.items():
        (share / path).parent.mkdir(parents=True, exist_ok=True)
        (share / path).write_bytes(data)
    return share


def release_date():
    """The date next to this version in the changelog."""
    found = re.search(rf"^## {re.escape(VERSION)} \((\d{{4}}-\d\d-\d\d)\)", (ROOT / "CHANGELOG.md").read_text("utf-8"), re.M)
    return found[1] if found else time.strftime("%Y-%m-%d")


def appimage(folder):
    root = BUILD / "AppDir"
    share = linux_tree(root, folder)
    (root / "AppRun").write_text('#!/bin/sh\nexec "${APPDIR:-$(dirname "$(readlink -f "$0")")}/usr/lib/esp-funk/esp-funk" "$@"\n')
    (root / "AppRun").chmod(0o755)
    shutil.copy(share / "applications" / "esp-funk.desktop", root)
    shutil.copy(share / "icons" / "hicolor" / "256x256" / "apps" / "esp-funk.png", root)
    (root / ".DirIcon").symlink_to("esp-funk.png")
    run(download(TOOL.format(MACHINE)), "--no-appstream", "--runtime-file", download(RUNTIME.format(MACHINE)), root,
        DIST / f"ESP-Funk-Linux-{MACHINE}.AppImage",
        env={**os.environ, "ARCH": MACHINE, "VERSION": VERSION, "APPIMAGE_EXTRACT_AND_RUN": "1"})


def deb(folder):
    root = BUILD / "deb"
    share = linux_tree(root, folder)
    (root / "usr" / "bin").mkdir()
    (root / "usr" / "bin" / "esp-funk").symlink_to("../lib/esp-funk/esp-funk")
    rules = root / "usr" / "lib" / "udev" / "rules.d" / "70-esp-funk.rules"
    rules.parent.mkdir(parents=True)
    shutil.copy(LINUX / rules.name, rules)
    (share / "doc" / "esp-funk").mkdir(parents=True)
    (share / "doc" / "esp-funk" / "copyright").write_text(
        "ESP-Funk is free software under the GNU General Public License, version 3 or any later version,\n"
        "see /usr/share/common-licenses/GPL-3. Source code: https://github.com/ynb-apt/esp-funk\n\n"
        + (ROOT / "THIRD_PARTY.md").read_text("utf-8"), "utf-8")
    size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink()) // 1024
    arch = {"x86_64": "amd64", "aarch64": "arm64"}[MACHINE]
    libc = platform.libc_ver()[1]
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN" / "control").write_text(f"""Package: esp-funk
Version: {VERSION}
Architecture: {arch}
Maintainer: ynb-apt <238906946+ynb-apt@users.noreply.github.com>
Installed-Size: {size}
Depends: libc6 (>= {libc}), libdrm2, libegl1, libgl1, libxcb1, libwayland-client0, libwayland-cursor0, libwayland-egl1
Recommends: fonts-noto-core | fonts-dejavu-core, xdg-utils
Section: hamradio
Priority: optional
Homepage: https://github.com/ynb-apt/esp-funk
Description: See, hear and record radio signals with an ESP32
 ESP-Funk turns a cheap ESP32 board into a radio receiver for 1.85 to 2.8 GHz.
 It shows cordless phones, Wi-Fi, Bluetooth and cell towers as spectrum and
 waterfall, makes signals audible, measures pulses and records everything.
 A practice mode with artificial transmitters works without any hardware.
""", "utf-8")
    for name in ("postinst", "postrm"):
        (root / "DEBIAN" / name).write_text("""#!/bin/sh
set -e
if command -v udevadm >/dev/null && [ -d /run/udev ]; then
    udevadm control --reload || true
    udevadm trigger --subsystem-match=tty || true
fi
""")
        (root / "DEBIAN" / name).chmod(0o755)
    for path in root.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", root, DIST / f"esp-funk-{arch}.deb")


if __name__ == "__main__":
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    BUILD.mkdir(exist_ok=True)
    folder = program()
    if sys.platform == "win32":
        windows(folder)
    elif sys.platform == "darwin":
        macos(folder)
    else:
        appimage(folder)
        deb(folder)
    for file in sorted(DIST.iterdir()):
        print(f"{file.stat().st_size / 1e6:7.1f} MB  {file.name}")
