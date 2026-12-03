"""Start the PDF Editor (a separate program installed next to this one)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from ..core.paths import is_frozen

log = logging.getLogger(__name__)


def pdf_editor_command() -> list[str] | None:
    """Command line that starts the PDF Editor, or None when it is not available."""
    if is_frozen():
        exe = Path(sys.executable).parent / ("PDFEditor.exe" if sys.platform == "win32" else "PDFEditor")
        return [str(exe)] if exe.is_file() else None
    script = Path(__file__).resolve().parents[2] / "run_pdfeditor.py"
    if not script.is_file():
        return None
    python = Path(sys.executable)
    if sys.platform == "win32":
        windowed = python.with_name("pythonw.exe")
        if windowed.is_file():
            python = windowed
    return [str(python), str(script)]


def launch_pdf_editor(path: str | os.PathLike | None = None) -> bool:
    """Open the PDF Editor (optionally with a file). Returns False when it could not be started."""
    cmd = pdf_editor_command()
    if not cmd:
        return False
    if path:
        cmd.append(str(path))
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(cmd, close_fds=True, creationflags=flags, cwd=str(Path.home()))
    except OSError:
        log.exception("could not start the PDF Editor")
        return False
    return True
