"""User-adjustable conversion options with persistence to JSON."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class Options:
    # ---- images --------------------------------------------------------------
    image_quality: int = 90              # 1-100, JPEG/WebP/AVIF/HEIC
    image_resize_mode: str = "none"      # none | percent | fit | exact
    image_resize_percent: int = 50
    image_width: int = 1920
    image_height: int = 1080
    image_background: str = "#FFFFFF"    # used when removing transparency (e.g. PNG -> JPG)
    image_keep_metadata: bool = True
    svg_scale: float = 2.0               # rasterisation scale for SVG input

    # ---- PDF -----------------------------------------------------------------
    pdf_page_size: str = "a4"            # images -> PDF page size: fit | a4 | letter | legal | a3 | a5
    pdf_orientation: str = "auto"        # auto | portrait | landscape
    pdf_margin_mm: int = 0
    pdf_render_dpi: int = 150            # PDF -> image resolution
    pdf_page_range: str = ""             # e.g. "1-3,5" (empty = all pages)

    # ---- documents -----------------------------------------------------------
    office_engine: str = "auto"          # auto | office | libreoffice | builtin
    doc_page_size: str = "a4"            # page size used by the built-in HTML/text -> PDF renderer
    doc_font_size: int = 11

    # ---- spreadsheets / data -------------------------------------------------
    csv_delimiter: str = ","
    csv_bom: bool = True                 # UTF-8 BOM so Excel opens accents correctly
    sheets_mode: str = "all"             # all | first

    # ---- audio ---------------------------------------------------------------
    audio_bitrate: int = 192             # kbps
    audio_sample_rate: int = 0           # 0 = keep
    audio_channels: int = 0              # 0 = keep, 1 = mono, 2 = stereo

    # ---- video ---------------------------------------------------------------
    video_resolution: int = 0            # target height, 0 = keep
    video_quality: str = "medium"        # high | medium | low
    video_fps: int = 0                   # 0 = keep
    video_remove_audio: bool = False
    video_smart_copy: bool = True        # remux without re-encoding when possible
    gif_fps: int = 12
    gif_width: int = 480

    # ---- general -------------------------------------------------------------
    overwrite: bool = False              # False = add " (1)" to avoid replacing files
    office_timeout: int = 600            # seconds before an Office job is aborted

    extra: dict = field(default_factory=dict)

    def copy(self, **changes) -> "Options":
        data = asdict(self)
        data.update(changes)
        return Options(**data)

    # ---- persistence -----------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Options":
        defaults = cls()
        valid = {f.name: f for f in fields(cls)}
        kwargs = {}
        for name, value in (data or {}).items():
            if name not in valid:
                continue
            default = getattr(defaults, name)
            # Keep the stored value only if it has the same type as the default.
            if isinstance(default, bool):
                if isinstance(value, bool):
                    kwargs[name] = value
            elif isinstance(default, int):
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    kwargs[name] = int(value)
            elif isinstance(default, float):
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    kwargs[name] = float(value)
            elif isinstance(default, type(value)):
                kwargs[name] = value
        opts = cls(**kwargs)
        opts.validate()
        return opts

    def validate(self) -> None:
        """Clamp values into sane ranges (protects against hand-edited settings files)."""
        self.image_quality = max(1, min(100, self.image_quality))
        self.image_resize_percent = max(1, min(1000, self.image_resize_percent))
        self.image_width = max(1, min(30000, self.image_width))
        self.image_height = max(1, min(30000, self.image_height))
        self.svg_scale = max(0.1, min(10.0, self.svg_scale))
        self.pdf_render_dpi = max(36, min(1200, self.pdf_render_dpi))
        self.pdf_margin_mm = max(0, min(100, self.pdf_margin_mm))
        self.doc_font_size = max(6, min(40, self.doc_font_size))
        self.audio_bitrate = max(32, min(512, self.audio_bitrate))
        self.gif_fps = max(1, min(50, self.gif_fps))
        self.gif_width = max(16, min(4096, self.gif_width))
        self.office_timeout = max(30, min(7200, self.office_timeout))
        if self.image_resize_mode not in ("none", "percent", "fit", "exact"):
            self.image_resize_mode = "none"
        if self.pdf_page_size not in ("fit", "a4", "letter", "legal", "a3", "a5"):
            self.pdf_page_size = "a4"
        if self.pdf_orientation not in ("auto", "portrait", "landscape"):
            self.pdf_orientation = "auto"
        if self.office_engine not in ("auto", "office", "libreoffice", "builtin"):
            self.office_engine = "auto"
        if self.video_quality not in ("high", "medium", "low"):
            self.video_quality = "medium"
        if self.sheets_mode not in ("all", "first"):
            self.sheets_mode = "all"
        if not self.csv_delimiter or len(self.csv_delimiter) != 1:
            self.csv_delimiter = ","

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> "Options":
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()


def parse_page_range(spec: str, page_count: int) -> list[int]:
    """Parse "1-3,5,8-" into zero-based page indexes. Empty/invalid spec -> all pages."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(page_count))
    pages: list[int] = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                start = int(a) if a else 1
                end = int(b) if b else page_count
            else:
                start = end = int(part)
        except ValueError:
            continue
        start = max(1, start)
        end = min(page_count, end)
        for p in range(start, end + 1):
            if p - 1 not in pages:
                pages.append(p - 1)
    return pages or list(range(page_count))
