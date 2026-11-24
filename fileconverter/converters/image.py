"""Image conversion: raster formats via Pillow (+ pillow-heif), SVG and image->PDF via PyMuPDF."""

from __future__ import annotations

import io
import logging
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

from ..core.errors import ConversionError
from ..core.formats import detect_format
from ..core.registry import Converter, JobContext, matrix
from ._util import numbered

log = logging.getLogger("fileconverter")

# Allow large photos/scans but still refuse decompression bombs.
Image.MAX_IMAGE_PIXELS = 400_000_000

RASTER_INPUTS = ["jpg", "png", "webp", "gif", "bmp", "tiff", "ico", "heic", "avif", "tga", "ppm", "jp2", "psd", "pcx", "emf", "wmf"]
RASTER_OUTPUTS = ["jpg", "png", "webp", "gif", "bmp", "tiff", "ico", "heic", "avif", "tga", "ppm", "jp2", "pcx"]
ANIMATED_SOURCES = {"gif", "webp", "png", "avif"}
ANIMATED_OUTPUTS = {"gif", "webp"}
LOSSY_SOURCES = {"jpg", "webp", "heic", "avif", "jp2"}

PIL_FORMAT = {
    "jpg": "JPEG", "png": "PNG", "webp": "WEBP", "gif": "GIF", "bmp": "BMP", "tiff": "TIFF",
    "ico": "ICO", "heic": "HEIF", "avif": "AVIF", "tga": "TGA", "ppm": "PPM", "jp2": "JPEG2000", "pcx": "PCX",
}
ALLOWED_MODES = {
    "jpg": {"RGB", "L", "CMYK"},
    "png": {"RGB", "RGBA", "L", "LA", "P", "1", "I;16"},
    "webp": {"RGB", "RGBA"},
    "gif": {"P", "L", "RGB", "RGBA"},
    "bmp": {"RGB", "L", "P", "1"},
    "tiff": {"RGB", "RGBA", "L", "LA", "CMYK", "1", "P", "I;16"},
    "ico": {"RGBA"},
    "heic": {"RGB", "RGBA"},
    "avif": {"RGB", "RGBA"},
    "tga": {"RGB", "RGBA", "L", "P"},
    "ppm": {"RGB", "L", "1"},
    "jp2": {"RGB", "RGBA", "L", "LA"},
    "pcx": {"RGB", "L", "P", "1"},
}
ALPHA_OK = {"png", "webp", "gif", "tiff", "ico", "heic", "avif", "tga", "jp2"}
METADATA_OK = {"jpg", "png", "webp", "tiff", "heic", "avif"}
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]

PAPER_SIZES = {
    "a4": (595.276, 841.89),
    "letter": (612.0, 792.0),
    "legal": (612.0, 1008.0),
    "a3": (841.89, 1190.551),
    "a5": (419.528, 595.276),
}

_heif_ready = False


def ensure_plugins() -> None:
    global _heif_ready
    if _heif_ready:
        return
    _heif_ready = True
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except Exception:  # pragma: no cover - optional dependency
        log.warning("pillow-heif not available; HEIC support disabled", exc_info=True)


# ---------------------------------------------------------------------------
# loading / normalising
# ---------------------------------------------------------------------------
def render_svg(path: Path, scale: float = 2.0) -> Image.Image:
    import pymupdf

    try:
        doc = pymupdf.open(str(path), filetype="svg")
    except Exception as exc:
        raise ConversionError("The SVG file could not be read (invalid or unsupported SVG).") from exc
    try:
        page = doc[0]
        rect = page.rect
        longest = max(rect.width, rect.height, 1)
        scale = min(scale, 16000 / longest)  # keep the bitmap a sane size
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
        im = Image.open(io.BytesIO(pix.tobytes("png")))
        im.load()
        return im
    finally:
        doc.close()


def open_image(path: Path, fmt: str, ctx: JobContext | None = None) -> Image.Image:
    if fmt == "svg":
        return render_svg(path, ctx.options.svg_scale if ctx else 2.0)
    ensure_plugins()
    try:
        im = Image.open(path)
        if fmt in ("emf", "wmf"):
            im.load()
    except Image.DecompressionBombError:
        raise
    except Exception as exc:
        raise ConversionError("The image could not be read. The file may be damaged or in an unsupported variant.") from exc
    return im


def has_alpha(im: Image.Image) -> bool:
    if im.mode in ("RGBA", "LA", "PA", "La", "RGBa"):
        return True
    return im.mode == "P" and "transparency" in im.info


def parse_color(value: str) -> tuple[int, int, int]:
    value = (value or "#FFFFFF").strip().lstrip("#")
    try:
        if len(value) == 3:
            value = "".join(c * 2 for c in value)
        return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    except (ValueError, IndexError):
        return 255, 255, 255


def flatten(im: Image.Image, background: str) -> Image.Image:
    rgba = im.convert("RGBA")
    base = Image.new("RGB", rgba.size, parse_color(background))
    base.paste(rgba, mask=rgba.getchannel("A"))
    base.info = {k: v for k, v in im.info.items() if k in ("dpi", "exif")}
    return base


def to_8bit(im: Image.Image) -> Image.Image:
    if im.mode in ("I;16", "I;16B", "I;16L", "I;16N", "I", "F"):
        work = im if im.mode in ("I", "F") else im.convert("I")
        lo, hi = work.getextrema()
        if hi is None or hi <= 255 and (lo or 0) >= 0:
            return work.convert("L")
        scale = 255.0 / float(hi) if hi else 1.0
        out = work.point(lambda v: v * scale)
        return out.convert("L")
    return im


def cmyk_to_rgb(im: Image.Image) -> Image.Image:
    icc = im.info.get("icc_profile")
    out = None
    if icc:
        try:
            from PIL import ImageCms

            src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            out = ImageCms.profileToProfile(im, src_profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
        except Exception:
            out = None
    if out is None:
        out = im.convert("RGB")
    out.info.pop("icc_profile", None)
    return out


def conform(im: Image.Image, dst: str, background: str) -> Image.Image:
    """Convert ``im`` to a pixel mode the target format can store."""
    allowed = ALLOWED_MODES[dst]
    if im.mode.startswith("I") and im.mode != "I;16" or im.mode == "F":
        im = to_8bit(im)
    elif im.mode == "I;16" and "I;16" not in allowed:
        im = to_8bit(im)
    if im.mode == "CMYK" and "CMYK" not in allowed:
        im = cmyk_to_rgb(im)
    elif im.mode not in ("RGB", "RGBA", "L", "LA", "P", "1", "CMYK", "I;16"):
        im = im.convert("RGBA" if has_alpha(im) else "RGB")
    alpha = has_alpha(im)
    if alpha and dst not in ALPHA_OK:
        im = flatten(im, background)
        alpha = False
    if im.mode not in allowed:
        if im.mode in ("P", "PA"):
            im = im.convert("RGBA" if alpha else "RGB")
        if im.mode not in allowed:
            if alpha and "RGBA" in allowed:
                im = im.convert("RGBA")
            elif "RGB" in allowed:
                im = im.convert("RGB")
            else:
                im = im.convert("RGBA")
    return im


def resize(im: Image.Image, ctx: JobContext) -> Image.Image:
    o = ctx.options
    w, h = im.size
    if o.image_resize_mode == "percent":
        nw, nh = round(w * o.image_resize_percent / 100), round(h * o.image_resize_percent / 100)
    elif o.image_resize_mode == "fit":
        scale = min(o.image_width / w, o.image_height / h, 1.0)
        nw, nh = round(w * scale), round(h * scale)
    elif o.image_resize_mode == "exact":
        nw, nh = o.image_width, o.image_height
    else:
        return im
    nw, nh = max(1, nw), max(1, nh)
    if (nw, nh) == (w, h):
        return im
    if im.mode in ("P", "1", "PA"):
        im = im.convert("RGBA" if has_alpha(im) else "RGB")
    info = dict(im.info)
    out = im.resize((nw, nh), Image.Resampling.LANCZOS)
    out.info.update({k: v for k, v in info.items() if k in ("icc_profile", "exif", "dpi", "duration", "loop")})
    return out


def _pad_square(im: Image.Image) -> Image.Image:
    im = im.convert("RGBA")
    if max(im.size) > 256:
        im.thumbnail((256, 256), Image.Resampling.LANCZOS)
    side = max(im.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    return canvas


# ---------------------------------------------------------------------------
# saving
# ---------------------------------------------------------------------------
def save_image(
    im: Image.Image,
    path: Path,
    dst: str,
    ctx: JobContext,
    frames: list[Image.Image] | None = None,
    durations: list[int] | None = None,
    loop: int = 0,
    metadata: dict | None = None,
) -> None:
    ensure_plugins()  # HEIF writer must be registered even when the source was not opened by Pillow (PDF, SVG)
    o = ctx.options
    q = o.image_quality
    params: dict = {}
    if dst == "jpg":
        params = {"quality": q, "optimize": True}
        if q >= 95:
            params["subsampling"] = 0
    elif dst == "webp":
        params = {"quality": q, "method": 4}
        if q >= 100:
            params["lossless"] = True
    elif dst == "avif":
        params = {"quality": q, "speed": 6}
    elif dst == "heic":
        params = {"quality": q}
    elif dst == "png":
        params = {"compress_level": 6}
    elif dst == "tiff":
        params = {"compression": "tiff_lzw"}
    elif dst == "tga":
        params = {"compression": "tga_rle"}
    elif dst == "jp2":
        if q < 100:
            params = {"irreversible": True, "quality_mode": "rates", "quality_layers": [max(1.0, (100 - q) / 2.0)]}
    elif dst == "ico":
        side = max(im.size)
        params = {"sizes": [(s, s) for s in ICO_SIZES if s <= side] or [(16, 16)]}
    if "dpi" in im.info and dst in ("jpg", "png", "tiff", "bmp"):
        try:
            dpi = tuple(float(v) for v in im.info["dpi"])[:2]
            if all(0 < d < 10000 for d in dpi):
                params["dpi"] = dpi
        except (TypeError, ValueError):
            pass

    meta_params: dict = {}
    if o.image_keep_metadata and dst in METADATA_OK and metadata:
        if metadata.get("exif"):
            meta_params["exif"] = metadata["exif"]
        if metadata.get("icc_profile") and im.mode in ("RGB", "RGBA", "L", "LA", "CMYK"):
            meta_params["icc_profile"] = metadata["icc_profile"]

    if frames:
        params.update({"save_all": True, "append_images": frames, "duration": durations or 100, "loop": loop})
        if dst == "gif":
            params["disposal"] = 2
            params.pop("optimize", None)

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        im.save(path, PIL_FORMAT[dst], **params, **meta_params)
    except Exception:
        if not meta_params:
            raise
        log.info("saving with metadata failed, retrying without", exc_info=True)
        im.save(path, PIL_FORMAT[dst], **params)


def _metadata(im: Image.Image) -> dict:
    meta: dict = {}
    try:
        exif = im.getexif()
        if exif and len(exif):
            exif[0x0112] = 1  # orientation already applied to the pixels
            meta["exif"] = exif.tobytes()
    except Exception:
        pass
    if im.info.get("icc_profile"):
        meta["icc_profile"] = im.info["icc_profile"]
    return meta


def _prepare_still(im: Image.Image, src_fmt: str, dst: str, ctx: JobContext) -> tuple[Image.Image, dict]:
    if src_fmt not in ("svg", "emf", "wmf"):
        try:
            im = ImageOps.exif_transpose(im) or im
        except Exception:
            log.debug("exif_transpose failed", exc_info=True)
    meta = _metadata(im)
    was_cmyk = im.mode == "CMYK"
    im = resize(im, ctx)
    if dst == "ico":
        im = _pad_square(im)
    im = conform(im, dst, ctx.options.image_background)
    if was_cmyk and im.mode != "CMYK":
        meta.pop("icc_profile", None)
    return im, meta


def convert_image(src: Path, dst: Path, src_fmt: str, dst_fmt: str, ctx: JobContext) -> list[Path]:
    im = open_image(src, src_fmt, ctx)
    try:
        n_frames = getattr(im, "n_frames", 1) or 1
        # Only real animations count; PSD layers, MPO pairs, ICO sizes etc. use the default frame.
        animated = bool(getattr(im, "is_animated", False)) and n_frames > 1 and src_fmt in ANIMATED_SOURCES

        if animated and dst_fmt in ANIMATED_OUTPUTS:
            frames: list[Image.Image] = []
            durations: list[int] = []
            default_duration = im.info.get("duration", 100) or 100
            for i, frame in enumerate(ImageSequence.Iterator(im)):
                ctx.progress(i / n_frames * 0.9, f"Frame {i + 1}/{n_frames}")
                f = resize(frame.convert("RGBA"), ctx)
                frames.append(conform(f, dst_fmt, ctx.options.image_background))
                durations.append(int(frame.info.get("duration", default_duration) or default_duration))
            loop = int(im.info.get("loop", 0) or 0)
            ctx.progress(0.92, "Saving")
            save_image(frames[0], dst, dst_fmt, ctx, frames=frames[1:], durations=durations, loop=loop)
            return [dst]

        if src_fmt == "tiff" and n_frames > 1:
            outputs = []
            for i in range(n_frames):
                ctx.progress(i / n_frames, f"Page {i + 1}/{n_frames}")
                im.seek(i)
                page, meta = _prepare_still(im.copy(), src_fmt, dst_fmt, ctx)
                out = numbered(dst, i, n_frames)
                save_image(page, out, dst_fmt, ctx, metadata=meta)
                outputs.append(out)
            return outputs

        if animated:
            ctx.warn("Only the first frame of the animation was converted.")
            im.seek(0)
        still, meta = _prepare_still(im, src_fmt, dst_fmt, ctx)
        ctx.progress(0.6, "Saving")
        save_image(still, dst, dst_fmt, ctx, metadata=meta)
        return [dst]
    finally:
        try:
            im.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# images -> PDF
# ---------------------------------------------------------------------------
def _page_size(w_pt: float, h_pt: float, ctx: JobContext) -> tuple[float, float]:
    o = ctx.options
    margin = o.pdf_margin_mm * 72 / 25.4
    if o.pdf_page_size == "fit":
        return w_pt + 2 * margin, h_pt + 2 * margin
    pw, ph = PAPER_SIZES.get(o.pdf_page_size, PAPER_SIZES["a4"])
    landscape = o.pdf_orientation == "landscape" or (o.pdf_orientation == "auto" and w_pt > h_pt)
    return (ph, pw) if landscape else (pw, ph)


def _fit_rect(page_rect, w: float, h: float, margin: float):
    import pymupdf

    box = pymupdf.Rect(page_rect.x0 + margin, page_rect.y0 + margin, page_rect.x1 - margin, page_rect.y1 - margin)
    if box.is_empty:
        box = pymupdf.Rect(page_rect)
    scale = min(box.width / w, box.height / h)
    tw, th = w * scale, h * scale
    x0 = box.x0 + (box.width - tw) / 2
    y0 = box.y0 + (box.height - th) / 2
    return pymupdf.Rect(x0, y0, x0 + tw, y0 + th)


def _encode_for_pdf(src: Path, src_fmt: str, frame: Image.Image, untouched: bool) -> bytes:
    """Bytes of an image suitable for embedding in a PDF (JPEGs are passed through losslessly)."""
    if untouched and src_fmt == "jpg" and frame.mode in ("RGB", "L", "CMYK"):
        return src.read_bytes()
    buf = io.BytesIO()
    if has_alpha(frame):
        frame.convert("RGBA").save(buf, "PNG", compress_level=6)
    elif src_fmt in LOSSY_SOURCES:
        img = frame if frame.mode in ("RGB", "L") else (cmyk_to_rgb(frame) if frame.mode == "CMYK" else frame.convert("RGB"))
        img.save(buf, "JPEG", quality=92, optimize=True)
    else:
        img = frame if frame.mode in ("RGB", "L", "1", "P") else frame.convert("RGB")
        if img.mode == "CMYK":
            img = cmyk_to_rgb(img)
        img.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


def images_to_pdf(paths: list[Path], dst: Path, ctx: JobContext) -> list[Path]:
    import pymupdf

    o = ctx.options
    margin = o.pdf_margin_mm * 72 / 25.4
    doc = pymupdf.open()
    try:
        total = len(paths)
        for idx, path in enumerate(paths):
            ctx.progress(idx / total * 0.95, f"Adding image {idx + 1}/{total}")
            fmt = detect_format(path) or "png"
            if fmt == "svg":
                try:
                    svg = pymupdf.open(str(path), filetype="svg")
                    pdf = pymupdf.open("pdf", svg.convert_to_pdf())
                except Exception as exc:
                    raise ConversionError(f"Could not read SVG image '{path.name}'.") from exc
                rect = pdf[0].rect
                pw, ph = _page_size(rect.width, rect.height, ctx)
                page = doc.new_page(width=pw, height=ph)
                page.show_pdf_page(_fit_rect(page.rect, rect.width, rect.height, margin), pdf, 0)
                pdf.close()
                svg.close()
                continue
            im = open_image(path, fmt, ctx)
            try:
                n = getattr(im, "n_frames", 1) or 1
                frame_indexes = range(n) if fmt == "tiff" else range(1)
                for fi in frame_indexes:
                    if fi:
                        im.seek(fi)
                    frame = im if n == 1 else im.copy()
                    orientation = 1
                    try:
                        orientation = int(frame.getexif().get(0x0112, 1) or 1)
                    except Exception:
                        pass
                    if orientation != 1:
                        frame = ImageOps.exif_transpose(frame) or frame
                    resized = resize(frame, ctx)
                    untouched = orientation == 1 and resized is frame and n == 1
                    frame = to_8bit(resized)
                    data = _encode_for_pdf(path, fmt, frame, untouched)
                    dpi = 96.0
                    try:
                        dpi = float(frame.info.get("dpi", (96, 96))[0]) or 96.0
                    except (TypeError, ValueError, IndexError):
                        pass
                    dpi = max(72.0, min(600.0, dpi))
                    w_pt, h_pt = frame.width * 72 / dpi, frame.height * 72 / dpi
                    pw, ph = _page_size(w_pt, h_pt, ctx)
                    page = doc.new_page(width=pw, height=ph)
                    page.insert_image(_fit_rect(page.rect, w_pt, h_pt, margin), stream=data)
            finally:
                im.close()
        if doc.page_count == 0:
            raise ConversionError("No images could be added to the PDF.")
        ctx.progress(0.97, "Saving PDF")
        doc.save(str(dst), garbage=3, deflate=True)
    finally:
        doc.close()
    return [dst]


def svg_to_pdf(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    import pymupdf

    try:
        svg = pymupdf.open(str(src), filetype="svg")
    except Exception as exc:
        raise ConversionError("The SVG file could not be read (invalid or unsupported SVG).") from exc
    try:
        pdf = pymupdf.open("pdf", svg.convert_to_pdf())
        pdf.save(str(dst), garbage=3, deflate=True)
        pdf.close()
    finally:
        svg.close()
    return [dst]


class ImageConverter(Converter):
    name = "Built-in"

    def edges(self):
        edges = matrix(RASTER_INPUTS, RASTER_OUTPUTS, 1.0)
        edges += matrix(["svg"], RASTER_OUTPUTS, 1.0)
        edges += [(fmt, "pdf", 1.0) for fmt in RASTER_INPUTS + ["svg"]]
        return edges

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        if dst_fmt == "pdf":
            if src_fmt == "svg":
                return svg_to_pdf(src, dst, ctx)
            return images_to_pdf([src], dst, ctx)
        return convert_image(src, dst, src_fmt, dst_fmt, ctx)
