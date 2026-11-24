"""Archive conversion: ZIP, 7Z, TAR, TAR.GZ, TAR.BZ2, TAR.XZ (safe extraction, then repack)."""

from __future__ import annotations

import logging
import os
import re
import shutil
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

from ..core.errors import ConversionError
from ..core.paths import safe_filename
from ..core.registry import Converter, JobContext, matrix

log = logging.getLogger("fileconverter")

ARCHIVES = ["zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz"]
TAR_READ = {"tar": "r:", "tar.gz": "r:gz", "tar.bz2": "r:bz2", "tar.xz": "r:xz"}
TAR_WRITE = {"tar": "w", "tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz"}
CHUNK = 1024 * 1024


def safe_target(base: Path, name: str) -> Path | None:
    """Map an archive member name to a path inside ``base``; None if it would escape (zip-slip)."""
    name = name.replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    target = base.joinpath(*(safe_filename(p, "_") for p in parts))
    try:
        target.resolve().relative_to(base.resolve())
    except ValueError:
        return None
    return target


def _zip_name(info: zipfile.ZipInfo) -> str:
    name = info.filename
    if info.flag_bits & 0x800:
        return name
    try:
        raw = name.encode("cp437")
    except UnicodeEncodeError:
        return name
    for enc in ("utf-8", "mbcs" if os.name == "nt" else "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return name


def extract(src: Path, fmt: str, dest: Path, ctx: JobContext) -> int:
    """Extract ``src`` into ``dest``; returns the number of entries written."""
    count = 0
    skipped = 0
    if fmt == "zip":
        try:
            zf = zipfile.ZipFile(src)
        except zipfile.BadZipFile as exc:
            raise ConversionError("The ZIP archive is damaged or not a ZIP file.", fatal=True) from exc
        with zf:
            infos = zf.infolist()
            if any(i.flag_bits & 0x1 for i in infos):
                raise ConversionError("This archive is password-protected, which is not supported.", fatal=True)
            total = sum(i.file_size for i in infos) or 1
            done = 0
            for info in infos:
                target = safe_target(dest, _zip_name(info))
                if target is None:
                    skipped += 1
                    continue
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    count += 1
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as s, open(target, "wb") as d:
                    while True:
                        block = s.read(CHUNK)
                        if not block:
                            break
                        d.write(block)
                        done += len(block)
                        ctx.progress(0.5 * done / total, "Extracting")
                try:
                    ts = time.mktime(info.date_time + (0, 0, -1))
                    os.utime(target, (ts, ts))
                except (OverflowError, ValueError, OSError):
                    pass
                count += 1
    elif fmt == "7z":
        import py7zr

        try:
            archive = py7zr.SevenZipFile(src, "r")
        except Exception as exc:
            if "password" in str(exc).lower():
                raise ConversionError("This archive is password-protected, which is not supported.", fatal=True) from exc
            raise ConversionError("The 7z archive is damaged or not a 7z file.", fatal=True) from exc
        with archive:
            if archive.needs_password():
                raise ConversionError("This archive is password-protected, which is not supported.", fatal=True)
            names = archive.getnames()
            safe = [n for n in names if safe_target(dest, n) is not None]
            skipped += len(names) - len(safe)
            ctx.progress(0.1, "Extracting")
            if safe:
                archive.extract(path=dest, targets=safe)
            count = len(safe)
    else:
        try:
            tf = tarfile.open(src, TAR_READ[fmt])
        except (tarfile.TarError, EOFError, OSError) as exc:
            raise ConversionError("The TAR archive is damaged or in an unexpected format.", fatal=True) from exc
        with tf:
            members = tf.getmembers()
            total = len(members) or 1
            for i, member in enumerate(members):
                ctx.progress(0.5 * i / total, "Extracting")
                try:
                    tf.extract(member, dest, filter="data")
                    count += 1
                except (tarfile.FilterError, OSError) as exc:
                    log.info("skipped unsafe tar member %s: %s", member.name, exc)
                    skipped += 1
    if skipped:
        ctx.warn(f"{skipped} item(s) with unsafe paths or links were skipped.")
    return count


def pack(src_dir: Path, dst: Path, fmt: str, ctx: JobContext) -> None:
    entries = sorted(src_dir.rglob("*"))
    if not entries:
        raise ConversionError("The archive is empty.", fatal=True)
    files = [e for e in entries if e.is_file()]
    total = sum(f.stat().st_size for f in files) or 1
    done = 0
    if fmt == "zip":
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
            for e in entries:
                arc = e.relative_to(src_dir).as_posix()
                if e.is_dir():
                    if not any(e.iterdir()):
                        zf.write(e, arc + "/")
                    continue
                zf.write(e, arc)
                done += e.stat().st_size
                ctx.progress(0.5 + 0.5 * done / total, "Compressing")
    elif fmt == "7z":
        import py7zr

        ctx.progress(0.6, "Compressing")
        with py7zr.SevenZipFile(dst, "w") as archive:
            for child in sorted(src_dir.iterdir()):
                archive.writeall(child, child.name)
                ctx.check()
    else:
        with tarfile.open(dst, TAR_WRITE[fmt]) as tf:
            for child in sorted(src_dir.iterdir()):
                tf.add(child, arcname=child.name)
                ctx.progress(0.75, "Compressing")


class ArchiveConverter(Converter):
    name = "Built-in"

    def edges(self):
        return matrix(ARCHIVES, ARCHIVES, 1.0) + [("cbz", "zip", 1.0), ("cbz", "7z", 1.5)]

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        fmt = "zip" if src_fmt == "cbz" else src_fmt
        work = Path(tempfile.mkdtemp(prefix="fct_arc_"))
        try:
            count = extract(src, fmt, work, ctx)
            if count == 0:
                raise ConversionError("The archive is empty.", fatal=True)
            ctx.check()
            pack(work, dst, dst_fmt, ctx)
            return [dst]
        finally:
            shutil.rmtree(work, ignore_errors=True)
