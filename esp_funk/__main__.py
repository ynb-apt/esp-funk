"""`esp-funk` opens the window, `esp-funk flash` installs the firmware on a board."""
import os
import sys


def main():
    if sys.stdout is None:                                  # Windows program without a console
        sys.stdout = sys.stderr = open(os.devnull, "w")
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["flash"]:
        from .flash import main as run
        sys.exit(run(sys.argv[2:]))
    try:
        from .app import main as run
    except ImportError as e:
        if sys.platform == "linux" and ".so" in str(e):     # happens with pip on a system without a full desktop
            sys.exit(f"A library of the system is missing: {e}\nOn Debian, Ubuntu and Mint this helps:\n"
                     "sudo apt install libva-drm2 libegl1 libgl1 libpulse0 libxkbcommon0 libxcb-cursor0")
        raise
    sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
