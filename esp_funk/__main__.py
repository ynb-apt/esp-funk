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
    from .app import main as run
    sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
