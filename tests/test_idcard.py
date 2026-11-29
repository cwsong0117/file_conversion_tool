"""Tests for the ID card page feature (python -m pytest tests/test_idcard.py -q)."""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fileconverter.converters.idcard import (  # noqa: E402
    ID1_H_MM,
    ID1_W_MM,
    WATERMARK_MAX_TEXT,
    CardSide,
    IdCardLayout,
    Watermark,
    apply_watermark,
    date_label,
    detect_card_quad,
    make_id_page,
    make_watermark,
    plan_page,
    render_page_image,
    watermark_label,
    write_pdf,
)


def draw_card(side: str, w: int = 856, h: int = 540) -> Image.Image:
    card = Image.new("RGB", (w, h), (232, 240, 252) if side == "front" else (246, 236, 220))
    d = ImageDraw.Draw(card)
    for x in range(w):  # soft gradient band
        d.line([(x, 0), (x, 90)], fill=(40, 90 + x * 80 // w, 170))
    d.text((30, 30), "IDENTITY CARD" if side == "front" else "BACK SIDE", fill="white")
    if side == "front":
        d.rectangle([40, 130, 250, 420], fill=(170, 170, 175), outline=(80, 80, 80), width=3)
        d.ellipse([90, 170, 200, 290], fill=(220, 200, 180))
        for i, line in enumerate(["NAME  JANE SAMPLE", "BORN  01.02.1990", "NO.  X1234567", "EXP  31.12.2030"]):
            d.text((290, 150 + i * 60), line, fill=(20, 20, 20))
    else:
        d.rectangle([0, 120, w, 200], fill=(25, 25, 25))  # magnetic stripe
        for i in range(5):
            d.text((40, 250 + i * 45), f"<<<<SAMPLE<<LINE{i}<<<<<<<<<<<<", fill=(30, 30, 30))
    return card


def photo_of(card: Image.Image, corners, size=(2000, 1500), seed=1) -> Image.Image:
    import cv2

    rnd = np.random.default_rng(seed)
    bg = np.full((size[1], size[0], 3), (95, 70, 45), np.uint8)  # wooden table
    noise = rnd.integers(-25, 25, (size[1], size[0], 1))
    bg = np.clip(bg.astype(int) + noise, 0, 255).astype(np.uint8)
    src = np.array([[0, 0], [card.width, 0], [card.width, card.height], [0, card.height]], np.float32)
    m = cv2.getPerspectiveTransform(src, np.array(corners, np.float32))
    warped = cv2.warpPerspective(np.asarray(card), m, size)
    mask = cv2.warpPerspective(np.full((card.height, card.width), 255, np.uint8), m, size)
    out = np.where(mask[:, :, None] > 0, warped, bg)
    return Image.fromarray(out).filter(ImageFilter.GaussianBlur(1.2))


def close(found, truth, tol) -> bool:
    return all(min(math.dist(f, t) for f in found) < tol for t in truth)


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    d = tmp_path_factory.mktemp("id")
    front_truth = [(520, 330), (1480, 410), (1430, 1020), (470, 950)]   # tilted, slightly in perspective
    back_truth = [(600, 300), (1500, 300), (1500, 870), (600, 870)]
    front = photo_of(draw_card("front"), front_truth, seed=1)
    back = photo_of(draw_card("back"), back_truth, seed=2)
    front.save(d / "front.jpg", quality=90)
    back.save(d / "back.jpg", quality=90)
    scan = Image.new("RGB", (2480, 3508), (250, 250, 250))  # flatbed scan: card in the corner
    scan.paste(draw_card("front").resize((1011, 638)), (120, 140))
    scan.save(d / "scan.png")
    draw_card("back").save(d / "cropped.png")  # already just the card
    return d, front_truth, back_truth


def test_detects_tilted_card_in_photo(samples):
    d, front_truth, back_truth = samples
    quad = detect_card_quad(Image.open(d / "front.jpg"))
    assert quad is not None and close(quad, front_truth, 15)
    quad = detect_card_quad(Image.open(d / "back.jpg"))
    assert quad is not None and close(quad, back_truth, 15)


def test_detects_card_on_scanner_glass(samples):
    d, *_ = samples
    quad = detect_card_quad(Image.open(d / "scan.png"))
    assert quad is not None and close(quad, [(120, 140), (1131, 140), (1131, 778), (120, 778)], 25)


def test_cropped_card_is_used_whole(samples):
    d, *_ = samples
    assert detect_card_quad(Image.open(d / "cropped.png")) is None


def test_pdf_page_has_both_sides_at_real_size(samples):
    import pymupdf

    d, *_ = samples
    out, notes = make_id_page(CardSide(d / "front.jpg"), CardSide(d / "back.jpg"), d / "id.pdf")
    assert notes == []
    with pymupdf.open(str(out)) as doc:
        assert doc.page_count == 1
        page = doc[0]
        assert round(page.rect.width) == 595 and round(page.rect.height) == 842  # A4
        rects = sorted((info["bbox"] for info in page.get_image_info()), key=lambda r: r[1])
        assert len(rects) == 2
        for x0, y0, x1, y1 in rects:
            assert abs((x1 - x0) * 25.4 / 72 - ID1_W_MM) < 0.2
            assert abs((y1 - y0) * 25.4 / 72 - ID1_H_MM) < 0.2
        assert rects[0][3] < 842 / 2 < rects[1][1]  # front on the top half, back on the bottom half


def test_image_output_letter_large(samples):
    d, *_ = samples
    layout = IdCardLayout(page_size="letter", card_size="large", output="png", dpi=150)
    out, _ = make_id_page(CardSide(d / "scan.png"), CardSide(d / "cropped.png"), d / "id.png", layout)
    with Image.open(out) as im:
        assert im.size == (1275, 1650)  # 8.5 x 11 in at 150 dpi
        px = np.asarray(im.convert("L"))
        assert (px < 200).mean() > 0.10  # cards fill a good part of the page


def test_front_only_and_rotation(samples):
    d, *_ = samples
    out, _ = make_id_page(CardSide(d / "cropped.png", rotation=90), None, d / "single.jpg", IdCardLayout(output="jpg", dpi=100))
    with Image.open(out) as im:
        assert im.size == (827, 1169)


def test_random_tilts_are_found():
    random.seed(7)
    card = draw_card("front")
    found = 0
    for i in range(12):
        cx, cy = 1000 + random.randint(-150, 150), 750 + random.randint(-100, 100)
        angle = math.radians(random.uniform(-25, 25))
        half_w, half_h = 480, 300
        corners = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y = sx * half_w * random.uniform(0.92, 1.0), sy * half_h * random.uniform(0.92, 1.0)
            corners.append((cx + x * math.cos(angle) - y * math.sin(angle), cy + x * math.sin(angle) + y * math.cos(angle)))
        quad = detect_card_quad(photo_of(card, corners, seed=i))
        found += quad is not None and close(quad, corners, 15)
    assert found == 12, f"only {found}/12 tilted cards detected"


# ---------------------------------------------------------------------------
# watermark
# ---------------------------------------------------------------------------
def test_watermark_label_joins_text_and_date():
    assert watermark_label("  For   rental\tonly ", "25 Nov 2026") == "For rental only · 25 Nov 2026"
    assert watermark_label("   ", "25 Nov 2026") == "25 Nov 2026"
    assert watermark_label("For rental only", None) == "For rental only"
    assert watermark_label("For rental only", "  ") == "For rental only"
    assert watermark_label("  ", None) == ""
    assert len(watermark_label("x" * 200)) == WATERMARK_MAX_TEXT


def test_watermark_date_is_english_and_nothing_to_print_gives_none():
    import datetime

    assert date_label(datetime.date(2026, 11, 5)) == "5 Nov 2026"
    assert date_label(datetime.date(2026, 1, 31)) == "31 Jan 2026"
    assert make_watermark("", add_date=False) is None
    assert make_watermark("   ", add_date=False) is None
    assert make_watermark("", add_date=True, today=datetime.date(2026, 1, 31)).label == "31 Jan 2026"
    wm = make_watermark("x", strength="bogus", color="pink")
    assert (wm.strength, wm.color) == ("normal", "red")   # unknown choices fall back to the defaults


def _pale_card(w=1011, h=638):
    return draw_card("front", w, h)


def _changed_share(a: np.ndarray, b: np.ndarray, tol: int = 12) -> float:
    return float((np.abs(a.astype(int) - b.astype(int)).max(axis=2) > tol).mean())


def _card_boxes(front, back, layout, dpi):
    px = dpi / 25.4
    _, places = plan_page(front, back, layout)
    return [(round(p.x_mm * px), round(p.y_mm * px), round((p.x_mm + p.w_mm) * px), round((p.y_mm + p.h_mm) * px)) for p in places]


def _assert_marked_only_on_cards(plain: np.ndarray, marked: np.ndarray, boxes):
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        inner_plain, inner_marked = plain[y0 + 4:y1 - 4, x0 + 4:x1 - 4], marked[y0 + 4:y1 - 4, x0 + 4:x1 - 4]
        share = _changed_share(inner_plain, inner_marked)
        assert 0.03 <= share <= 0.40, f"card {i}: the mark must be visible but leave the card readable (share {share:.3f})"
        h, w = inner_plain.shape[:2]
        for qy in (slice(0, h // 2), slice(h // 2, h)):
            for qx in (slice(0, w // 2), slice(w // 2, w)):
                assert _changed_share(inner_plain[qy, qx], inner_marked[qy, qx]) > 0.01, f"card {i}: every quarter must carry the mark"
    height, width = plain.shape[:2]
    clean = {
        "top margin": (slice(0, boxes[0][1] - 3), slice(0, width)),
        "left margin": (slice(0, height), slice(0, boxes[0][0] - 3)),
        "gap between the cards": (slice(boxes[0][3] + 3, boxes[-1][1] - 3), slice(0, width)),
        "bottom margin": (slice(boxes[-1][3] + 3, height), slice(0, width)),
    }
    for name, area in clean.items():
        assert _changed_share(plain[area], marked[area]) == 0.0, f"{name} must stay clean"


def test_watermark_is_printed_over_both_cards_and_not_on_the_blank_page():
    front, back = _pale_card(), draw_card("back", 1011, 638)
    wm = make_watermark("For rental application only", True)
    plain_layout = IdCardLayout(output="png", dpi=100)
    plain = np.asarray(render_page_image(front, back, plain_layout))
    marked = np.asarray(render_page_image(front, back, IdCardLayout(output="png", dpi=100, watermark=wm)))
    assert plain.shape == marked.shape
    _assert_marked_only_on_cards(plain, marked, _card_boxes(front, back, plain_layout, 100))


def test_watermark_is_inside_the_saved_pdf_too(tmp_path):
    import pymupdf

    front, back = _pale_card(), draw_card("back", 1011, 638)
    wm = make_watermark("For rental application only", True)
    shots = []
    for name, layout in (("plain", IdCardLayout()), ("marked", IdCardLayout(watermark=wm))):
        dst = write_pdf(front, back, layout, tmp_path / f"{name}.pdf")
        with pymupdf.open(str(dst)) as doc:
            assert len(doc[0].get_image_info()) == 2   # still two card pictures: the mark lives inside them
            pix = doc[0].get_pixmap(dpi=72)
            shots.append(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy())
    _assert_marked_only_on_cards(shots[0], shots[1], _card_boxes(front, back, IdCardLayout(), 72))


def test_watermark_strength_and_color_follow_the_choices():
    base = np.asarray(_pale_card().convert("RGB")).astype(int)

    def marked(strength, color):
        return np.asarray(apply_watermark(_pale_card(), Watermark("For verification only · 25 Nov 2026", strength, color))).astype(int)

    light, normal, strong = (np.abs(marked(s, "red") - base).mean() for s in ("light", "normal", "strong"))
    assert 0 < light < normal < strong

    height, width = base.shape[:2]
    body = (slice(int(height * 0.3), int(height * 0.97)), slice(int(width * 0.55), int(width * 0.97)))   # the plain pale part of the card

    def lean(color):  # how far (red - blue) moved on the pixels the mark changed there
        m, b = marked("strong", color)[body], base[body]
        changed = np.abs(m - b).max(axis=2) > 12
        moved = (m[..., 0] - m[..., 2]) - (b[..., 0] - b[..., 2])
        return float(moved[changed].mean())

    red, blue, gray = lean("red"), lean("blue"), lean("gray")
    assert red > 30 and blue < -30, f"red {red:.1f}, blue {blue:.1f}"
    # the card's own pale-blue tint and the white outline leave a small residue, far from the +/-80 of a colored mark
    assert abs(gray) < 15 and abs(gray) < 0.25 * min(abs(red), abs(blue)), f"gray {gray:.1f} (red {red:.1f}, blue {blue:.1f})"


def test_watermark_short_long_and_chinese_text_fit_and_blank_text_prints_nothing():
    base = np.asarray(_pale_card().convert("RGB"))
    for label in ("COPY", "OK · 5 Jan 2026", "x" * 60, "身份证复印件仅供租房使用 · 25 Nov 2026"):
        out = np.asarray(apply_watermark(_pale_card(), Watermark(label)))
        share = _changed_share(base, out)
        assert 0.01 <= share <= 0.5, f"{label!r} changed {share:.3f} of the card"
    blank = apply_watermark(_pale_card(), Watermark("   "))
    assert _changed_share(base, np.asarray(blank.convert("RGB"))) == 0.0


def test_watermark_stays_inside_rounded_corners():
    region = 200

    def outside_hits(radius: int) -> int:
        out = np.asarray(apply_watermark(Image.new("RGB", (1011, 638), (255, 255, 255)), Watermark("COPY", "strong", "red"), radius))
        yy, xx = np.mgrid[0:region, 0:region]
        outside = np.hypot(region - xx, region - yy) > region + 1.5      # the part of a corner square outside a 200 px arc
        tiles = (
            out[:region, :region],
            out[:region, -region:][:, ::-1],
            out[-region:, :region][::-1, :],
            out[-region:, -region:][::-1, ::-1],
        )
        return sum(int((t[outside] != 255).any(axis=1).sum()) for t in tiles)

    assert outside_hits(0) > 0          # control: without rounding the mark does reach the corners
    assert outside_hits(200) == 0


def test_cli_watermark_option(tmp_path, samples):
    from fileconverter.cli import main

    d, *_ = samples
    plain, marked = tmp_path / "plain.png", tmp_path / "marked.png"
    assert main(["idcard", str(d / "front.jpg"), str(d / "back.jpg"), "--out", str(plain), "--dpi", "100"]) == 0
    assert main(["idcard", str(d / "front.jpg"), str(d / "back.jpg"), "--out", str(marked), "--dpi", "100",
                 "--watermark", "For rental application only", "--watermark-strength", "strong", "--watermark-color", "blue"]) == 0
    a, b = np.asarray(Image.open(plain).convert("RGB")), np.asarray(Image.open(marked).convert("RGB"))
    assert a.shape == b.shape and _changed_share(a, b) > 0.01
    # nothing to print: refused instead of quietly saving an unmarked copy
    refused = tmp_path / "refused.pdf"
    assert main(["idcard", str(d / "front.jpg"), "--out", str(refused), "--watermark", "", "--no-date"]) == 2
    assert not refused.exists()
