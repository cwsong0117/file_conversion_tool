"""Small bridge to shared converter settings (kept separate to avoid import cycles)."""

from __future__ import annotations


def ensure_pymupdf_configured() -> None:
    from ..converters import configure_pymupdf

    configure_pymupdf()
