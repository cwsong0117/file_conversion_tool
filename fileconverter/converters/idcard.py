"""ID card copy: put the front and back of an ID card on a single page, like a photocopy.

Each side comes from a photo or a scan. The card is found automatically (OpenCV edge
detection), straightened with a perspective transform and placed at its real size
(ISO/IEC 7810 ID-1: 85.60 x 53.98 mm) on an A4 or Letter page - front on the top half,
back on the bottom half. Output: PDF, JPG or PNG.
"""

from __future__ import annotations

import datetime
import functools
import io
import logging
import math
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from ..core.errors import ConversionError

log = logging.getLogger("fileconverter")

ID1_W_MM, ID1_H_MM = 85.60, 53.98
ID1_RATIO = ID1_W_MM / ID1_H_MM          # 1.5858
CORNER_MM = 3.18
PAGE_MM = {"a4": (210.0, 297.0), "letter": (215.9, 279.4)}
MARGIN_MM = 15.0
MM_PER_PT = 25.4 / 72.0

Quad = list[tuple[float, float]]  # TL, TR, BR, BL in source-image pixels


@dataclass
class CardSide:
    """One side of the card: the source picture plus how to cut the card out of it."""

    path: Path | None = None
    image: Image.Image | None = None      # already loaded picture (e.g. from a scanner)
    quad: Quad | None = None              # manual corners; None = detect automatically
    rotation: int = 0                     # extra clockwise rotation after straightening (0/90/180/270)
    auto_crop: bool = True

    def source(self) -> Image.Image:
        if self.image is None:
            if self.path is None:
                raise ConversionError("No picture was chosen for this side.")
            self.image = load_picture(self.path)
        return self.image


@dataclass
class Watermark:
    """Text printed diagonally and repeatedly across each card picture (see :func:`apply_watermark`)."""

    label: str                  # the words, e.g. "For rental application only · 25 Nov 2026"
    strength: str = "normal"    # light | normal | strong
    color: str = "red"          # red | gray | blue


@dataclass
class IdCardLayout:
    page_size: str = "a4"       # a4 | letter
    card_size: str = "actual"   # actual (85.6 x 54 mm) | large (fills half a page)
    output: str = "pdf"         # pdf | jpg | png
    rounded: bool = True        # round the card corners like a real card
    border: bool = True         # thin grey outline around each card
    dpi: int = 300              # resolution of JPG/PNG output
    watermark: Watermark | None = None   # printed over each card picture (not on the blank page)
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# loading and detection
# ---------------------------------------------------------------------------
def load_picture(path: Path) -> Image.Image:
    from .image import ensure_plugins, open_image
    from ..core.formats import detect_format

    ensure_plugins()
    fmt = detect_format(path) or "jpg"
    if fmt == "pdf":  # a scanned page saved as PDF: use its first page
        from .pdf import open_pdf, render_page

        doc = open_pdf(path)
        try:
            return render_page(doc[0], 300)
        finally:
            doc.close()
    im = open_image(path, fmt)
    try:
        im = ImageOps.exif_transpose(im) or im
    except Exception:
        pass
    if im.mode not in ("RGB", "L"):
        if im.mode in ("RGBA", "LA", "P", "PA"):
            from .image import flatten

            im = flatten(im, "#FFFFFF")
        else:
            im = im.convert("RGB")
    im.load()
    return im.convert("RGB")


def order_quad(points) -> Quad:
    """Sort four points as top-left, top-right, bottom-right, bottom-left."""
    pts = [(float(x), float(y)) for x, y in points]
    cx = sum(p[0] for p in pts) / 4
    cy = sum(p[1] for p in pts) / 4
    pts.sort(key=lambda p: math.atan2(p[1] - cy, p[0] - cx))  # clockwise in image coordinates, starting top-left-ish
    # rotate list so the point with the smallest x+y comes first
    start = min(range(4), key=lambda i: pts[i][0] + pts[i][1])
    pts = pts[start:] + pts[:start]
    return pts


def _side_lengths(q: Quad) -> tuple[float, float]:
    def d(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])

    width = (d(q[0], q[1]) + d(q[3], q[2])) / 2
    height = (d(q[0], q[3]) + d(q[1], q[2])) / 2
    return width, height


def _plausible(q: Quad, img_w: int, img_h: int) -> bool:
    w, h = _side_lengths(q)
    if min(w, h) < 20:
        return False
    ratio = max(w, h) / min(w, h)
    if not 1.2 <= ratio <= 2.1:
        return False
    # a quad that hugs the whole frame is the photo border, not a card
    margin = 0.015 * max(img_w, img_h)
    touching = sum(
        1
        for x, y in q
        if x <= margin or y <= margin or x >= img_w - margin or y >= img_h - margin
    )
    return touching < 3


def detect_card_quad(img: Image.Image) -> Quad | None:
    """Find the card's four corners in a photo or scan. Returns None if no card-shaped outline is found."""
    try:
        import cv2
        import numpy as np
    except Exception:  # OpenCV missing: no automatic cropping
        log.warning("OpenCV not available; automatic card detection disabled")
        return None

    w, h = img.size
    scale = min(1.0, 1000.0 / max(w, h))
    small = img.convert("RGB")
    if scale < 1.0:
        small = small.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.BILINEAR)
    arr = np.asarray(small)[:, :, ::-1].copy()
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    sh, sw = gray.shape
    total = float(sh * sw)
    candidates: list[tuple[float, np.ndarray, np.ndarray]] = []

    def consider(contours):
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
            area = cv2.contourArea(c)
            if area < 0.06 * total:
                break
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.02 * peri, True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                quad = approx.reshape(4, 2).astype(float)
            else:
                rect = cv2.minAreaRect(c)
                rw, rh = rect[1]
                if rw * rh <= 0 or area / (rw * rh) < 0.82:  # outline must fill its bounding box (rounded corners are fine)
                    continue
                quad = cv2.boxPoints(rect).astype(float)
            q = order_quad(quad)
            if _plausible(q, sw, sh):
                candidates.append((area, np.array(q), c))

    kernel = np.ones((3, 3), np.uint8)
    # 1) outlines from edges, from faint to strong contrast
    for lo, hi in ((15, 45), (30, 90), (50, 150), (80, 200)):
        edges = cv2.Canny(gray, lo, hi)
        edges = cv2.dilate(edges, kernel, iterations=2)
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        consider(contours)
    # 2) everything that differs from the background colour (white card on white scanner glass)
    strip = max(2, int(0.02 * min(sw, sh)))
    border = np.concatenate([arr[:strip].reshape(-1, 3), arr[-strip:].reshape(-1, 3),
                             arr[:, :strip].reshape(-1, 3), arr[:, -strip:].reshape(-1, 3)])
    background = np.median(border, axis=0)
    diff = np.abs(arr.astype(np.int16) - background.astype(np.int16)).max(axis=2).astype(np.uint8)
    diff = cv2.GaussianBlur(diff, (5, 5), 0)
    for thr in (10, 18, 30):
        mask = (diff > thr).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        consider(contours)
    # 3) card clearly lighter or darker than the background
    if not candidates:
        _t, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        for m in (mask, 255 - mask):
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
            contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            consider(contours)
    if not candidates:
        return None
    _area, best, contour = max(candidates, key=lambda t: t[0])
    best = _refine_corners(contour, best)
    return [(float(x) / scale, float(y) / scale) for x, y in best]


def _refine_corners(contour, quad):
    """Fit a straight line to each side of the outline and intersect them.

    Gives exact corners even though ID cards have rounded corners and the polygon
    approximation lands somewhere on the curve.
    """
    import cv2
    import numpy as np

    pts = contour.reshape(-1, 2).astype(np.float64)
    q = np.asarray(quad, dtype=np.float64)
    dists = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        ab = b - a
        length2 = float(ab @ ab) or 1.0
        t = ((pts - a) @ ab) / length2
        proj = a + np.outer(t, ab)
        d = np.linalg.norm(pts - proj, axis=1)
        d[(t < 0.12) | (t > 0.88)] = np.inf  # ignore the rounded corner areas
        d[d > 0.06 * np.sqrt(length2)] = np.inf
        dists.append(d)
    side_of = np.argmin(np.vstack(dists), axis=0)
    best_d = np.min(np.vstack(dists), axis=0)
    lines = []
    centre = q.mean(axis=0)
    for i in range(4):
        sel = pts[(side_of == i) & np.isfinite(best_d)]
        if len(sel) < 5:
            return quad
        vx, vy, x0, y0 = cv2.fitLine(sel.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        # The outline was thickened while closing gaps; move each side ~2 px inwards so
        # no sliver of the background ends up on the card.
        nx, ny = -vy, vx
        if (centre[0] - x0) * nx + (centre[1] - y0) * ny < 0:
            nx, ny = -nx, -ny
        x0, y0 = x0 + 2.0 * nx, y0 + 2.0 * ny
        lines.append((float(vx), float(vy), float(x0), float(y0)))
    refined = []
    for i in range(4):
        (vx1, vy1, x1, y1), (vx2, vy2, x2, y2) = lines[i - 1], lines[i]
        det = vx1 * (-vy2) - vy1 * (-vx2)
        if abs(det) < 1e-6:
            return quad
        s = ((x2 - x1) * (-vy2) - (y2 - y1) * (-vx2)) / det
        refined.append((x1 + s * vx1, y1 + s * vy1))
    diag = float(np.linalg.norm(q[0] - q[2]))
    if any(np.hypot(r[0] - o[0], r[1] - o[1]) > 0.08 * diag for r, o in zip(refined, q)):
        return quad  # refinement went astray; keep the original corners
    return np.array(refined)


# ---------------------------------------------------------------------------
# straightening
# ---------------------------------------------------------------------------
def card_aspect(quad: Quad) -> float:
    """Estimated width/height of the card; snapped to the ID-1 shape when close."""
    w, h = _side_lengths(quad)
    ratio = w / h if h else ID1_RATIO
    landscape = ratio >= 1
    r = ratio if landscape else 1 / ratio
    if abs(r - ID1_RATIO) / ID1_RATIO < 0.15:
        r = ID1_RATIO
    return r if landscape else 1 / r


def warp_card(img: Image.Image, quad: Quad, max_side: int = 2400) -> Image.Image:
    """Cut the quadrilateral out of the picture and make it a straight rectangle."""
    import cv2
    import numpy as np

    q = order_quad(quad)
    w_src, h_src = _side_lengths(q)
    aspect = card_aspect(q)
    long_side = int(min(max_side, max(1011, max(w_src, h_src))))
    if aspect >= 1:
        out_w, out_h = long_side, int(round(long_side / aspect))
    else:
        out_w, out_h = int(round(long_side * aspect)), long_side
    src = np.array(q, dtype=np.float32)
    dst = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(src, dst)
    arr = np.asarray(img.convert("RGB"))
    warped = cv2.warpPerspective(arr, matrix, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return Image.fromarray(warped)


def straighten(img: Image.Image, quad: Quad | None) -> Image.Image:
    """Card cut out along ``quad`` (or the whole picture), turned landscape when it is an ID-1 card."""
    if quad is None:
        return img.copy()
    card = warp_card(img, quad)
    if card.height > card.width * 1.05 and abs(card.height / card.width - ID1_RATIO) / ID1_RATIO < 0.15:
        card = card.rotate(90, expand=True)  # ID-1 cards are landscape
    return card


def rotate_card(card: Image.Image, rotation: int) -> Image.Image:
    rotation %= 360
    return card.rotate(-rotation, expand=True) if rotation else card


def prepare_card(side: CardSide) -> tuple[Image.Image, bool]:
    """Return (card picture, cropped?) - cropped is False when the whole picture is used."""
    img = side.source()
    quad = side.quad
    if quad is None and side.auto_crop:
        quad = detect_card_quad(img)
    return rotate_card(straighten(img, quad), side.rotation), quad is not None


def save_page(front: Image.Image, back: Image.Image | None, layout: IdCardLayout, dst: Path) -> Path:
    """Write already prepared card pictures as a page (PDF, JPG or PNG)."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if layout.output == "pdf":
        return write_pdf(front, back, layout, dst)
    page = render_page_image(front, back, layout)
    if layout.output == "png":
        page.save(dst, "PNG", dpi=(layout.dpi, layout.dpi))
    else:
        page.save(dst, "JPEG", quality=92, optimize=True, dpi=(layout.dpi, layout.dpi), subsampling=0)
    return dst


# ---------------------------------------------------------------------------
# page layout
# ---------------------------------------------------------------------------
@dataclass
class Placement:
    image: Image.Image
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float
    radius_mm: float


def _slot_size(card: Image.Image, layout: IdCardLayout, box_w: float, box_h: float) -> tuple[float, float, float]:
    ratio = card.width / card.height
    if layout.card_size == "large":
        w = box_w
        h = w / ratio
        if h > box_h:
            h = box_h
            w = h * ratio
    else:  # real ID-1 size, matching the picture's orientation
        if abs(ratio - ID1_RATIO) / ID1_RATIO < 0.2:
            w, h = ID1_W_MM, ID1_H_MM
        elif abs(1 / ratio - ID1_RATIO) / ID1_RATIO < 0.2:
            w, h = ID1_H_MM, ID1_W_MM
        else:  # unusual shape: longest side = 85.6 mm
            if ratio >= 1:
                w, h = ID1_W_MM, ID1_W_MM / ratio
            else:
                w, h = ID1_W_MM * ratio, ID1_W_MM
        scale = min(1.0, box_w / w, box_h / h)
        w, h = w * scale, h * scale
    radius = CORNER_MM * (min(w, h) / ID1_H_MM) if layout.rounded else 0.0
    return w, h, radius


def plan_page(front: Image.Image, back: Image.Image | None, layout: IdCardLayout) -> tuple[tuple[float, float], list[Placement]]:
    page_w, page_h = PAGE_MM.get(layout.page_size, PAGE_MM["a4"])
    gap = 10.0
    box_w = page_w - 2 * MARGIN_MM
    half_h = (page_h - 2 * MARGIN_MM - gap) / 2
    placements = []
    for i, card in enumerate(c for c in (front, back) if c is not None):
        w, h, r = _slot_size(card, layout, box_w, half_h)
        box_top = MARGIN_MM + i * (half_h + gap)
        x = (page_w - w) / 2
        y = box_top + (half_h - h) / 2
        placements.append(Placement(card, x, y, w, h, r))
    return (page_w, page_h), placements


def _rounded(img: Image.Image, radius_px: int) -> Image.Image:
    if radius_px <= 0:
        return img
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=radius_px, fill=255)
    out = Image.new("RGB", img.size, (255, 255, 255))
    out.paste(img, (0, 0), mask)
    return out


# ---------------------------------------------------------------------------
# watermark
# ---------------------------------------------------------------------------
# A visible mark across each card picture so a soft copy that was sent to someone can't simply be reused for
# something else. It is drawn into the pixels (PDF and picture output alike), so opening the saved file can't
# switch it off. The Android app draws the same mark the same way.
WATERMARK_MAX_TEXT = 60
WATERMARK_SUGGESTIONS = (
    "For verification only",
    "For rental application only",
    "For job application only",
    "For bank use only",
)
WATERMARK_STRENGTHS = ("light", "normal", "strong")
WATERMARK_COLORS = ("red", "gray", "blue")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_WM_ALPHA = {"light": 60, "normal": 95, "strong": 140}                  # out of 255
_WM_RGB = {"red": (200, 25, 35), "gray": (55, 55, 62), "blue": (18, 62, 175)}


def date_label(day: datetime.date | None = None) -> str:
    """'25 Nov 2026' with English month names regardless of the system language."""
    day = day or datetime.date.today()
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def watermark_label(text: str, date: str | None = None) -> str:
    """The words printed on the copy: the text, then the date."""
    parts = [" ".join((text or "").split())[:WATERMARK_MAX_TEXT].strip(), (date or "").strip()]
    return " · ".join(p for p in parts if p)


def make_watermark(text: str, add_date: bool = True, strength: str = "normal", color: str = "red",
                   today: datetime.date | None = None) -> Watermark | None:
    """What to print, or None when there is nothing to print."""
    label = watermark_label(text, date_label(today) if add_date else None)
    if not label:
        return None
    return Watermark(label, strength if strength in _WM_ALPHA else "normal", color if color in _WM_RGB else "red")


@functools.lru_cache(maxsize=32)
def _watermark_font(size: int, script: str):
    if sys.platform.startswith("linux"):
        path, index = _watermark_linux_face(script)
        if path:
            try:
                return ImageFont.truetype(path, size, index=index)
            except OSError:
                pass
    fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    names = {
        "hangul": ("malgunbd.ttf", "msyhbd.ttc"),
        "kana": ("YuGothB.ttc", "msyhbd.ttc"),
        "cjk": ("msyhbd.ttc", "YuGothB.ttc", "malgunbd.ttf", "simhei.ttf"),
    }.get(script, ()) + ("segoeuib.ttf", "arialbd.ttf", "verdanab.ttf")
    for name in names:
        try:
            return ImageFont.truetype(str(fonts / name), size)
        except OSError:
            continue
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf"):  # other systems
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@functools.lru_cache(maxsize=4)
def _watermark_linux_face(script: str) -> tuple[str, int]:
    from ..core.fontconfig import fontconfig_output

    language = {"hangul": "ko", "kana": "ja", "cjk": "zh-cn"}.get(script, "en")
    match = fontconfig_output("fc-match", "%{file}\t%{index}", f"sans-serif:style=Bold:lang={language}")
    file, _, index = match.partition("\t")
    return file, int(index) & 0xFFFF if index.isdecimal() else 0


def _script_of(label: str) -> str:
    if any("\uac00" <= ch <= "\ud7af" or "\u1100" <= ch <= "\u11ff" for ch in label):
        return "hangul"
    if any("\u3040" <= ch <= "\u30ff" for ch in label):
        return "kana"
    if any(ord(ch) >= 0x2E80 for ch in label):
        return "cjk"
    return "latin"


def apply_watermark(card: Image.Image, wm: Watermark, radius_px: int = 0) -> Image.Image:
    """The card picture with the watermark printed across it, inside the rounded corners.

    Sizes are relative to the picture (one line spans about 60 % of its width), so a card looks the same in the
    live preview, on the page and in the PDF. Text with a light outline is drawn at -30 degrees, repeated in
    staggered rows, so cropping a piece of the card does not remove the mark.
    """
    label = (wm.label or "").strip()
    if not label:
        return card
    w, h = card.size
    script = _script_of(label)
    per_unit = _watermark_font(100, script).getlength(label) / 100.0
    size = round(min(max(0.6 * w / per_unit, 0.03 * w), 0.10 * w))
    size = max(size, 6)
    font = _watermark_font(size, script)
    step_x = font.getlength(label) + size * 2.0
    step_y = size * 3.2
    side = int(math.ceil(math.hypot(w, h))) + 4          # big enough to cover the card after rotating
    centre = side / 2.0
    fill_mask = Image.new("L", (side, side), 0)
    halo_mask = Image.new("L", (side, side), 0)
    fill_draw = ImageDraw.Draw(fill_mask)
    halo_draw = ImageDraw.Draw(halo_mask)
    halo = max(1, round(size * 0.08))
    y = centre % step_y - step_y
    while y < side + size:
        row = round((y - centre) / step_y)
        x = (centre - font.getlength(label) / 2.0) % step_x - step_x - (step_x / 2.0 if row % 2 else 0.0)
        while x < side:
            halo_draw.text((x, y), label, font=font, fill=255, anchor="ls", stroke_width=halo, stroke_fill=255)
            fill_draw.text((x, y), label, font=font, fill=255, anchor="ls")
            x += step_x
        y += step_y
    left, top = (side - w) // 2, (side - h) // 2
    box = (left, top, left + w, top + h)
    fill_mask = fill_mask.rotate(30, resample=Image.Resampling.BICUBIC).crop(box)
    halo_mask = halo_mask.rotate(30, resample=Image.Resampling.BICUBIC).crop(box)
    clip = None
    if radius_px > 0:
        clip = Image.new("L", (w, h), 0)
        ImageDraw.Draw(clip).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius_px, fill=255)

    def faded(mask: Image.Image, alpha: int) -> Image.Image:
        mask = mask.point(lambda v: v * alpha // 255)
        return ImageChops.multiply(mask, clip) if clip is not None else mask

    alpha = _WM_ALPHA.get(wm.strength, _WM_ALPHA["normal"])
    out = card.convert("RGB").copy()
    out.paste((255, 255, 255), mask=faded(halo_mask, alpha * 3 // 4))      # light outline first, for dark areas
    out.paste(_WM_RGB.get(wm.color, _WM_RGB["red"]), mask=faded(fill_mask, alpha))
    return out


def render_page_image(front: Image.Image, back: Image.Image | None, layout: IdCardLayout, dpi: int | None = None) -> Image.Image:
    """The composed page as a picture (also used for the live preview)."""
    dpi = dpi or layout.dpi
    (pw, ph), placements = plan_page(front, back, layout)
    px = dpi / 25.4
    page = Image.new("RGB", (max(1, round(pw * px)), max(1, round(ph * px))), (255, 255, 255))
    draw = ImageDraw.Draw(page)
    for pl in placements:
        size = (max(1, round(pl.w_mm * px)), max(1, round(pl.h_mm * px)))
        card = pl.image.resize(size, Image.Resampling.LANCZOS)
        radius = round(pl.radius_mm * px)
        card = _rounded(card, radius)
        if layout.watermark is not None:
            card = apply_watermark(card, layout.watermark, radius)
        x, y = round(pl.x_mm * px), round(pl.y_mm * px)
        page.paste(card, (x, y))
        if layout.border:
            draw.rounded_rectangle([x, y, x + size[0] - 1, y + size[1] - 1], radius=radius, outline=(185, 185, 185), width=max(1, round(dpi / 150)))
    return page


def write_pdf(front: Image.Image, back: Image.Image | None, layout: IdCardLayout, dst: Path) -> Path:
    import pymupdf

    (pw, ph), placements = plan_page(front, back, layout)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=pw / MM_PER_PT, height=ph / MM_PER_PT)
        for pl in placements:
            # keep at least 300 dpi at the printed size, never upscale beyond the source
            target_w = round(pl.w_mm / 25.4 * 300)
            card = pl.image
            if card.width > target_w * 2:
                card = card.resize((target_w * 2, max(1, round(card.height * target_w * 2 / card.width))), Image.Resampling.LANCZOS)
            radius_px = round(pl.radius_mm * card.width / pl.w_mm)
            card = _rounded(card, radius_px)
            if layout.watermark is not None:
                card = apply_watermark(card, layout.watermark, radius_px)
            buf = io.BytesIO()
            card.save(buf, "JPEG", quality=92, optimize=True, dpi=(300, 300))
            rect = pymupdf.Rect(pl.x_mm / MM_PER_PT, pl.y_mm / MM_PER_PT, (pl.x_mm + pl.w_mm) / MM_PER_PT, (pl.y_mm + pl.h_mm) / MM_PER_PT)
            page.insert_image(rect, stream=buf.getvalue())
            if layout.border:
                rel = min(0.5, pl.radius_mm / min(pl.w_mm, pl.h_mm)) if pl.radius_mm else None
                page.draw_rect(rect, color=(0.73, 0.73, 0.73), width=0.6, radius=rel)
        doc.set_metadata({"title": "ID card copy", "creator": "File Conversion Tool"})
        doc.save(str(dst), garbage=3, deflate=True)
    finally:
        doc.close()
    return dst


def make_id_page(front: CardSide, back: CardSide | None, dst: Path, layout: IdCardLayout | None = None) -> tuple[Path, list[str]]:
    """Create the page. Returns (output path, notes for the user)."""
    layout = layout or IdCardLayout()
    notes: list[str] = []
    front_img, front_cropped = prepare_card(front)
    back_img = None
    if back is not None and (back.path is not None or back.image is not None):
        back_img, back_cropped = prepare_card(back)
        if back.auto_crop and back.quad is None and not back_cropped:
            notes.append("The card edges were not found on the back picture; the whole picture was used.")
    if front.auto_crop and front.quad is None and not front_cropped:
        notes.insert(0, "The card edges were not found on the front picture; the whole picture was used.")
    return save_page(front_img, back_img, layout, dst), notes


# ---------------------------------------------------------------------------
# scanner (Windows Image Acquisition)
# ---------------------------------------------------------------------------
WIA_FORMAT_JPEG = "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}"


def scan_with_wia(target: Path) -> Path | None:
    """Show Windows' scan dialog and save the scanned picture. None if the user cancelled."""
    try:
        import win32com.client
    except ImportError as exc:
        raise ConversionError("Scanning needs Windows Image Acquisition, which is not available.") from exc
    try:
        dialog = win32com.client.Dispatch("WIA.CommonDialog")
        # scanner, colour, best quality, JPEG, don't force device choice, show the scanner's own UI, no error on cancel
        image = dialog.ShowAcquireImage(1, 1, 131072, WIA_FORMAT_JPEG, False, True, False)
    except Exception as exc:  # pywintypes.com_error
        code = getattr(exc, "hresult", None) or (exc.args[0] if exc.args else None)
        text = str(exc)
        if code in (-2145320939, 0x80210015) or "0x80210015" in text or "No WIA device" in text:
            raise ConversionError("No scanner was found. Connect and switch on a scanner, or use photos of the card instead.") from exc
        raise ConversionError(f"Scanning failed: {exc}") from exc
    if image is None:
        return None
    target = Path(target)
    if target.exists():
        target.unlink()
    image.SaveFile(str(target))
    return target
