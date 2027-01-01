#!/bin/sh
# Starts ESP-Funk from the source code. The first time it loads the Python packages into the folder .venv.
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    if command -v uv >/dev/null; then
        uv venv .venv
        uv pip install --python .venv/bin/python -e .
    else
        python3 -m venv .venv
        .venv/bin/pip install -e .
    fi
fi
exec .venv/bin/python -m esp_funk "$@"
