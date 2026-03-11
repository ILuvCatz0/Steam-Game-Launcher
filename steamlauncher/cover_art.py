# SPDX-License-Identifier: GPL-3.0-or-later
"""
Fetch cover art from SteamGridDB (https://www.steamgriddb.com).
Requires a free API key from https://www.steamgriddb.com/profile/preferences/api
Falls back to local Steam cache if no key is set.
"""

import os
import threading
import urllib.request
import urllib.error
import json
from pathlib import Path
from typing import Callable, Optional


CACHE_DIR = Path.home() / ".cache/steamlauncher/covers"
SGDB_API_BASE = "https://www.steamgriddb.com/api/v2"


def get_api_key() -> Optional[str]:
    env_key = os.environ.get("SGDB_API_KEY")
    if env_key:
        return env_key
    config_file = Path.home() / ".config/steamlauncher/sgdb_api_key"
    if config_file.exists():
        return config_file.read_text().strip()
    return None


def cached_cover_path(app_id: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{app_id}.jpg"


def _copy_bare_image(src: Path, app_id: str) -> Optional[str]:
    try:
        if src.is_dir():
            candidates = sorted(src.iterdir())
            src = next(
                (p for p in candidates if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")),
                next((p for p in candidates if p.is_file()), None)
            )
            if src is None:
                return None
        header = src.read_bytes()[:12]
        if header[:3] == b'\xff\xd8\xff':
            ext = ".jpg"
        elif header[:8] == b'\x89PNG\r\n\x1a\n':
            ext = ".png"
        elif header[:4] == b'RIFF' and header[8:12] == b'WEBP':
            ext = ".webp"
        else:
            return None
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        dest = CACHE_DIR / f"{app_id}{ext}"
        import shutil
        shutil.copy2(src, dest)
        return str(dest)
    except Exception:
        return None


def fetch_cover_async(
    app_id: str,
    on_done: Callable[[str, Optional[str]], None],
):
    def worker():
        path = _get_cover(app_id)
        try:
            from gi.repository import GLib
            GLib.idle_add(on_done, app_id, path)
        except Exception:
            on_done(app_id, path)
    threading.Thread(target=worker, daemon=True).start()


def _get_cover(app_id: str) -> Optional[str]:
    # 1. Already cached by us
    cached = cached_cover_path(app_id)
    if cached.exists():
        return str(cached)

    # 2. Local Steam appcache
    steam_cache = Path.home() / ".steam/steam/appcache/librarycache"
    suffixes = [
        "_header.jpg", "_header.png",
        "_library_600x900.jpg", "_library_600x900.png",
        "_library_hero.jpg", "_library_hero.png",
        "_logo.png", "_logo.jpg",
        "",
    ]
    for cache_dir in [
        steam_cache,
        Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam/appcache/librarycache",
    ]:
        for s in suffixes:
            p = cache_dir / f"{app_id}{s}"
            if not p.exists():
                continue
            if s:
                return str(p)
            else:
                return _copy_bare_image(p, app_id)

    # 3. SteamGridDB
    api_key = get_api_key()
    if api_key:
        return _fetch_from_sgdb(app_id, api_key)

    # 4. Steam CDN fallback
    return _fetch_steam_cdn_header(app_id)


def _fetch_steam_cdn_header(app_id: str) -> Optional[str]:
    """Fetch capsule art (600x900) from Steam CDN, falling back to header."""
    urls = [
        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/library_600x900.jpg",
        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
    ]
    for url in urls:
        try:
            cached = cached_cover_path(app_id)
            req = urllib.request.Request(url, headers={"User-Agent": "steamlauncher/1.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    cached.write_bytes(resp.read())
                    return str(cached)
        except Exception:
            pass
    return None


def _fetch_from_sgdb(app_id: str, api_key: str) -> Optional[str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "steamlauncher/1.0",
    }
    try:
        url = f"{SGDB_API_BASE}/grids/steam/{app_id}?dimensions=600x900&limit=1"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        if not data.get("success") or not data.get("data"):
            url = f"{SGDB_API_BASE}/grids/steam/{app_id}?limit=1"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read())
        if data.get("success") and data.get("data"):
            image_url = data["data"][0].get("url")
            if image_url:
                img_req = urllib.request.Request(image_url, headers={"User-Agent": "steamlauncher/1.0"})
                with urllib.request.urlopen(img_req, timeout=15) as img_resp:
                    cached = cached_cover_path(app_id)
                    cached.write_bytes(img_resp.read())
                    return str(cached)
    except Exception as e:
        print(f"SteamGridDB fetch failed for {app_id}: {e}")
    return None
