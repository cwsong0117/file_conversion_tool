"""Draw the application icons and installer artwork (assets/*.ico, *.png, *.bmp)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
TOP = (99, 102, 241)      # indigo-500
BOTTOM = (139, 92, 246)   # violet-500
ACCENT = (252, 211, 77)   # amber-300
PDF_TOP = (248, 113, 113)     # red-400
PDF_BOTTOM = (200, 30, 45)    # deep red


def gradient(size: tuple[int, int], a, b) -> Image.Image:
    w, h = size
    grad = Image.new("RGB", (w, h))
    px = grad.load()
    for y in range(h):
        for x in range(w):
            t = (x / max(1, w - 1) * 0.35 + y / max(1, h - 1) * 0.65)
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return grad


def draw_icon(s: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    # soft shadow
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([s * 0.07, s * 0.09, s * 0.93, s * 0.95], radius=s * 0.21, fill=(30, 27, 75, 90))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(s * 0.02)))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([s * 0.06, s * 0.06, s * 0.94, s * 0.94], radius=s * 0.21, fill=255)
    img.paste(gradient((s, s), TOP, BOTTOM), (0, 0), mask)
    # translucent document silhouette (drawn on its own layer so it blends with the gradient)
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    page = [s * 0.30, s * 0.17, s * 0.70, s * 0.83]
    fold = s * 0.12
    ld.polygon(
        [(page[0], page[1]), (page[2] - fold, page[1]), (page[2], page[1] + fold), (page[2], page[3]), (page[0], page[3])],
        fill=(255, 255, 255, 52),
    )
    ld.polygon([(page[2] - fold, page[1]), (page[2] - fold, page[1] + fold), (page[2], page[1] + fold)], fill=(255, 255, 255, 110))
    img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    t = s * 0.085  # arrow thickness
    # top arrow (to the right), white
    y1 = s * 0.40
    d.rounded_rectangle([s * 0.22, y1 - t / 2, s * 0.64, y1 + t / 2], radius=t / 2, fill=(255, 255, 255, 255))
    d.polygon([(s * 0.60, y1 - t * 1.35), (s * 0.80, y1), (s * 0.60, y1 + t * 1.35)], fill=(255, 255, 255, 255))
    # bottom arrow (to the left), amber
    y2 = s * 0.62
    d.rounded_rectangle([s * 0.36, y2 - t / 2, s * 0.78, y2 + t / 2], radius=t / 2, fill=ACCENT + (255,))
    d.polygon([(s * 0.40, y2 - t * 1.35), (s * 0.20, y2), (s * 0.40, y2 + t * 1.35)], fill=ACCENT + (255,))
    return img


def draw_pdf_icon(s: int = 1024) -> Image.Image:
    """PDF Editor icon: a white page with a folded corner and a pencil, on a red tile."""
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([s * 0.07, s * 0.09, s * 0.93, s * 0.95], radius=s * 0.21, fill=(90, 10, 20, 90))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(s * 0.02)))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([s * 0.06, s * 0.06, s * 0.94, s * 0.94], radius=s * 0.21, fill=255)
    img.paste(gradient((s, s), PDF_TOP, PDF_BOTTOM), (0, 0), mask)
    d = ImageDraw.Draw(img)
    # page with a folded corner
    page = [s * 0.23, s * 0.16, s * 0.66, s * 0.84]
    fold = s * 0.13
    d.polygon([(page[0], page[1]), (page[2] - fold, page[1]), (page[2], page[1] + fold), (page[2], page[3]), (page[0], page[3])],
              fill=(255, 255, 255, 255))
    d.polygon([(page[2] - fold, page[1]), (page[2] - fold, page[1] + fold), (page[2], page[1] + fold)], fill=(254, 202, 202, 255))
    # text lines
    for i, (x1, w) in enumerate(((0.31, 0.27), (0.31, 0.30), (0.31, 0.24), (0.31, 0.28))):
        y = s * (0.33 + i * 0.095)
        d.rounded_rectangle([s * x1, y, s * (x1 + w), y + s * 0.035], radius=s * 0.0175, fill=(200, 30, 45, 150))
    # pencil (drawn diagonally over the lower right of the page)
    ux, uy = 0.7071, -0.7071          # direction tip -> end
    nx, ny = 0.7071, 0.7071           # perpendicular
    tip = (s * 0.50, s * 0.86)
    width, cone, body, cap = s * 0.15, s * 0.13, s * 0.36, s * 0.07

    def pt(dist: float, side: float):
        return (tip[0] + ux * dist + nx * side, tip[1] + uy * dist + ny * side)

    outline = s * 0.018
    d.polygon([pt(-outline * 2, 0), pt(cone, -width / 2 - outline), pt(cone + body + cap + outline, -width / 2 - outline),
               pt(cone + body + cap + outline, width / 2 + outline), pt(cone, width / 2 + outline)], fill=(120, 15, 25, 255))
    d.polygon([pt(0, 0), pt(cone, -width / 2), pt(cone, width / 2)], fill=(253, 230, 191, 255))            # wood cone
    d.polygon([pt(0, 0), pt(cone * 0.38, -width * 0.19), pt(cone * 0.38, width * 0.19)], fill=(55, 65, 81, 255))  # lead
    d.polygon([pt(cone, -width / 2), pt(cone + body, -width / 2), pt(cone + body, width / 2), pt(cone, width / 2)],
              fill=ACCENT + (255,))                                                                    # body
    d.polygon([pt(cone, -width / 2), pt(cone + body, -width / 2), pt(cone + body, -width * 0.15), pt(cone, -width * 0.15)],
              fill=(251, 191, 36, 255))                                                                # shade
    d.polygon([pt(cone + body, -width / 2), pt(cone + body + cap, -width / 2), pt(cone + body + cap, width / 2),
               pt(cone + body, width / 2)], fill=(251, 146, 160, 255))                                 # eraser
    return img


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    big = draw_icon(1024)
    big.resize((512, 512), Image.Resampling.LANCZOS).save(ASSETS / "app.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    frames = [big.resize((n, n), Image.Resampling.LANCZOS) for n in sizes]
    frames[-1].save(ASSETS / "app.ico", sizes=[(n, n) for n in sizes], append_images=frames[:-1])

    pdf = draw_pdf_icon(1024)
    pdf.resize((512, 512), Image.Resampling.LANCZOS).save(ASSETS / "pdf_editor.png")
    pframes = [pdf.resize((n, n), Image.Resampling.LANCZOS) for n in sizes]
    pframes[-1].save(ASSETS / "pdf_editor.ico", sizes=[(n, n) for n in sizes], append_images=pframes[:-1])

    # Inno Setup wizard images (BMP, 100 % and 200 % scale)
    for scale, suffix in ((1, "100"), (2, "200")):
        w, h = 164 * scale, 314 * scale
        panel = gradient((w, h), TOP, BOTTOM).convert("RGBA")
        icon = draw_icon(1024).resize((int(110 * scale), int(110 * scale)), Image.Resampling.LANCZOS)
        panel.alpha_composite(icon, ((w - icon.width) // 2, int(h * 0.30)))
        panel.convert("RGB").save(ASSETS / f"wizard_large_{suffix}.bmp")
        sw = 55 * scale
        small = Image.new("RGBA", (sw, sw), (255, 255, 255, 255))
        small.alpha_composite(draw_icon(1024).resize((sw, sw), Image.Resampling.LANCZOS))
        small.convert("RGB").save(ASSETS / f"wizard_small_{suffix}.bmp")
    print("assets written to", ASSETS)


if __name__ == "__main__":
    main()
