#!/bin/bash
# pipingHot (staff desktop tool): double-click to open its window.
# The first run makes its own Python environment (.venv) next to this file
# and installs PySide6 and shotgun_api3 into it (a few minutes, needs the
# internet), and puts a pipingHot app on the Desktop to open it from then
# on. Later runs open straight away. Needs Python 3.9+ (python3).
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$HERE/.venv"
if [ ! -x "$VENV/bin/python" ]; then
    if ! command -v python3 >/dev/null 2>&1; then
        echo "Python 3 isn't installed. Get it from python.org, then double-click this again."
        read -r -p "Press Return to close."; exit 1
    fi
    echo "First run: setting up pipingHot's Python environment..."
    python3 -m venv "$VENV" && "$VENV/bin/pip" install -q --upgrade pip \
        && "$VENV/bin/pip" install -q -r "$HERE/requirements_desktop.txt" || {
        rm -rf "$VENV"
        echo "Setup failed (see above). Check the internet connection and try again."
        read -r -p "Press Return to close."; exit 1
    }
fi

# The Desktop icon: a small pipingHot.app that opens this folder's copy
# (made again each run, so it follows this folder if it moves).
APP="$HOME/Desktop/pipingHot.app"
{
    rm -rf "$APP"
    mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
    cat > "$APP/Contents/MacOS/pipingHot" <<EOF
#!/bin/bash
exec "$VENV/bin/python" "$HERE/desktop_app.py"
EOF
    chmod +x "$APP/Contents/MacOS/pipingHot"
    cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>pipingHot</string>
  <key>CFBundleIdentifier</key><string>au.edu.rmit.pipingHot</string>
  <key>CFBundleExecutable</key><string>pipingHot</string>
  <key>CFBundleIconFile</key><string>pipingHot</string>
  <key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
EOF
    SET="$(mktemp -d)/pipingHot.iconset"
    mkdir -p "$SET"
    for s in 16 32 128 256; do
        sips -z $s $s "$HERE/icons/pipingHot.png" --out "$SET/icon_${s}x${s}.png" >/dev/null
        d=$((s * 2)); [ $d -le 256 ] && sips -z $d $d "$HERE/icons/pipingHot.png" \
            --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
    done
    iconutil -c icns "$SET" -o "$APP/Contents/Resources/pipingHot.icns"
    touch "$APP"
} >/dev/null 2>&1

"$VENV/bin/python" "$HERE/desktop_app.py" &
disown
