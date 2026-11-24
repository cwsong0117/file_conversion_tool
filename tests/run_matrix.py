"""Convert every sample file to every target format the app offers, then validate each output.

Usage:  python tests/run_matrix.py [--samples DIR] [--out DIR] [--only jpg,pdf] [--to pdf] [--workers 4]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import threading
import time
import warnings
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.simplefilter("ignore")
import logging  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("fileconverter").setLevel(logging.ERROR)  # route fallbacks are expected; keep output readable
logging.getLogger().handlers[0].setLevel(logging.WARNING)

from fileconverter.core import engine  # noqa: E402
from fileconverter.core.formats import FORMATS, detect_format  # noqa: E402
from fileconverter.core.options import Options  # noqa: E402

CFB = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ODF_MIME = {
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "epub": "application/epub+zip",
}


def validate_file(p: Path, fmt: str) -> None:
    assert p.is_file(), f"missing {p}"
    assert p.stat().st_size > 0, "empty file"
    cat = FORMATS[fmt].category
    head = p.read_bytes()[:16]
    if fmt == "svg":
        assert "<svg" in p.read_text(encoding="utf-8", errors="ignore")[:5000], "not svg"
    elif cat == "image":
        from PIL import Image

        from fileconverter.converters.image import ensure_plugins

        ensure_plugins()
        with Image.open(p) as im:
            im.load()
            assert im.width > 0 and im.height > 0
    elif fmt in ("pdf",):
        import pymupdf

        with pymupdf.open(str(p)) as doc:
            assert doc.page_count > 0, "pdf has no pages"
    elif fmt == "docx":
        from docx import Document

        Document(str(p))
    elif fmt == "xlsx":
        from openpyxl import load_workbook

        load_workbook(str(p)).close()
    elif fmt == "pptx":
        from pptx import Presentation

        assert len(Presentation(str(p)).slides) > 0
    elif fmt in ("doc", "xls", "ppt"):
        assert head.startswith(CFB), "not an OLE file"
    elif fmt in ODF_MIME:
        with zipfile.ZipFile(p) as zf:
            assert zf.read("mimetype").decode().strip() == ODF_MIME[fmt]
    elif fmt == "xps":
        assert zipfile.is_zipfile(p)
    elif fmt == "rtf":
        assert head.startswith(b"{\\rtf"), "not rtf"
    elif fmt in ("txt", "md", "csv", "tsv"):
        assert p.read_text(encoding="utf-8-sig").strip(), "no text"
    elif fmt == "html":
        assert "<" in p.read_text(encoding="utf-8")
    elif fmt == "json":
        json.loads(p.read_text(encoding="utf-8"))
    elif fmt == "xml":
        import xml.etree.ElementTree as ET

        ET.parse(str(p))
    elif fmt == "yaml":
        import yaml

        yaml.safe_load(p.read_text(encoding="utf-8"))
    elif cat in ("audio", "video"):
        from fileconverter.converters.media import probe

        info = probe(p)
        if cat == "audio":
            assert info.audio, "no audio stream"
        else:
            assert info.main_video, "no video stream"
        assert (info.duration or 0) > 0.3, f"duration {info.duration}"
    elif cat == "archive":
        if fmt == "zip":
            with zipfile.ZipFile(p) as zf:
                assert zf.namelist()
        elif fmt == "7z":
            import py7zr

            with py7zr.SevenZipFile(p) as z:
                assert z.getnames()
        else:
            import tarfile

            with tarfile.open(p) as tf:
                assert tf.getnames()
    elif cat == "font":
        from fontTools.ttLib import TTFont

        f = TTFont(str(p))
        if fmt in ("woff", "woff2"):
            assert f.flavor == fmt
        elif fmt == "otf":
            assert "CFF " in f
        elif fmt == "ttf":
            assert "glyf" in f
        f.close()


def run_exe(exe: str, sample: Path, dst: str, out_dir: Path) -> list[Path]:
    """Convert with the packaged command-line tool; return the files it produced."""
    import shutil
    import subprocess

    if out_dir.exists():
        shutil.rmtree(out_dir)
    proc = subprocess.run([exe, "convert", str(sample), "--to", dst, "--out", str(out_dir), "-q", "-v"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if proc.returncode != 0:
        lines = [l for l in (proc.stdout + proc.stderr).splitlines() if l.strip()]
        raise RuntimeError(" | ".join(lines[-6:])[:1500])
    return sorted(p for p in out_dir.rglob("*") if p.is_file())


def run_one(sample: Path, src_fmt: str, dst: str, out_root: Path, options: Options, exe: str | None = None) -> dict:
    out_dir = out_root / f"{src_fmt.replace('.', '_')}__{dst.replace('.', '_')}"
    started = time.monotonic()
    rec = {"src": src_fmt, "dst": dst, "ok": False}
    try:
        if exe:
            outputs = run_exe(exe, sample, dst, out_dir)
            if not outputs:
                raise RuntimeError("no output files")
            rec["outputs"] = len(outputs)
            for p in outputs:
                validate_file(p, dst)
            rec["ok"] = True
            rec["seconds"] = round(time.monotonic() - started, 2)
            return rec
        result = engine.convert_file(sample, dst, output_dir=out_dir, options=options)
        rec["route"] = result.route
        rec["outputs"] = len(result.outputs)
        rec["warnings"] = result.warnings
        for p in result.outputs:
            validate_file(p, dst)
        rec["ok"] = True
    except Exception as exc:  # noqa: BLE001
        rec["error"] = f"{type(exc).__name__}: {exc}"
        details = getattr(exc, "details", None)
        if details:
            rec["details"] = details[-1500:]
    rec["seconds"] = round(time.monotonic() - started, 2)
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", default=str(ROOT / "tests" / "samples"))
    ap.add_argument("--out", default=str(ROOT / "tests" / "_matrix_out"))
    ap.add_argument("--only", default="", help="comma separated source formats")
    ap.add_argument("--to", default="", help="comma separated target formats")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--report", default=str(ROOT / "tests" / "matrix_report.json"))
    ap.add_argument("--exe", default="", help="test a packaged fct-cli.exe instead of the source code")
    args = ap.parse_args()

    samples = sorted(p for p in Path(args.samples).iterdir() if p.is_file() and p.name.startswith("sample."))
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    to = {s.strip() for s in args.to.split(",") if s.strip()}
    options = Options()
    jobs = []
    for sample in samples:
        fmt = detect_format(sample)
        if not fmt or (only and fmt not in only):
            continue
        for dst in engine.outputs_for(fmt, options):
            if to and dst not in to:
                continue
            jobs.append((sample, fmt, dst))
    out_root = Path(args.out)
    print(f"{len(jobs)} conversions from {len({j[1] for j in jobs})} input formats", flush=True)

    results = []
    lock = threading.Lock()
    started = time.monotonic()
    exe = str(Path(args.exe).resolve()) if args.exe else None
    if exe and not Path(exe).is_file():
        raise SystemExit(f"not found: {exe}")
    batches = [(jobs, args.workers)]
    if exe:
        # Each CLI process starts its own Office helper; run Office-backed conversions one at a
        # time so separate processes never share (and quit) the same PowerPoint instance.
        def uses_office(job):
            routes = engine.plan(job[1], job[2], options)
            return bool(routes) and any(e.converter.kind == "office" for e in routes[0].edges)

        office_jobs = [j for j in jobs if uses_office(j)]
        other_jobs = [j for j in jobs if j not in office_jobs]
        batches = [(other_jobs, args.workers), (office_jobs, 1)]
        print(f"packaged exe: {len(other_jobs)} parallel + {len(office_jobs)} sequential (Office)", flush=True)
    done = 0
    for batch, workers in batches:
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            futs = [pool.submit(run_one, s, f, d, out_root, options, exe) for s, f, d in batch]
            for fut in concurrent.futures.as_completed(futs):
                rec = fut.result()
                done += 1
                with lock:
                    results.append(rec)
                if not rec["ok"]:
                    print(f"FAIL {rec['src']} -> {rec['dst']}: {rec.get('error')}", flush=True)
                if done % 100 == 0:
                    print(f"... {done}/{len(jobs)} done ({time.monotonic() - started:.0f}s)", flush=True)

    failures = [r for r in results if not r["ok"]]
    results.sort(key=lambda r: (r["src"], r["dst"]))
    Path(args.report).write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    total = time.monotonic() - started
    slow = sorted(results, key=lambda r: -r["seconds"])[:8]
    print(f"\n{len(results) - len(failures)}/{len(results)} conversions passed in {total:.0f}s")
    print("slowest:", ", ".join(f"{r['src']}->{r['dst']} {r['seconds']}s" for r in slow))
    try:
        from fileconverter.converters.office import shutdown_office

        shutdown_office()
    except Exception:
        pass
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
