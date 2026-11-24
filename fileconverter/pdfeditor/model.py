"""Editor data model: pages and editable objects (kept separate from the PDF until saving).

All geometry is in *unrotated* PDF page coordinates (points, origin top-left), which is the
coordinate system PyMuPDF uses for text, images and annotations. Page rotation is only a
display transform; objects rotate with their page.
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import asdict, dataclass, field

# Objects drawn into the page content when saving (in list order = z-order).
CONTENT_KINDS = {"text", "image", "rect", "ellipse", "line", "arrow", "ink", "whiteout"}
# Objects saved as PDF annotations (editable in other PDF programs).
ANNOT_KINDS = {"highlight", "underline", "strikeout", "note", "link"}
# Objects applied as permanent redactions.
REDACT_KINDS = {"redact"}
ALL_KINDS = CONTENT_KINDS | ANNOT_KINDS | REDACT_KINDS

KIND_LABELS = {
    "text": "Text", "image": "Image", "rect": "Rectangle", "ellipse": "Ellipse", "line": "Line", "arrow": "Arrow",
    "ink": "Drawing", "whiteout": "Whiteout", "highlight": "Highlight", "underline": "Underline",
    "strikeout": "Strikethrough", "note": "Note", "link": "Link", "redact": "Redaction",
}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class EditObject:
    kind: str
    id: str = field(default_factory=new_id)
    # Bounding box (x0, y0, x1, y1). For text: x0/y0 is the anchor (top-left of the text frame
    # before rotation) and x1 - x0 is the wrap width when ``wrap`` is True.
    rect: tuple = (0.0, 0.0, 0.0, 0.0)
    rotation: float = 0.0          # degrees, counter-clockwise as seen on screen
    opacity: float = 1.0
    color: str = "#000000"         # stroke / text default / markup colour
    fill: str | None = None        # fill colour of shapes
    width: float = 1.5             # stroke width
    points: list = field(default_factory=list)  # line: [[x1,y1],[x2,y2]]; ink: [[[x,y],...],...]; markup: [[x0,y0,x1,y1],...]
    text: str = ""                 # note text, link URL
    target_page: int = -1          # link target (0-based page) when text is empty
    runs: list = field(default_factory=list)    # text: paragraphs -> list of run dicts
    align: str = "left"            # text alignment: left | center | right | justify
    wrap: bool = False             # text: wrap at rect width
    line_height: float = 0.0       # text: fixed line pitch in points (0 = natural)
    image_key: str = ""            # image store key
    edited: bool = False           # text/image that replaces original page content
    keep_aspect: bool = True       # images: keep proportions when resizing

    def to_dict(self) -> dict:
        return copy.deepcopy(asdict(self))

    @classmethod
    def from_dict(cls, data: dict) -> "EditObject":
        known = {f for f in cls.__dataclass_fields__}
        obj = cls(**{k: copy.deepcopy(v) for k, v in data.items() if k in known})
        obj.rect = tuple(obj.rect)
        return obj

    def clone(self, new_identity: bool = True) -> "EditObject":
        other = EditObject.from_dict(self.to_dict())
        if new_identity:
            other.id = new_id()
        return other

    @property
    def x0(self) -> float:
        return self.rect[0]

    @property
    def y0(self) -> float:
        return self.rect[1]

    @property
    def w(self) -> float:
        return self.rect[2] - self.rect[0]

    @property
    def h(self) -> float:
        return self.rect[3] - self.rect[1]

    def translate(self, dx: float, dy: float) -> None:
        x0, y0, x1, y1 = self.rect
        self.rect = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        if self.kind == "line" or self.kind == "arrow":
            self.points = [[p[0] + dx, p[1] + dy] for p in self.points]
        elif self.kind == "ink":
            self.points = [[[p[0] + dx, p[1] + dy] for p in stroke] for stroke in self.points]
        elif self.kind in ("highlight", "underline", "strikeout"):
            self.points = [[q[0] + dx, q[1] + dy, q[2] + dx, q[3] + dy] for q in self.points]

    def plain_text(self) -> str:
        return "\n".join("".join(run.get("t", "") for run in para) for para in self.runs)


def make_run(text: str, family: str, size: float, bold: bool = False, italic: bool = False,
             color: str = "#000000", underline: bool = False, strike: bool = False) -> dict:
    return {"t": text, "f": family, "s": float(size), "b": bool(bold), "i": bool(italic), "c": color,
            "u": bool(underline), "k": bool(strike)}


@dataclass
class Removal:
    """Original page content hidden by an edit (kept even if the replacing object is deleted)."""

    kind: str                     # "text" (rect redaction of text) | "image" (an image placement)
    rect: tuple = (0.0, 0.0, 0.0, 0.0)
    xref: int = 0
    owner: str = ""               # id of the object that replaced it

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PageModel:
    src: int                      # index of the source document, -1 for a blank page
    index: int                    # page number inside the source document
    width: float                  # unrotated page width (points)
    height: float                 # unrotated page height
    rotation: int = 0             # page rotation shown / saved (0, 90, 180, 270)
    id: str = field(default_factory=new_id)
    objects: list = field(default_factory=list)          # EditObject, in z-order
    removals: list = field(default_factory=list)         # Removal
    imported_annots: list = field(default_factory=list)  # indexes of source annotations turned into objects
    form_values: dict = field(default_factory=dict)      # widget index -> value
    annots_loaded: bool = False

    def find(self, obj_id: str) -> EditObject | None:
        for o in self.objects:
            if o.id == obj_id:
                return o
        return None

    def index_of(self, obj_id: str) -> int:
        for i, o in enumerate(self.objects):
            if o.id == obj_id:
                return i
        return -1

    def snapshot(self) -> dict:
        """Everything needed to restore this page (used by undo of page deletion)."""
        return {
            "src": self.src, "index": self.index, "width": self.width, "height": self.height,
            "rotation": self.rotation, "id": self.id,
            "objects": [o.to_dict() for o in self.objects],
            "removals": [r.to_dict() for r in self.removals],
            "imported_annots": list(self.imported_annots),
            "form_values": dict(self.form_values),
            "annots_loaded": self.annots_loaded,
        }

    @classmethod
    def restore(cls, data: dict) -> "PageModel":
        p = cls(data["src"], data["index"], data["width"], data["height"], data["rotation"], data["id"])
        p.objects = [EditObject.from_dict(o) for o in data["objects"]]
        p.removals = [Removal(**r) for r in data["removals"]]
        p.imported_annots = list(data["imported_annots"])
        p.form_values = dict(data["form_values"])
        p.annots_loaded = data["annots_loaded"]
        return p

    def display_size(self) -> tuple[float, float]:
        return (self.height, self.width) if self.rotation in (90, 270) else (self.width, self.height)
