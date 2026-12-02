#!/bin/bash
# mpPipe Desktop (staff desktop tool): double-click to open its window.
# The first run makes its own Python environment (.venv) next to this file
# and installs PySide6 and shotgun_api3 into it (a few minutes, needs the
# internet). Later runs open straight away. Needs Python 3.9+ (python3).
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$HERE/.venv"
if [ ! -x "$VENV/bin/python" ]; then
    if ! command -v python3 >/dev/null 2>&1; then
        echo "Python 3 isn't installed. Get it from python.org, then double-click this again."
        read -r -p "Press Return to close."; exit 1
    fi
    echo "First run: setting up mpPipe Desktop's Python environment..."
    python3 -m venv "$VENV" && "$VENV/bin/pip" install -q --upgrade pip \
        && "$VENV/bin/pip" install -q -r "$HERE/requirements_desktop.txt" || {
        rm -rf "$VENV"
        echo "Setup failed (see above). Check the internet connection and try again."
        read -r -p "Press Return to close."; exit 1
    }
fi
"$VENV/bin/python" "$HERE/desktop_app.py" &
disown
