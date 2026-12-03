"""Combine PDFs (run with: python -m pytest tests/test_pdfmerge.py -q)."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fileconverter import cli  # noqa: E402
from fileconverter.converters.pdf import pdf_info  # noqa: E402
from fileconverter.core import engine  # noqa: E402
from fileconverter.core.errors import ConversionCancelled, ConversionError  # noqa: E402

SAMPLES = ROOT / "tests" / "samples"


def make_pdf(path: Path, *texts: str, password: str | None = None, toc=None, link_to: int | None = None, field: str | None = None) -> Path:
    doc = pymupdf.open()
    for text in texts:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=14)
    if toc:
        doc.set_toc(toc)
    if link_to is not None:
        doc[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(72, 90, 220, 110), "page": link_to})
    if field is not None:
        widget = pymupdf.Widget()
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        widget.field_name = "name"
        widget.field_value = field
        widget.rect = pymupdf.Rect(72, 130, 272, 150)
        doc[0].add_widget(widget)
    extra = {}
    if password:
        extra = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    doc.save(str(path), **extra)
    doc.close()
    return path


def texts(path: Path) -> list[str]:
    with pymupdf.open(str(path)) as doc:
        return [page.get_text().strip() for page in doc]


def toc(path: Path) -> list[list]:
    with pymupdf.open(str(path)) as doc:
        return doc.get_toc(simple=True)


def test_files_are_joined_in_order_with_a_bookmark_each(tmp_path):
    a = make_pdf(tmp_path / "Alpha.pdf", "A1")
    b = make_pdf(tmp_path / "Beta.pdf", "B1", "B2", toc=[[1, "Chapter 2", 2]])
    c = make_pdf(tmp_path / "Gamma.pdf", "C1")
    seen = []
    result = engine.merge_pdfs([c, a, b], output_dir=tmp_path, progress=lambda f, m: seen.append(f))
    out = result.outputs[0]
    assert out.name == "Gamma_combined.pdf"
    assert texts(out) == ["C1", "A1", "B1", "B2"]
    assert toc(out) == [[1, "Gamma", 1], [1, "Alpha", 2], [1, "Beta", 3], [2, "Chapter 2", 4]]
    with pymupdf.open(str(out)) as doc:
        assert doc.pagemode == "UseOutlines"
    assert seen[-1] == 1.0 and seen == sorted(seen)
    assert "4 pages" in result.route


def test_without_file_bookmarks_each_files_own_bookmarks_move_with_its_pages(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", "A1")
    b = make_pdf(tmp_path / "b.pdf", "B1", "B2", toc=[[1, "Part", 1], [2, "Detail", 2]])
    out = engine.merge_pdfs([a, b], output_dir=tmp_path, bookmark_each_file=False).outputs[0]
    assert toc(out) == [[1, "Part", 2], [2, "Detail", 3]]
    plain = engine.merge_pdfs([a, a], output_name="plain", output_dir=tmp_path, bookmark_each_file=False).outputs[0]
    assert toc(plain) == []
    assert texts(plain) == ["A1", "A1"]


def test_links_inside_a_file_still_reach_their_page(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", "A1", "A2")
    b = make_pdf(tmp_path / "b.pdf", "B1", "B2", "B3", link_to=2)
    out = engine.merge_pdfs([a, b], output_dir=tmp_path).outputs[0]
    with pymupdf.open(str(out)) as doc:
        links = doc[2].get_links()
    assert [link["page"] for link in links if link["kind"] == pymupdf.LINK_GOTO] == [4]


def test_form_fields_of_every_file_are_kept(tmp_path):
    one = make_pdf(tmp_path / "one.pdf", "Form", field="Ann")
    two = make_pdf(tmp_path / "two.pdf", "Form", field="Bob")
    out = engine.merge_pdfs([one, two], output_dir=tmp_path).outputs[0]
    with pymupdf.open(str(out)) as doc:
        values = [w.field_value for page in doc for w in page.widgets()]
    assert sorted(values) == ["Ann", "Bob"]


def test_protected_files_need_their_password_and_the_result_has_none(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", "A1")
    locked = make_pdf(tmp_path / "locked.pdf", "Secret", password="pw12")
    assert pdf_info(locked) == (-1, True)
    assert pdf_info(locked, "nope") == (-1, True)
    assert pdf_info(locked, "pw12") == (1, True)
    assert pdf_info(a) == (1, False)
    with pytest.raises(ConversionError, match="password-protected"):
        engine.merge_pdfs([a, locked], output_dir=tmp_path)
    with pytest.raises(ConversionError, match="not right"):
        engine.merge_pdfs([a, locked], output_dir=tmp_path, passwords=[None, "nope"])
    assert not list(tmp_path.glob("*_combined*.pdf")), "nothing half-written"
    out = engine.merge_pdfs([a, locked], output_dir=tmp_path, passwords=[None, "pw12"]).outputs[0]
    with pymupdf.open(str(out)) as doc:
        assert not doc.needs_pass and not doc.is_encrypted
    assert texts(out) == ["A1", "Secret"]


def test_output_names_and_places(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", "A1")
    b = make_pdf(tmp_path / "b.pdf", "B1")
    first = engine.merge_pdfs([a, b]).outputs[0]
    second = engine.merge_pdfs([a, b]).outputs[0]
    assert (first.name, second.name) == ("a_combined.pdf", "a_combined (1).pdf"), "never overwrites by default"
    chosen = tmp_path / "out" / "Report"
    result = engine.merge_pdfs([b, a], output_path=chosen).outputs[0]
    assert result == chosen.with_name("Report.pdf") and texts(result) == ["B1", "A1"]
    again = engine.merge_pdfs([a, b], output_path=result).outputs[0]
    assert again == result and texts(result) == ["A1", "B1"], "a file chosen in the save dialog is replaced"
    with pytest.raises(ConversionError, match="cannot replace"):
        engine.merge_pdfs([a, b], output_path=a)
    assert texts(a) == ["A1"]


def test_bad_inputs_and_cancelling(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", "A1")
    with pytest.raises(ConversionError, match="at least two"):
        engine.merge_pdfs([a])
    with pytest.raises(ConversionError, match="not found"):
        engine.merge_pdfs([a, tmp_path / "gone.pdf"])
    fake = tmp_path / "fake.pdf"
    fake.write_bytes(b"this is not a pdf at all" * 10)
    with pytest.raises(ConversionError, match="could not be opened"):
        engine.merge_pdfs([a, fake])
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ConversionCancelled):
        engine.merge_pdfs([a, a], output_dir=tmp_path / "cancelled", cancel_event=cancel)
    assert not (tmp_path / "cancelled").exists() or not any((tmp_path / "cancelled").iterdir())


def test_command_line_merge(tmp_path, capsys):
    make_pdf(tmp_path / "part2.pdf", "Two")
    make_pdf(tmp_path / "part1.pdf", "One")
    make_pdf(tmp_path / "part3.pdf", "Three", password="pw12")
    out = tmp_path / "out"
    assert cli.main(["convert", str(tmp_path / "part*.pdf"), "--to", "pdf", "--merge", "--out", str(out), "--password", "pw12", "-q"]) == 0
    merged = out / "part1_combined.pdf"
    assert texts(merged) == ["One", "Two", "Three"], "wildcards are combined in name order"
    assert [entry[1] for entry in toc(merged)] == ["part1", "part2", "part3"]
    assert cli.main(["convert", str(tmp_path / "part1.pdf"), str(tmp_path / "part2.pdf"), "--to", "pdf", "--merge",
                     "--out", str(out), "--no-bookmarks", "-q"]) == 0
    assert toc(out / "part1_combined (1).pdf") == []
    assert cli.main(["convert", str(tmp_path / "part1.pdf"), str(SAMPLES / "sample.png"), "--to", "pdf", "--merge", "-q"]) == 2
    assert "not both" in capsys.readouterr().err
