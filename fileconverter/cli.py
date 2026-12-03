"""Command-line interface.

Examples:
    fct-cli convert photo.jpg --to pdf
    fct-cli convert *.png --to pdf --merge --out C:\\Converted
    fct-cli convert part1.pdf part2.pdf part3.pdf --to pdf --merge
    fct-cli convert video.mkv --to mp4 --resolution 720
    fct-cli formats docx
    fct-cli info
"""

from __future__ import annotations

import argparse
import glob
import logging
import sys
import time
import warnings
from pathlib import Path

from . import APP_NAME, __version__


def _setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    warnings.simplefilter("ignore")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    logging.getLogger().handlers[0].setLevel(logging.ERROR)
    logging.getLogger("fileconverter").setLevel(logging.ERROR)


def _expand(patterns: list[str]) -> list[Path]:
    files: list[Path] = []
    for pattern in patterns:
        # sorted, so "--merge *.pdf" combines the files in name order
        matches = sorted(glob.glob(pattern), key=str.lower) if any(ch in pattern for ch in "*?[") else [pattern]
        for m in matches:
            p = Path(m)
            if p.is_dir():
                files.extend(sorted(f for f in p.rglob("*") if f.is_file()))
            else:
                files.append(p)
    return files


def cmd_convert(args) -> int:
    from .core import engine
    from .core.errors import ConversionCancelled, ConversionError
    from .core.formats import FORMATS, detect_format, format_from_extension
    from .core.options import Options
    from .core.paths import settings_file

    options = Options.load(settings_file()) if args.use_settings else Options()
    for name, attr in (("quality", "image_quality"), ("dpi", "pdf_render_dpi"), ("bitrate", "audio_bitrate"),
                       ("resolution", "video_resolution"), ("page_size", "pdf_page_size"), ("engine", "office_engine"),
                       ("pages", "pdf_page_range"), ("video_quality", "video_quality")):
        value = getattr(args, name)
        if value is not None:
            setattr(options, attr, value)
    if args.overwrite:
        options.overwrite = True
    options.validate()

    target = format_from_extension(args.to) or (args.to.lower() if args.to.lower() in FORMATS else None)
    if not target:
        print(f"Unknown target format: {args.to}", file=sys.stderr)
        return 2
    files = _expand(args.files)
    if not files:
        print("No input files found.", file=sys.stderr)
        return 2
    out_dir = Path(args.out) if args.out else None

    failures = 0
    started = time.monotonic()

    def progress_printer(label: str):
        last = {"pct": -10}

        def cb(fraction, message):
            if fraction is None or args.quiet:
                return
            pct = int(fraction * 100)
            if pct >= last["pct"] + 10:
                last["pct"] = pct
                print(f"    {pct:3d}%  {message or ''}", flush=True)

        return cb

    if args.merge:
        images = [f for f in files if (detect_format(f) or "") in FORMATS and FORMATS[detect_format(f)].category == "image"]
        pdfs = [f for f in files if detect_format(f) == "pdf"]
        if target != "pdf":
            print("--merge needs --to pdf", file=sys.stderr)
            return 2
        if images and pdfs:
            print("--merge combines either images or PDF files, not both at once", file=sys.stderr)
            return 2
        if len(pdfs) >= 2:
            try:
                result = engine.merge_pdfs(
                    pdfs, output_dir=out_dir, options=options, progress=progress_printer("merge"),
                    passwords=[args.password] * len(pdfs) if args.password else None,
                    bookmark_each_file=not args.no_bookmarks,
                )
                print(f"OK   {len(pdfs)} PDFs -> {result.outputs[0]}")
                for warning in result.warnings:
                    print(f"     note: {warning}")
            except (ConversionError, ConversionCancelled) as exc:
                print(f"FAIL merge: {exc}")
                return 1
            return 0
        if len(images) < 2:
            print("--merge needs at least two images or two PDF files, and --to pdf", file=sys.stderr)
            return 2
        try:
            result = engine.merge_images_to_pdf(images, output_dir=out_dir, options=options, progress=progress_printer("merge"))
            print(f"OK   {len(images)} images -> {result.outputs[0]}")
        except (ConversionError, ConversionCancelled) as exc:
            print(f"FAIL merge: {exc}")
            return 1
        return 0

    for i, path in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {path.name} -> {FORMATS[target].display}", flush=True)
        try:
            result = engine.convert_file(path, target, output_dir=out_dir, options=options, progress=progress_printer(path.name))
        except ConversionCancelled:
            print("     cancelled")
            return 130
        except ConversionError as exc:
            failures += 1
            print(f"FAIL {exc}")
            if args.verbose and exc.details:
                print(exc.details)
            continue
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {engine.friendly_error(exc)}")
            continue
        where = result.outputs[0] if len(result.outputs) == 1 else f"{len(result.outputs)} files in {result.outputs[0].parent}"
        print(f"OK   {where}   [{result.route}, {result.elapsed:.1f}s]")
        for w in result.warnings:
            print(f"     note: {w}")
    total = len(files)
    print(f"\n{total - failures}/{total} converted in {time.monotonic() - started:.1f}s")
    try:
        from .converters.office import shutdown_office

        shutdown_office()
    except Exception:
        pass
    return 1 if failures else 0


def cmd_formats(args) -> int:
    from .core import engine
    from .core.formats import CATEGORIES, FORMATS, format_from_extension
    from .core.registry import REGISTRY

    engine._ensure_converters_loaded()
    if args.ext:
        fmt = format_from_extension(args.ext) or args.ext.lower()
        if fmt not in FORMATS:
            print(f"Unknown format: {args.ext}")
            return 2
        outs = engine.outputs_for(fmt)
        print(f"{FORMATS[fmt].display} ({FORMATS[fmt].label}) can be converted to:")
        for cat in CATEGORIES:
            group = [FORMATS[o].display for o in outs if FORMATS[o].category == cat]
            if group:
                print(f"  {CATEGORIES[cat].label:13} {', '.join(group)}")
        return 0
    for fmt in REGISTRY.all_input_formats():
        outs = engine.outputs_for(fmt)
        print(f"{FORMATS[fmt].display:8} -> {', '.join(FORMATS[o].display for o in outs)}")
    return 0


def cmd_idcard(args) -> int:
    from .converters.idcard import CardSide, IdCardLayout, make_id_page
    from .core.errors import ConversionError
    from .core.paths import unique_path

    front = Path(args.front)
    back = Path(args.back) if args.back else None
    for p in (front, back):
        if p is not None and not p.is_file():
            print(f"File not found: {p}", file=sys.stderr)
            return 2
    fmt = args.format or (Path(args.out).suffix.lstrip(".").lower() if args.out else "pdf")
    fmt = {"jpeg": "jpg"}.get(fmt, fmt)
    if fmt not in ("pdf", "jpg", "png"):
        print("Output must be .pdf, .jpg or .png", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else unique_path(front.parent / f"ID card copy.{fmt}")
    if out.suffix.lower().lstrip(".") not in (fmt, "jpeg"):
        out = out.with_suffix(f".{fmt}")
    watermark = None
    if args.watermark is not None:
        from .converters.idcard import make_watermark

        watermark = make_watermark(args.watermark, add_date=not args.no_date,
                                   strength=args.watermark_strength, color=args.watermark_color)
        if watermark is None:
            print("The watermark has nothing to print: give some text, or leave out --no-date.", file=sys.stderr)
            return 2
    layout = IdCardLayout(page_size=args.page, card_size=args.size, output=fmt,
                          rounded=not args.square, border=not args.no_border, dpi=args.dpi, watermark=watermark)
    sides = [CardSide(front, auto_crop=not args.no_crop, rotation=args.rotate_front)]
    sides.append(CardSide(back, auto_crop=not args.no_crop, rotation=args.rotate_back) if back else None)
    try:
        path, notes = make_id_page(sides[0], sides[1], out, layout)
    except ConversionError as exc:
        print(f"FAIL {exc}")
        return 1
    print(f"OK   {path}")
    for note in notes:
        print(f"     note: {note}")
    return 0


def cmd_info(_args) -> int:
    from .converters.media import ffmpeg_exe
    from .converters.office import find_soffice, office_app_installed
    from .core import engine
    from .core.registry import REGISTRY

    engine._ensure_converters_loaded()
    print(f"{APP_NAME} {__version__}")
    print(f"Python {sys.version.split()[0]} ({'frozen' if getattr(sys, 'frozen', False) else 'source'})")
    print(f"FFmpeg:           {ffmpeg_exe() or 'not found'}")
    for kind, label in (("word", "Microsoft Word"), ("excel", "Microsoft Excel"), ("powerpoint", "Microsoft PowerPoint")):
        print(f"{label + ':':18}{'available' if office_app_installed(kind) else 'not installed'}")
    print(f"LibreOffice:      {find_soffice() or 'not installed'}")
    graph = REGISTRY.graph()
    print(f"Input formats:    {len(graph)}")
    print(f"Conversions:      {sum(len(engine.outputs_for(f)) for f in graph)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    if args_in[:1] == ["office-host"]:  # internal: Microsoft Office helper process
        from .converters.office import office_host_main

        return office_host_main()
    _setup_console()
    parser = argparse.ArgumentParser(prog="fct-cli", description=f"{APP_NAME} {__version__} - command line")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("convert", help="convert files")
    c.add_argument("files", nargs="+", help="files, folders or wildcards")
    c.add_argument("--to", required=True, help="target format, e.g. pdf, docx, png, mp3")
    c.add_argument("--out", help="output folder (default: next to each file)")
    c.add_argument("--merge", action="store_true", help="combine several images, or several PDF files, into one PDF (in the order given)")
    c.add_argument("--password", help="password for protected PDFs when combining them with --merge")
    c.add_argument("--no-bookmarks", dest="no_bookmarks", action="store_true", help="with --merge of PDFs: no bookmark for each file")
    c.add_argument("--overwrite", action="store_true", help="replace existing output files")
    c.add_argument("--quality", type=int, help="image quality 1-100")
    c.add_argument("--dpi", type=int, help="resolution for PDF -> image")
    c.add_argument("--pages", help="PDF page range, e.g. 1-3,5")
    c.add_argument("--page-size", dest="page_size", choices=["fit", "a4", "letter", "legal", "a3", "a5"], help="page size for images -> PDF")
    c.add_argument("--bitrate", type=int, help="audio bitrate in kbps")
    c.add_argument("--resolution", type=int, help="video height, e.g. 720")
    c.add_argument("--video-quality", dest="video_quality", choices=["high", "medium", "low"])
    c.add_argument("--engine", choices=["auto", "office", "libreoffice", "builtin"], help="engine for Office documents")
    c.add_argument("--use-settings", action="store_true", help="start from the options saved in the desktop app")
    c.add_argument("-q", "--quiet", action="store_true", help="no progress output")
    c.add_argument("-v", "--verbose", action="store_true", help="show technical error details")
    c.set_defaults(func=cmd_convert)

    f = sub.add_parser("formats", help="list supported conversions")
    f.add_argument("ext", nargs="?", help="show targets for one format, e.g. docx")
    f.set_defaults(func=cmd_formats)

    i = sub.add_parser("info", help="show available conversion engines")
    i.set_defaults(func=cmd_info)

    d = sub.add_parser("idcard", help="put the front and back of an ID card on one page")
    d.add_argument("front", help="photo or scan of the front side")
    d.add_argument("back", nargs="?", help="photo or scan of the back side")
    d.add_argument("--out", help="output file (.pdf, .jpg or .png); default: 'ID card copy.pdf' next to the front picture")
    d.add_argument("--format", choices=["pdf", "jpg", "png"], help="output format (default from --out, else pdf)")
    d.add_argument("--page", choices=["a4", "letter"], default="a4", help="page size (default a4)")
    d.add_argument("--size", choices=["actual", "large"], default="actual", help="actual ID size or enlarged (default actual)")
    d.add_argument("--dpi", type=int, default=300, help="resolution for JPG/PNG output (default 300)")
    d.add_argument("--no-crop", action="store_true", help="use the whole pictures (no automatic card detection)")
    d.add_argument("--rotate-front", type=int, default=0, choices=[0, 90, 180, 270], help="rotate the front clockwise")
    d.add_argument("--rotate-back", type=int, default=0, choices=[0, 90, 180, 270], help="rotate the back clockwise")
    d.add_argument("--square", action="store_true", help="square corners instead of rounded card corners")
    d.add_argument("--no-border", action="store_true", help="no outline around the cards")
    d.add_argument("--watermark", nargs="?", const="", metavar="TEXT",
                   help='print TEXT diagonally across both cards, e.g. "For rental application only" '
                        "(without TEXT only the date is printed); put it after the picture names")
    d.add_argument("--no-date", action="store_true", help="with --watermark: do not add today's date")
    d.add_argument("--watermark-strength", choices=["light", "normal", "strong"], default="normal", help="how visible the watermark is (default normal)")
    d.add_argument("--watermark-color", choices=["red", "gray", "blue"], default="red", help="watermark color (default red)")
    d.set_defaults(func=cmd_idcard)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
