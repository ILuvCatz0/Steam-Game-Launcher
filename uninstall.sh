#!/usr/bin/env bash
# Steam Launcher uninstaller
set -e

echo "Uninstalling Steam Launcher..."

rm -rf "$HOME/.local/lib/steamlauncher"
rm -f  "$HOME/.local/bin/steamlauncher"
rm -f  "$HOME/.local/share/applications/io.github.steamlauncher.desktop"

if command -v update-desktop-database &>/dev/null; then
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
fi

echo "Done. Config and cache were left in place:"
echo "  ~/.config/steamlauncher/   (delete to remove overrides)"
echo "  ~/.cache/steamlauncher/    (delete to remove cached cover art)"
