"""Unit tests for the engine core (run with: python -m pytest tests/test_core.py -q)."""

from __future__ import annotations

import sys
import threading
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fileconverter.converters.archive import safe_target  # noqa: E402
from fileconverter.core import engine  # noqa: E402
from fileconverter.core.errors import ConversionCancelled, ConversionError, UnsupportedConversion  # noqa: E402
from fileconverter.core.formats import detect_format, sniff_format, split_name  # noqa: E402
from fileconverter.core.options import Options, parse_page_range  # noqa: E402
from fileconverter.core.paths import safe_filename, unique_path  # noqa: E402
from fileconverter.core.registry import REGISTRY, chain_allowed  # noqa: E402

SAMPLES = ROOT / "tests" / "samples"


def test_split_name_handles_multi_part_extensions():
    assert split_name("backup.tar.gz") == ("backup", "tar.gz")
    assert split_name("photo.JPEG") == ("photo", "jpeg")
    assert split_name("README") == ("README", "")
    assert split_name(".hidden") == (".hidden", "")


def test_detect_format_by_extension_and_content(tmp_path):
    assert detect_format("x.jpeg") == "jpg"
    assert detect_format("x.tgz") == "tar.gz"
    assert detect_format("x.yml") == "yaml"
    png = tmp_path / "noext"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    assert sniff_format(png) == "png"
    docx = tmp_path / "doc_without_ext"
    with zipfile.ZipFile(docx, "w") as zf:
        zf.writestr("word/document.xml", "<x/>")
    assert detect_format(docx) == "docx"


def test_page_range_parsing():
    assert parse_page_range("", 5) == [0, 1, 2, 3, 4]
    assert parse_page_range("1-3,5", 10) == [0, 1, 2, 4]
    assert parse_page_range("8-", 10) == [7, 8, 9]
    assert parse_page_range("3,3,99", 5) == [2]
    assert parse_page_range("abc", 3) == [0, 1, 2]


def test_options_round_trip_and_validation():
    opts = Options.from_dict({"image_quality": 500, "pdf_page_size": "bogus", "audio_bitrate": "x", "unknown": 1})
    assert opts.image_quality == 100
    assert opts.pdf_page_size == "a4"
    assert opts.audio_bitrate == 192
    assert Options.from_dict(opts.to_dict()) == opts


def test_safe_filename_and_unique_path(tmp_path):
    assert safe_filename('a<b>:c"d|e?.txt') == "a_b__c_d_e_.txt"
    assert safe_filename("CON.txt").startswith("_")
    target = tmp_path / "file.pdf"
    target.write_text("x")
    assert unique_path(target).name == "file (1).pdf"


@pytest.mark.parametrize("name", ["../evil.txt", "/abs/path", "C:/windows/x", "a/../../b", ""])
def test_zip_slip_is_blocked(tmp_path, name):
    assert safe_target(tmp_path, name) is None


def test_safe_target_allows_normal_paths(tmp_path):
    assert safe_target(tmp_path, "folder/sub/file.txt") == tmp_path / "folder" / "sub" / "file.txt"


def test_chain_rules_keep_picker_sensible():
    assert not chain_allowed("jpg", "svg")      # no fake vectorisation
    assert not chain_allowed("mp3", "pdf")      # media never chains
    assert chain_allowed("md", "docx")
    assert chain_allowed("pptx", "png")
    assert not chain_allowed("cbz", "txt")      # comics have no text


def test_outputs_and_routes():
    engine._ensure_converters_loaded()
    jpg = engine.outputs_for("jpg")
    assert "pdf" in jpg and "png" in jpg and "svg" not in jpg and "jpg" not in jpg
    assert "mp3" in engine.outputs_for("mp4")
    routes = REGISTRY.find_routes("md", "docx")
    assert routes and routes[0].edges[-1].dst == "docx"
    builtin = REGISTRY.find_routes("docx", "pdf", engine="builtin")
    assert builtin and all(e.converter.kind == "builtin" for r in builtin for e in r.edges)


def test_convert_never_overwrites_by_default(tmp_path):
    src = tmp_path / "data.csv"
    src.write_text("a,b\n1,2\n", encoding="utf-8")
    first = engine.convert_file(src, "json").outputs[0]
    second = engine.convert_file(src, "json").outputs[0]
    assert first.name == "data.json" and second.name == "data (1).json"
    assert src.read_text(encoding="utf-8") == "a,b\n1,2\n"  # source untouched


def test_overwrite_option(tmp_path):
    src = tmp_path / "data.csv"
    src.write_text("a,b\n1,2\n", encoding="utf-8")
    engine.convert_file(src, "json")
    again = engine.convert_file(src, "json", options=Options(overwrite=True)).outputs[0]
    assert again.name == "data.json"


def test_csv_types_and_leading_zeros(tmp_path):
    from openpyxl import load_workbook

    src = tmp_path / "t.csv"
    src.write_text("zip,qty,price,when\n02134,3,1.5,2024-01-05\n", encoding="utf-8")
    out = engine.convert_file(src, "xlsx").outputs[0]
    ws = load_workbook(out).active
    assert ws["A2"].value == "02134"          # leading zero kept as text
    assert ws["B2"].value == 3 and ws["C2"].value == 1.5
    assert ws["D2"].value.year == 2024


def test_errors_are_friendly(tmp_path):
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(ConversionError, match="empty"):
        engine.convert_file(empty, "png")
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"this is not a pdf at all" * 10)
    with pytest.raises(ConversionError):
        engine.convert_file(bad, "png")
    assert not list(tmp_path.glob("broken*.png"))  # nothing half-written
    with pytest.raises(UnsupportedConversion):
        engine.convert_file(SAMPLES / "sample.mp3", "docx")


def test_cancel_before_start_leaves_no_output(tmp_path):
    ev = threading.Event()
    ev.set()
    with pytest.raises(ConversionCancelled):
        engine.convert_file(SAMPLES / "sample.png", "jpg", output_dir=tmp_path, cancel_event=ev)
    assert not any(tmp_path.iterdir())


def test_image_exif_rotation_and_merge(tmp_path):
    from PIL import Image

    out = engine.convert_file(SAMPLES / "sample.jpg", "png", output_dir=tmp_path).outputs[0]
    with Image.open(out) as im:
        assert im.size == (200, 320)          # 320x200 photo tagged "rotate 90" is upright
    merged = engine.merge_images_to_pdf([SAMPLES / "sample.png", SAMPLES / "sample.jpg"], output_dir=tmp_path).outputs[0]
    import pymupdf

    with pymupdf.open(str(merged)) as doc:
        assert doc.page_count == 2
