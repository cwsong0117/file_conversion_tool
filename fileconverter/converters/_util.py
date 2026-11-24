"""Small helpers shared by the converters."""

from __future__ import annotations

import base64
import html
import mimetypes
import os
import re
import subprocess
import sys
from pathlib import Path

# Hide console windows of child processes (ffmpeg, LibreOffice) when running as a GUI app.
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def numbered(dst: Path, index: int, total: int, ext: str | None = None) -> Path:
    """Output path for item ``index`` (0-based) of a multi-file result."""
    suffix = f".{ext}" if ext else dst.suffix
    if total <= 1:
        return dst.with_suffix(suffix) if ext else dst
    width = max(3, len(str(total)))
    return dst.with_name(f"{dst.stem}_{index + 1:0{width}d}{suffix}")


def read_text(path: Path) -> str:
    """Read a text file, detecting BOMs and falling back through common encodings."""
    raw = path.read_bytes()
    return decode_bytes(raw)


def decode_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if len(raw) >= 4 and raw[1:2] == b"\x00" and raw[3:4] == b"\x00" and raw[0:1] != b"\x00":
        try:
            return raw.decode("utf-16-le")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def write_text(path: Path, text: str, bom: bool = False) -> None:
    path.write_text(text, encoding="utf-8-sig" if bom else "utf-8", newline="\n")


def data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def guess_mime(name: str, default: str = "application/octet-stream") -> str:
    mime, _ = mimetypes.guess_type(name)
    return mime or default


BASE_CSS = """
body { font-family: "Segoe UI", Helvetica, Arial, sans-serif; line-height: 1.5; color: #1f2328; }
h1, h2, h3, h4, h5, h6 { line-height: 1.25; margin: 1em 0 0.5em 0; }
h1 { font-size: 1.9em; } h2 { font-size: 1.5em; } h3 { font-size: 1.25em; }
p { margin: 0 0 0.8em 0; }
table { border-collapse: collapse; margin: 0.6em 0 1em 0; }
th, td { border: 1px solid #c8ccd1; padding: 4px 8px; text-align: left; vertical-align: top; }
th { background: #eef1f5; font-weight: bold; }
pre, code { font-family: Consolas, "Courier New", monospace; font-size: 0.92em; }
pre { background: #f6f8fa; padding: 8px 10px; white-space: pre-wrap; }
blockquote { margin: 0 0 0.8em 0; padding-left: 12px; border-left: 4px solid #d0d7de; color: #57606a; }
img { max-width: 100%; }
"""


def html_document(body: str, title: str = "", css: str = BASE_CSS) -> str:
    return (
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{html.escape(title)}</title>\n<style>{css}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n"
    )


def run_quiet(cmd: list[str], timeout: float | None = None, cwd: str | None = None) -> subprocess.CompletedProcess:
    """Run a command without a console window, capturing output as text."""
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        cwd=cwd,
        creationflags=CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
    )


def file_size(path: Path) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


_NUM_RE = re.compile(r"^[+-]?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?$")
_INT_RE = re.compile(r"^[+-]?(0|[1-9]\d*)$")


def infer_scalar(value):
    """Turn canonical numeric strings into numbers; keep everything else (e.g. '007', IDs) as text."""
    if not isinstance(value, str):
        return value
    s = value.strip()
    if not s or not _NUM_RE.match(s):
        return value
    try:
        if _INT_RE.match(s):
            if len(s.lstrip("+-")) > 15:  # would lose precision in spreadsheets
                return value
            return int(s)
        f = float(s)
        if f != f or f in (float("inf"), float("-inf")):
            return value
        return f
    except ValueError:
        return value


_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def safe_sheet_title(name: str, existing: set[str]) -> str:
    base = _SHEET_BAD.sub("_", str(name or "Sheet")).strip("'").strip() or "Sheet"
    base = base[:31]
    title = base
    i = 2
    while title.lower() in {e.lower() for e in existing}:
        suffix = f" ({i})"
        title = base[: 31 - len(suffix)] + suffix
        i += 1
    existing.add(title)
    return title
