"""Persistent interface preferences (separate from conversion options)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

from ..core.paths import data_dir


@dataclass
class UiSettings:
    theme: str = "system"            # system | light | dark
    concurrency: int = max(1, min(4, (os.cpu_count() or 4) // 2))
    output_mode: str = "source"      # source | custom
    custom_dir: str = ""
    merge_images: bool = False
    open_folder_when_done: bool = False
    last_targets: dict = field(default_factory=dict)  # source format -> last chosen target
    geometry: str = ""

    @classmethod
    def load(cls) -> "UiSettings":
        path = data_dir() / "ui.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        names = {f.name for f in fields(cls)}
        defaults = cls()
        kwargs = {}
        for k, v in raw.items():
            if k in names and isinstance(v, type(getattr(defaults, k))):
                kwargs[k] = v
        s = cls(**kwargs)
        s.concurrency = max(1, min(8, s.concurrency))
        if s.theme not in ("system", "light", "dark"):
            s.theme = "system"
        if s.output_mode not in ("source", "custom"):
            s.output_mode = "source"
        return s

    def save(self) -> None:
        path = data_dir() / "ui.json"
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass
