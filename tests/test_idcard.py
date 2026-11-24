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
    CardSide,
    IdCardLayout,
    detect_card_quad,
    make_id_page,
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
