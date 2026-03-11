# SPDX-License-Identifier: GPL-3.0-or-later
"""
Parses Steam VDF/ACF files to discover installed games.
No Steam login required - reads local files only.
"""

import os
import re
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SteamGame:
    app_id: str
    name: str
    install_dir: str
    library_path: str
    last_played: int = 0         # Unix timestamp from Steam
    size_on_disk: int = 0        # bytes
    cover_path: Optional[str] = None   # Local cached cover art path

    @property
    def steam_uri(self) -> str:
        return f"steam://rungameid/{self.app_id}"

    @property
    def local_cover_candidates(self) -> list[str]:
        """Possible local paths for Steam-cached cover art (banner preferred)."""
        cache = Path.home() / ".steam/steam/appcache/librarycache"
        suffixes = [
            "_header.jpg", "_header.png",
            "_library_600x900.jpg", "_library_600x900.png",
            "_library_hero.jpg", "_library_hero.png",
            "_logo.png", "_logo.jpg",
            "",
        ]
        return [str(cache / f"{self.app_id}{s}") for s in suffixes]


def _parse_vdf(text: str) -> dict:
    """
    Proper recursive descent KeyValues (VDF) text parser.
    Handles nested braces and quoted key/value pairs.
    Returns a nested dict.
    """
    # Tokenise: extract quoted strings and bare braces
    # Each token is either a string value or '{' / '}'
    token_re = re.compile(r'"((?:[^"\\]|\\.)*)"|\{|\}|//[^\n]*')
    raw_tokens = token_re.findall(text)
    # findall with alternation groups returns a list of tuples; flatten
    tokens = []
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|\{|\}|//[^\n]*', text):
        raw = m.group(0)
        if raw.startswith('//'):
            continue  # skip comments
        elif raw == '{' or raw == '}':
            tokens.append(raw)
        else:
            tokens.append(m.group(1))  # strip quotes

    idx = [0]  # mutable index

    def peek():
        return tokens[idx[0]] if idx[0] < len(tokens) else None

    def consume():
        t = tokens[idx[0]]
        idx[0] += 1
        return t

    def parse_block():
        result = {}
        while idx[0] < len(tokens):
            t = peek()
            if t == '}':
                consume()
                return result
            elif t == '{':
                consume()
                parse_block()  # skip unexpected block
            elif t is None:
                break
            else:
                key = consume().lower()
                v = peek()
                if v == '{':
                    consume()
                    result[key] = parse_block()
                elif v == '}' or v is None:
                    result[key] = ''
                else:
                    result[key] = consume()
        return result

    result = parse_block()

    # Unwrap single top-level wrapper key (e.g. "AppState" { ... })
    if len(result) == 1:
        inner = next(iter(result.values()))
        if isinstance(inner, dict):
            return inner

    return result


def find_steam_roots() -> list[Path]:
    """Return all Steam root library directories."""
    candidates = [
        Path.home() / ".steam/steam",
        Path.home() / ".local/share/Steam",
        Path("/usr/share/steam"),
    ]
    
    # Add flatpak Steam path
    candidates.append(Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam")

    roots = []
    for c in candidates:
        if (c / "steamapps").is_dir():
            if c not in roots:
                roots.append(c)

    return roots


def find_library_folders(steam_root: Path) -> list[Path]:
    """
    Parse libraryfolders.vdf to get all library paths.
    Returns list of paths to steamapps directories.
    """
    libraries = [steam_root / "steamapps"]

    vdf_path = steam_root / "steamapps/libraryfolders.vdf"
    if not vdf_path.exists():
        vdf_path = steam_root / "config/libraryfolders.vdf"

    if not vdf_path.exists():
        return libraries

    try:
        text = vdf_path.read_text(encoding="utf-8", errors="replace")
        data = _parse_vdf(text)

        for key, value in data.items():
            if isinstance(value, dict) and "path" in value:
                lib_path = Path(value["path"]) / "steamapps"
                if lib_path.is_dir() and lib_path not in libraries:
                    libraries.append(lib_path)
    except Exception as e:
        print(f"Warning: could not parse {vdf_path}: {e}")

    return libraries


def parse_app_manifest(acf_path: Path, library_path: Path) -> Optional[SteamGame]:
    """Parse a single appmanifest_*.acf file into a SteamGame."""
    try:
        text = acf_path.read_text(encoding="utf-8", errors="replace")
        data = _parse_vdf(text)

        app_id = data.get("appid", "")
        name = data.get("name", "")
        install_dir = data.get("installdir", "")
        last_played = int(data.get("lastplayed", 0))
        size_on_disk = int(data.get("sizeondisk", 0))

        if not app_id or not name:
            return None

        game = SteamGame(
            app_id=app_id,
            name=name,
            install_dir=install_dir,
            library_path=str(library_path),
            last_played=last_played,
            size_on_disk=size_on_disk,
        )

        # Try to find local cover art — only accept files with known image extensions
        IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
        for cover in game.local_cover_candidates:
            p = Path(cover)
            if not p.exists():
                continue
            if p.suffix.lower() not in IMAGE_EXTS:
                continue  # bare files / dirs handled async by cover_art.py
            game.cover_path = cover
            break

        return game

    except Exception as e:
        print(f"Warning: could not parse {acf_path}: {e}")
        return None


def _is_real_game(game: SteamGame) -> bool:
    """Filter out Steam runtimes, tools, and non-game apps."""

    # Known non-game app IDs (Steamworks, runtimes, redistributables, etc.)
    BLOCKED_IDS = {
        "228980",   # Steamworks Common Redistributables
        "1070560",  # Steam Linux Runtime 1.0 (scout)
        "1391110",  # Steam Linux Runtime 2.0 (soldier)
        "1628350",  # Steam Linux Runtime 3.0 (sniper)
        "1493710",  # Proton Experimental
        "2230140",  # Proton Next
        "2348590",  # Proton 8.0
        "2805730",  # Proton 9.0
        "3004460",  # Proton 10.0
        "1054830",  # Proton 3.7
        "961940",   # Proton 3.16
        "1420170",  # Proton 5.13
        "1580130",  # Proton 6.3
        "1887720",  # Proton 7.0
        "2456080",  # Proton EasyAntiCheat Runtime
        "1826330",  # Battleye Runtime
        "1161040",  # Proton BattlEye
        "250820",   # SteamVR
        "755820",   # Steam Remote Play
        "1255980",  # Xbox Game Pass (on Steam)
    }

    if game.app_id in BLOCKED_IDS:
        return False

    # Name-based filter for runtime/tool patterns
    name_lower = game.name.lower()
    BLOCKED_PATTERNS = (
        "proton ",             # "Proton 8.0", "Proton Experimental", etc.
        "steam linux runtime",
        "steamworks",
        "redistributable",
        "directx",
        "vcredist",
        "physx",
        "dotnet",
        ".net ",
        "openal",
        "battleye",
        "easyanticheat",
        "anticheat",
        "steam vr",
        "steamvr",
    )
    if any(name_lower.startswith(p) or p in name_lower for p in BLOCKED_PATTERNS):
        return False

    return True


def discover_games() -> list[SteamGame]:
    """Discover all installed Steam games across all library folders."""
    games = []
    seen_ids = set()

    for steam_root in find_steam_roots():
        for library in find_library_folders(steam_root):
            if not library.is_dir():
                continue
            for acf_file in library.glob("appmanifest_*.acf"):
                game = parse_app_manifest(acf_file, library)
                if game and game.app_id not in seen_ids:
                    if _is_real_game(game):
                        seen_ids.add(game.app_id)
                        games.append(game)

    games.sort(key=lambda g: g.name.lower())
    return games
