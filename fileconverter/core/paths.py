"""Filesystem locations used by the application (works both from source and when frozen)."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from .. import APP_ID


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Directory holding bundled resources (assets/)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def asset_path(name: str) -> Path:
    return resource_dir() / "assets" / name


def xdg_home(variable: str, default: str) -> Path:
    path = Path(os.environ.get(variable, ""))
    return path if path.is_absolute() else Path.home() / default


def data_dir() -> Path:
    override = os.environ.get("FCT_DATA_DIR")  # used by tests to keep real settings untouched
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(base) / APP_ID
    else:
        path = xdg_home("XDG_CONFIG_HOME", ".config") / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_dir() -> Path:
    override = os.environ.get("FCT_DATA_DIR")
    if override:
        path = Path(override) / "logs"
    elif sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / APP_ID / "logs"
    else:
        path = xdg_home("XDG_STATE_HOME", ".local/state") / APP_ID / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    return data_dir() / "settings.json"


_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_filename(name: str, fallback: str = "file") -> str:
    """Make a string safe to use as a Windows file name."""
    name = _INVALID.sub("_", name).strip().rstrip(".")
    if not name:
        name = fallback
    if name.upper().split(".")[0] in _RESERVED:
        name = "_" + name
    return name[:180]


def unique_path(path: Path) -> Path:
    """Return ``path`` or ``name (1).ext`` / ``name (2).ext`` ... whichever does not exist yet."""
    if not path.exists():
        return path
    from .formats import split_name

    stem, ext = split_name(path)
    suffix = f".{ext}" if ext else ""
    for i in range(1, 10000):
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not candidate.exists():
            return candidate
    raise OSError(f"Could not find a free file name for {path}")
