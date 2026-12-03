"""Build the downloadable Linux source archive using Python on any platform."""

from __future__ import annotations

import hashlib
import sys
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fileconverter import __version__


def main() -> None:
    name = f"FileConversionTool-{__version__}-linux-source"
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    archive = dist / f"{name}.tar.gz"
    files = {
        "install.py": ROOT / "packaging/linux/install.py",
        "LINUX.md": ROOT / "docs/LINUX.md",
        "THIRD_PARTY_NOTICES.txt": ROOT / "packaging/THIRD_PARTY_NOTICES.txt",
    }
    for relative in (
        "LICENSE", "requirements.txt", "run_gui.py", "run_cli.py", "run_pdfeditor.py",
        "assets/app.png", "assets/pdf_editor.png",
    ):
        files[relative] = ROOT / relative
    for source in (ROOT / "fileconverter").rglob("*.py"):
        if source.is_file() and not source.is_symlink():
            files[source.relative_to(ROOT).as_posix()] = source

    with tarfile.open(archive, "w:gz") as bundle:
        for relative, source in sorted(files.items()):
            bundle.add(source, arcname=f"{name}/{relative}", recursive=False)

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".gz.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    print(archive)


if __name__ == "__main__":
    main()
