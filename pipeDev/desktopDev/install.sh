#!/bin/bash
# pipingHot: install or update, for staff without Maya (macOS).
#
#   curl -fsSL https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest/install.sh | bash
#
# Paste that into Terminal. Run it again any time to update (pipingHot also
# offers its updates itself). Everything goes in one folder of your own, no
# admin rights: ~/Applications/pipingHot
#   app/      pipingHot (replaced on update)
#   uv/       uv, which fetches Python and the packages (astral.sh/uv)
#   python/   the Python uv fetched (not a system install)
#   .venv/    pipingHot's packages (PySide6, shotgun_api3)
# and a pipingHot app on the Desktop. To remove it: delete that folder and
# the Desktop app. The ShotGrid key is never in the download: put
# mpPipe_desktop.json in ~/.mpPipe/ (staff with Maya + mpToolSet already
# have one).
#
# For testing: PIPINGHOT_ZIP (a local pipingHot.zip), PIPINGHOT_HOME (another
# folder), PIPINGHOT_NO_SHORTCUT / PIPINGHOT_NO_LAUNCH (=1).

main() {
    local release="https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest"
    local uv_version="0.9.5" python_version="3.12"
    local root="${PIPINGHOT_HOME:-$HOME/Applications/pipingHot}"
    local app="$root/app" venv="$root/.venv" uv="$root/uv/uv"
    export UV_PYTHON_INSTALL_DIR="$root/python" UV_CACHE_DIR="$root/cache"
    local temp
    temp="$(mktemp -d)"
    trap 'rm -rf "$temp"' EXIT
    say() { echo "pipingHot: $*"; }
    mkdir -p "$root" "$app"

    # 1. uv (once)
    if [ ! -x "$uv" ]; then
        local arch="x86_64"
        [ "$(uname -m)" = "arm64" ] && arch="aarch64"
        say "getting uv $uv_version..."
        curl -fsSL "https://github.com/astral-sh/uv/releases/download/$uv_version/uv-$arch-apple-darwin.tar.gz" \
            | tar -xz -C "$temp"
        mkdir -p "$root/uv"
        cp "$temp/uv-$arch-apple-darwin/uv" "$uv"
        chmod +x "$uv"
    fi

    # 2. pipingHot itself (every time: that's the update)
    if [ -n "${PIPINGHOT_ZIP:-}" ]; then
        cp "$PIPINGHOT_ZIP" "$temp/pipingHot.zip"
    else
        say "downloading the latest pipingHot..."
        curl -fsSL "$release/pipingHot.zip" -o "$temp/pipingHot.zip"
    fi
    unzip -qo "$temp/pipingHot.zip" -d "$temp"
    cp -R "$temp/pipingHot/." "$app/"
    local version
    version="$(head -n 1 "$app/version.txt" 2>/dev/null || true)"

    # 3. Python and the packages (first time a few minutes; then quick)
    if [ ! -x "$venv/bin/python" ]; then
        say "setting up Python $python_version (first time only)..."
        "$uv" venv --quiet --python "$python_version" --python-preference only-managed "$venv"
    fi
    say "installing its packages..."
    "$uv" pip install --quiet --python "$venv/bin/python" -r "$app/requirements_desktop.txt"

    # 4. The Desktop app (a small .app that opens it, with its icon)
    if [ -z "${PIPINGHOT_NO_SHORTCUT:-}" ]; then
        local bundle="$HOME/Desktop/pipingHot.app"
        rm -rf "$bundle"
        mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources"
        printf '#!/bin/bash\nexec "%s" "%s"\n' "$venv/bin/python" "$app/desktop_app.py" \
            > "$bundle/Contents/MacOS/pipingHot"
        chmod +x "$bundle/Contents/MacOS/pipingHot"
        cat > "$bundle/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>pipingHot</string>
  <key>CFBundleIdentifier</key><string>au.edu.rmit.pipingHot</string>
  <key>CFBundleExecutable</key><string>pipingHot</string>
  <key>CFBundleIconFile</key><string>pipingHot</string>
  <key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
EOF
        local set="$temp/pipingHot.iconset"
        mkdir -p "$set"
        for s in 16 32 128 256; do
            sips -z $s $s "$app/icons/pipingHot.png" --out "$set/icon_${s}x${s}.png" >/dev/null 2>&1 || true
            d=$((s * 2))
            [ $d -le 256 ] && { sips -z $d $d "$app/icons/pipingHot.png" \
                --out "$set/icon_${s}x${s}@2x.png" >/dev/null 2>&1 || true; }
        done
        iconutil -c icns "$set" -o "$bundle/Contents/Resources/pipingHot.icns" 2>/dev/null || true
        touch "$bundle"
    fi
    say "installed $version in $root"
    if [ -z "${PIPINGHOT_NO_LAUNCH:-}" ]; then
        (cd "$root" && nohup "$venv/bin/python" "$app/desktop_app.py" >/dev/null 2>&1 &)
    fi
}

failed() {
    echo "pipingHot: install didn't finish. Check the internet connection and paste the command again." >&2
}
set -Eeuo pipefail      # -E: the ERR message also for failures inside main
trap failed ERR
main "$@"
