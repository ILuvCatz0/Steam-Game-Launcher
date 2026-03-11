#!/usr/bin/env bash
# Steam Launcher installer
set -e

INSTALL_DIR="$HOME/.local/lib/steamlauncher"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Installing Steam Launcher..."

# ── Check dependencies ────────────────────────────────────────────────────
check_dep() {
    if ! python3 -c "import gi; gi.require_version('$1', '$2'); from gi.repository import $1" &>/dev/null; then
        echo "  ✗ Missing: $3"
        MISSING=1
    else
        echo "  ✓ $3"
    fi
}

MISSING=0
echo "Checking dependencies..."
check_dep "Gtk"  "4.0" "GTK4 (gtk4)"
check_dep "Adw"  "1"   "Libadwaita (libadwaita)"
python3 -c "import gi" &>/dev/null && echo "  ✓ PyGObject (python-gobject)" || { echo "  ✗ Missing: PyGObject (python-gobject)"; MISSING=1; }

if [[ $MISSING -eq 1 ]]; then
    echo ""
    echo "Install missing dependencies first:"
    echo "  sudo pacman -S gtk4 libadwaita python-gobject"
    exit 1
fi

# ── Copy files ────────────────────────────────────────────────────────────
echo "Copying files to $INSTALL_DIR..."
rm -rf "$INSTALL_DIR"
mkdir -p "$INSTALL_DIR"
cp -r "$SCRIPT_DIR/steamlauncher" "$INSTALL_DIR/"

# ── Create launcher script ────────────────────────────────────────────────
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/steamlauncher" << 'EOF'
#!/usr/bin/env bash
exec python3 -m steamlauncher "$@"
EOF
# Inject the install path
sed -i "s|exec python3|cd \"$INSTALL_DIR\" \&\& exec python3|" "$BIN_DIR/steamlauncher"
chmod +x "$BIN_DIR/steamlauncher"
echo "  ✓ Launcher script: $BIN_DIR/steamlauncher"

# ── Create .desktop file ──────────────────────────────────────────────────
mkdir -p "$DESKTOP_DIR"
cat > "$DESKTOP_DIR/io.github.steamlauncher.desktop" << EOF
[Desktop Entry]
Name=Steam Launcher
Comment=Browse and launch your Steam games
Exec=$BIN_DIR/steamlauncher
Icon=steam
Terminal=false
Type=Application
Categories=Game;
Keywords=steam;games;launcher;
StartupWMClass=steam-launcher
EOF
echo "  ✓ Desktop entry: $DESKTOP_DIR/io.github.steamlauncher.desktop"

# Update desktop database if available
if command -v update-desktop-database &>/dev/null; then
    update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
fi

# ── Make sure ~/.local/bin is on PATH ─────────────────────────────────────
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    echo ""
    echo "  ⚠  $HOME/.local/bin is not in your PATH."
    echo "     Add this to your ~/.zshrc or ~/.bashrc:"
    echo '     export PATH="$HOME/.local/bin:$PATH"'
fi

echo ""
echo "Done! Run with: steamlauncher"
echo "Or find it in your app launcher as 'Steam Launcher'."
