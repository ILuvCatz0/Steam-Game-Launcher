# Steam Launcher

A native Wayland GTK4 + Libadwaita Steam game launcher inspired by Cartridges.
No login required — reads your local Steam library directly.

## Features

- 🎮 Auto-discovers all installed Steam games (all library folders)
- 🖼️ Cover art from local Steam cache, with optional SteamGridDB fallback
- 🚀 Direct launch via `steam://rungameid/{id}` — no Steam window popup
- 🔍 Real-time search + A–Z / Recently Played sort
- 🖥️ Native Wayland (GTK4, no XWayland needed)
- Works with native Steam and Flatpak Steam

## Requirements

```
python3
python3-gobject (PyGObject)
gtk4
libadwaita
```

On Arch:
```bash
sudo pacman -S python-gobject gtk4 libadwaita
```

## Running

```bash
# From this directory:
python3 -m steamlauncher
```

Or copy to somewhere on your PATH:
```bash
cp -r steamlauncher ~/.local/lib/
echo '#!/bin/bash\npython3 -m steamlauncher "$@"' > ~/.local/bin/steamlauncher
chmod +x ~/.local/bin/steamlauncher
```

## SteamGridDB cover art (optional)

For the best portrait cover art, get a free API key at:
https://www.steamgriddb.com/profile/preferences/api

Then save it:
```bash
mkdir -p ~/.config/steamlauncher
echo "YOUR_KEY_HERE" > ~/.config/steamlauncher/sgdb_api_key
```

Or set the environment variable:
```bash
export SGDB_API_KEY=your_key_here
```

Without a key, the app falls back to local Steam cache files (already downloaded
by Steam) and then to Steam CDN header images.

## Desktop entry (Noctalia Shell / app launcher integration)

```bash
cp data/io.github.steamlauncher.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications/
```

## Direct launch behaviour

Games are launched with:
```
xdg-open steam://rungameid/{appid}
```

This tells Steam's protocol handler to start the game directly. Steam will
start in the background if it isn't already running, but **it will not open
the main Steam window** — the game launches directly.

If you want Steam to stay completely invisible, add `steam -silent` to your
login session autostart.

## License

GPL-3.0-or-later (same as Cartridges, whose Steam parsing approach inspired this)
