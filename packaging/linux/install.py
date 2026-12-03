"""Install the Linux desktop edition in this folder and register desktop shortcuts."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


def desktop_value(value: str) -> str:
    if any(char in value for char in "\r\n\t"):
        raise ValueError("Choose an installation directory without control characters")
    return value.replace("\\", "\\\\")


def desktop_argument(path: Path) -> str:
    value = "".join(f"\\{char}" if char in '\\"`$' else char for char in str(path))
    return desktop_value(f'"{value.replace("%", "%%")}"')


def shortcuts(root: Path, python: Path) -> dict[str, str]:
    converter = f"{desktop_argument(python)} {desktop_argument(root / 'run_gui.py')} %F"
    editor = f"{desktop_argument(python)} {desktop_argument(root / 'run_pdfeditor.py')} %f"
    return {
        "com.fileconversiontool.converter.desktop": (
            "[Desktop Entry]\nType=Application\nName=File Conversion Tool\n"
            "Comment=Convert files offline\n"
            f"Exec={converter}\nIcon={desktop_value(str(root / 'assets/app.png'))}\n"
            "Terminal=false\nCategories=Utility;\n"
        ),
        "com.fileconversiontool.pdfeditor.desktop": (
            "[Desktop Entry]\nType=Application\nName=File Conversion Tool PDF Editor\n"
            "Comment=Edit PDF documents\n"
            f"Exec={editor}\nIcon={desktop_value(str(root / 'assets/pdf_editor.png'))}\n"
            "Terminal=false\nCategories=Office;\nMimeType=application/pdf;\n"
        ),
    }


def write_shortcut(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content.encode("utf-8"))
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--no-desktop", action="store_true", help="Skip application menu shortcuts")
    options.add_argument("--uninstall", action="store_true", help="Remove this folder's application menu shortcuts")
    args = parser.parse_args()
    if not sys.platform.startswith("linux") or sys.version_info < (3, 10):
        parser.error("This installer requires Linux and Python 3.10 or later")

    root = Path(__file__).resolve().parent
    if not (root / "run_gui.py").is_file():
        root = root.parents[1]  # install directly from a checkout

    environment = root / ".venv-linux"
    python = environment / "bin" / "python"
    data = Path(os.environ.get("XDG_DATA_HOME", ""))
    applications = (data if data.is_absolute() else Path.home() / ".local" / "share") / "applications"
    entries = shortcuts(root, python)

    if args.uninstall:
        for filename, content in entries.items():
            path = applications / filename
            if path.is_file() and path.read_text(encoding="utf-8") == content:
                path.unlink()
        print("Removed this folder's registered shortcuts. The application folder and user data can be kept separately.")
        return 0

    if not python.is_file():
        venv.EnvBuilder(with_pip=True, symlinks=True).create(environment)
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(root / "requirements.txt")], check=True)
    subprocess.run([str(python), str(root / "run_cli.py"), "info"], check=True)

    if not args.no_desktop:
        applications.mkdir(parents=True, exist_ok=True)
        for filename, content in entries.items():
            write_shortcut(applications / filename, content)
        print("File Conversion Tool and its PDF Editor are available in your application menu.")
    print(f"Keep the application folder at {root}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Installation could not finish: {error}") from error
