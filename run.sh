#!/usr/bin/env bash
# Launch ColCal (Column Calculator) (creates the virtual environment on first run).
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi
# Prefer native Wayland (Qt's X11 backend needs the libxcb-cursor0 system package)
if [ -z "$QT_QPA_PLATFORM" ] && [ -n "$WAYLAND_DISPLAY" ]; then
    export QT_QPA_PLATFORM=wayland
fi
exec .venv/bin/python main.py "$@"
