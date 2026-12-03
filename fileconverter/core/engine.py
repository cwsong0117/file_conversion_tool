"""High level conversion API used by both the GUI and the command line."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ConversionCancelled, ConversionError, UnsupportedConversion
from .formats import FORMATS, detect_format, split_name
from .options import Options
from .paths import safe_filename, unique_path
from .registry import REGISTRY, JobContext, ProgressCallback, Registry, Route

log = logging.getLogger("fileconverter")

TEMP_STEM = "file"  # converters write "file.ext" / "file_001.ext"; renamed to the real name at the end


@dataclass
class ConversionResult:
    outputs: list[Path]
    route: str
    warnings: list[str] = field(default_factory=list)
    elapsed: float = 0.0

    @property
    def location(self) -> Path:
        """The file (single output) or folder (several outputs) the user should open."""
        if len(self.outputs) == 1:
            return self.outputs[0]
        return self.outputs[0].parent


def _ensure_converters_loaded() -> None:
    from ..converters import register_all

    register_all()


def outputs_for(src_fmt: str, options: Options | None = None) -> list[str]:
    _ensure_converters_loaded()
    engine = (options or Options()).office_engine
    return REGISTRY.outputs_for(src_fmt, engine)


def friendly_error(exc: BaseException) -> str:
    """Turn an exception into a short message for the user."""
    if isinstance(exc, ConversionError):
        return str(exc)
    name = type(exc).__name__
    text = str(exc).strip()
    if isinstance(exc, FileNotFoundError):
        return "File not found. It may have been moved or deleted."
    if isinstance(exc, PermissionError):
        return "Access denied. Close the file in other programs, or choose another output folder."
    if isinstance(exc, MemoryError):
        return "Not enough memory to convert this file."
    if name == "UnidentifiedImageError":
        return "The image could not be read. The file may be damaged or not really an image."
    if name == "DecompressionBombError":
        return "The image is too large to process safely."
    if name in ("BadZipFile", "BadZipfile"):
        return "The file is damaged or is not a valid archive/Office file."
    if name == "com_error":
        return f"Microsoft Office reported an error: {_com_message(exc)}"
    if name in ("FileDataError", "EmptyFileError"):
        return "The document is damaged or has an unsupported structure."
    if isinstance(exc, OSError) and getattr(exc, "winerror", None) == 112:
        return "Not enough disk space."
    if not text:
        return f"Unexpected error ({name})."
    return f"{text} ({name})" if len(text) < 300 else f"{text[:300]}... ({name})"


def _com_message(exc: BaseException) -> str:
    try:
        args = exc.args
        if len(args) >= 3 and args[2] and len(args[2]) >= 3 and args[2][2]:
            return str(args[2][2]).strip()
        if len(args) >= 2 and args[1]:
            return str(args[1])
    except Exception:
        pass
    return str(exc)


class ConversionFailed(ConversionError):
    pass


def plan(src_fmt: str, dst_fmt: str, options: Options, registry: Registry = REGISTRY) -> list[Route]:
    _ensure_converters_loaded()
    return registry.find_routes(src_fmt, dst_fmt, engine=options.office_engine)


def convert_file(
    src: str | Path,
    dst_fmt: str,
    *,
    output_dir: str | Path | None = None,
    options: Options | None = None,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    src_fmt: str | None = None,
) -> ConversionResult:
    """Convert one file. Raises ConversionError (with a friendly message) or ConversionCancelled."""
    _ensure_converters_loaded()
    options = options or Options()
    src = Path(src)
    if not src.is_file():
        raise ConversionError("File not found. It may have been moved or deleted.")
    if src.stat().st_size == 0:
        raise ConversionError("The file is empty (0 bytes).")
    src_fmt = src_fmt or detect_format(src)
    if not src_fmt:
        raise UnsupportedConversion("This file type is not recognised.")
    if dst_fmt not in FORMATS:
        raise UnsupportedConversion(f"Unknown target format '{dst_fmt}'.")
    if src_fmt == dst_fmt:
        raise UnsupportedConversion("The file is already in this format.")

    routes = plan(src_fmt, dst_fmt, options)
    if not routes:
        raise UnsupportedConversion(
            f"Converting {FORMATS[src_fmt].display} to {FORMATS[dst_fmt].display} is not supported"
            + (" with the current settings." if options.office_engine != "auto" else ".")
        )

    out_dir = Path(output_dir) if output_dir else src.parent
    stem, _ext = split_name(src)
    return _run_routes(routes, [src], stem, out_dir, dst_fmt, options, progress, cancel_event, src)


def merge_images_to_pdf(
    sources: list[str | Path],
    *,
    output_dir: str | Path | None = None,
    output_name: str | None = None,
    options: Options | None = None,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    """Combine several images into a single multi-page PDF."""
    _ensure_converters_loaded()
    from ..converters.image import images_to_pdf

    options = options or Options()
    paths = [Path(p) for p in sources]
    missing = [p for p in paths if not p.is_file()]
    if missing:
        raise ConversionError(f"File not found: {missing[0].name}")
    out_dir = Path(output_dir) if output_dir else paths[0].parent
    stem = output_name or (split_name(paths[0])[0] + "_combined")
    ctx = JobContext(options, progress, cancel_event, source_path=paths[0])
    started = time.monotonic()
    tmp = Path(tempfile.mkdtemp(prefix="fct_"))
    try:
        out = tmp / f"{TEMP_STEM}.pdf"
        images_to_pdf(paths, out, ctx)
        _validate_outputs([out])
        finals = _move_outputs([out], stem, out_dir, "pdf", options)
        ctx.progress(1.0, "Done")
        return ConversionResult(finals, f"{len(paths)} images → PDF (Built-in)", list(ctx.warnings), time.monotonic() - started)
    except ConversionCancelled:
        raise
    except ConversionError:
        raise
    except Exception as exc:
        log.exception("merge failed")
        raise ConversionFailed(friendly_error(exc), traceback.format_exc()) from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def merge_pdfs(
    sources: list[str | Path],
    *,
    output_dir: str | Path | None = None,
    output_name: str | None = None,
    output_path: str | Path | None = None,
    options: Options | None = None,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    passwords: list[str | None] | None = None,
    bookmark_each_file: bool = True,
) -> ConversionResult:
    """Join several PDF files into one, in the order given.

    The result goes to ``output_path`` when given (replacing that file: the user chose it in a
    save dialog), otherwise to ``output_dir/output_name.pdf`` (default: "<first file>_combined.pdf"
    next to the first file) under a free name.
    """
    _ensure_converters_loaded()
    from ..converters.pdf import merge_pdf_files

    options = options or Options()
    paths = [Path(p) for p in sources]
    if len(paths) < 2:
        raise ConversionError("Choose at least two PDF files to combine.")
    missing = [p for p in paths if not p.is_file()]
    if missing:
        raise ConversionError(f"File not found: {missing[0].name}")
    ctx = JobContext(options, progress, cancel_event, source_path=paths[0])
    started = time.monotonic()
    tmp = Path(tempfile.mkdtemp(prefix="fct_"))
    try:
        out = tmp / f"{TEMP_STEM}.pdf"
        pages = merge_pdf_files(paths, out, ctx, passwords=passwords, bookmark_each_file=bookmark_each_file)
        _validate_outputs([out])
        ctx.check()
        if output_path:
            target = Path(output_path)
            if target.suffix.lower() != ".pdf":
                target = target.with_name(target.name + ".pdf")
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and any(target.resolve() == p.resolve() for p in paths):
                raise ConversionError("Choose a new name for the combined PDF: it cannot replace one of the files being combined.")
            _move(out, target)
            finals = [target]
        else:
            out_dir = Path(output_dir) if output_dir else paths[0].parent
            stem = output_name or (split_name(paths[0])[0] + "_combined")
            finals = _move_outputs([out], stem, out_dir, "pdf", options)
        ctx.progress(1.0, "Done")
        route = f"{len(paths)} PDFs → 1 PDF, {pages} page{'s' if pages != 1 else ''} (Built-in)"
        return ConversionResult(finals, route, list(ctx.warnings), time.monotonic() - started)
    except ConversionCancelled:
        raise
    except ConversionError:
        raise
    except Exception as exc:
        log.exception("PDF merge failed")
        raise ConversionFailed(friendly_error(exc), traceback.format_exc()) from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run_routes(
    routes: list[Route],
    inputs: list[Path],
    stem: str,
    out_dir: Path,
    dst_fmt: str,
    options: Options,
    progress: ProgressCallback | None,
    cancel_event: threading.Event | None,
    source: Path,
) -> ConversionResult:
    errors: list[tuple[Route, BaseException, str]] = []
    started = time.monotonic()
    for attempt, route in enumerate(routes):
        ctx = JobContext(options, progress, cancel_event, source_path=source)
        if attempt:
            ctx.warn(f"First method failed; used fallback: {route.describe()}")
        tmp = Path(tempfile.mkdtemp(prefix="fct_"))
        try:
            ctx.progress(0.0, "Starting")
            produced = _execute(route, inputs, tmp, ctx)
            _validate_outputs(produced)
            finals = _move_outputs(produced, stem, out_dir, dst_fmt, options)
            ctx.progress(1.0, "Done")
            log.info("converted %s via %s -> %s", source, route.describe(), [str(p) for p in finals])
            return ConversionResult(finals, route.describe(), list(ctx.warnings), time.monotonic() - started)
        except ConversionCancelled:
            raise
        except Exception as exc:  # try the next route
            tb = traceback.format_exc()
            log.warning("route %s failed for %s: %s\n%s", route.describe(), source, exc, tb)
            errors.append((route, exc, tb))
            if cancel_event is not None and cancel_event.is_set():
                raise ConversionCancelled() from exc
            if isinstance(exc, (FileNotFoundError, MemoryError)) or getattr(exc, "fatal", False):
                break
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    message = friendly_error(_most_informative(errors))
    details = "\n\n".join(f"Method: {r.describe()}\n{t}" for r, _e, t in errors)
    raise ConversionFailed(message, details)


_GENERIC = ("exception occurred", "unexpected error", "unknown error", "could not convert the file.")


def _most_informative(errors: list[tuple[Route, BaseException, str]]) -> BaseException:
    """When every method failed, show the clearest explanation rather than simply the first one."""
    for _route, exc, _tb in errors:
        if isinstance(exc, ConversionError) and exc.fatal:  # a definite diagnosis (damaged, protected...)
            return exc
    for _route, exc, _tb in errors:
        if not any(g in friendly_error(exc).lower() for g in _GENERIC):
            return exc
    return errors[0][1]


def _execute(route: Route, inputs: list[Path], tmp: Path, ctx: JobContext) -> list[Path]:
    current = list(inputs)
    n = len(route.edges)
    for i, edge in enumerate(route.edges):
        step_dir = tmp / f"step{i}"
        step_dir.mkdir(parents=True, exist_ok=True)
        step_ctx = ctx.sub(i / n, (i + 1) / n)
        ext = FORMATS[edge.dst].ext
        produced: list[Path] = []
        for j, item in enumerate(current):
            item_ctx = step_ctx.sub(j / len(current), (j + 1) / len(current))
            name = TEMP_STEM if len(current) == 1 else item.stem
            item_dir = step_dir if len(current) == 1 else step_dir / f"{j:04d}"
            item_dir.mkdir(parents=True, exist_ok=True)
            out = item_dir / f"{name}.{ext}"
            label = FORMATS[edge.dst].display
            item_ctx.progress(0.0, f"Converting to {label}" + (f" ({edge.converter.name})" if edge.converter.kind != "builtin" else ""))
            result = edge.converter.convert(item, out, edge.src, edge.dst, item_ctx)
            if not result:
                raise ConversionError("The converter did not produce any output.")
            produced.extend(Path(p) for p in result)
        current = produced
        ctx.check()
    return current


def _validate_outputs(paths: list[Path]) -> None:
    if not paths:
        raise ConversionError("The conversion produced no output.")
    for p in paths:
        if not p.is_file():
            raise ConversionError("The converter did not write the output file.")
        if p.stat().st_size == 0:
            raise ConversionError("The converter produced an empty file.")


def _final_name(temp_name: str, stem: str) -> str:
    if temp_name.startswith(TEMP_STEM):
        return safe_filename(stem + temp_name[len(TEMP_STEM):])
    return safe_filename(temp_name)


def _move_outputs(produced: list[Path], stem: str, out_dir: Path, dst_fmt: str, options: Options) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    if not os.access(out_dir, os.W_OK):
        raise PermissionError(f"Cannot write to {out_dir}")
    if len(produced) == 1:
        target = out_dir / _final_name(produced[0].name, stem)
        if target.exists():
            target = target if options.overwrite and target.is_file() else unique_path(target)
        _move(produced[0], target)
        return [target]
    folder = out_dir / safe_filename(f"{stem}_{FORMATS[dst_fmt].ext.replace('.', '_')}")
    if folder.exists() and not (options.overwrite and folder.is_dir()):
        folder = unique_path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    finals = []
    for p in produced:
        target = folder / _final_name(p.name, stem)
        if target.exists() and not options.overwrite:
            target = unique_path(target)
        _move(p, target)
        finals.append(target)
    return finals


def _move(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    try:
        os.replace(src, dst)
    except OSError:
        shutil.move(str(src), str(dst))
