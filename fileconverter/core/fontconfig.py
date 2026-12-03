"""Find installed fonts on Linux using Fontconfig."""

from __future__ import annotations

import subprocess


def fontconfig_output(command: str, pattern: str, *arguments: str) -> str:
    try:
        return subprocess.check_output(
            [command, "--format", pattern, *arguments],
            encoding="utf-8",
            errors="replace",
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
