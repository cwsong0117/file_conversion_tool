# -*- mode: python ; coding: utf-8 -*-
# PyInstaller build: one folder containing the converter (FileConversionTool.exe), the PDF Editor
# (PDFEditor.exe) and the command-line tool (fct-cli.exe), all sharing the same libraries.
#   pyinstaller --noconfirm --clean packaging/FileConversionTool.spec

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT))

hiddenimports = []
all_app_modules = collect_submodules("fileconverter")
# The converter window starts the PDF Editor as a separate program, so it does not need the editor's modules.
converter_modules = [m for m in all_app_modules if not m.startswith("fileconverter.pdfeditor")]
hiddenimports += collect_submodules("markdown.extensions")
hiddenimports += collect_submodules("fontTools.ttLib.tables")
hiddenimports += collect_submodules("odf")
hiddenimports += collect_submodules("py7zr")
hiddenimports += [
    "fontTools.pens.cu2quPen", "fontTools.pens.ttGlyphPen", "fontTools.pens.t2CharStringPen",
    "fontTools.fontBuilder", "fontTools.cu2qu", "fontTools.ttLib.woff2", "brotli",
    "win32timezone", "pythoncom", "pywintypes", "win32com.client", "win32com.client.dynamic", "psutil",
    "pillow_heif", "xlrd", "yaml", "defusedxml.ElementTree", "striprtf.striprtf", "ebooklib", "ebooklib.epub",
    "mammoth", "markdownify", "bs4", "lxml.etree", "lxml.html", "imageio_ffmpeg", "openpyxl.cell._writer",
    "pdf2docx", "fitz",
]

excludes = [
    "tkinter", "_tkinter", "matplotlib", "IPython", "pytest", "setuptools", "pip", "pydoc_data",
    "onnxruntime", "pymupdf4llm", "pymupdf.layout", "pymupdf_layout", "networkx", "pandas", "scipy",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPdf",
    "PySide6.QtTest", "PySide6.QtSql", "PySide6.QtMultimedia", "PySide6.QtDBus", "PySide6.QtSvg",
    "PySide6.QtSvgWidgets", "PySide6.QtConcurrent", "PySide6.QtXml", "PySide6.QtHelp",
]

# Large files that are never used by this app.
DROP = (
    "opencv_videoio_ffmpeg",      # OpenCV video I/O (FFmpeg is bundled separately)
    "opengl32sw.dll",             # software OpenGL renderer
    "pymupdf/layout/",            # optional ONNX layout models (disabled in the app)
    "pymupdf/mupdf-devel/",       # C headers/libraries for developers
    "pyside6/resources/icudtl",   # WebEngine data
    "pyside6/translations/",      # Qt translations (UI is English)
    "qt6pdf", "qt6quick", "qt6qml", "qt6opengl", "qt6svg", "qt6virtualkeyboard",
)


def keep(entry) -> bool:
    dest = str(entry[0]).replace("\\", "/").lower()
    return not any(d in dest for d in DROP)


common = dict(
    pathex=[str(ROOT)],
    hookspath=[],
    runtime_hooks=[],
    noarchive=False,
    optimize=1,
)

a_gui = Analysis(
    [str(ROOT / "run_gui.py")],
    datas=[(str(ROOT / "assets" / "app.ico"), "assets"), (str(ROOT / "assets" / "app.png"), "assets")],
    hiddenimports=hiddenimports + converter_modules,
    excludes=excludes,
    **common,
)
a_edit = Analysis(
    [str(ROOT / "run_pdfeditor.py")],
    datas=[(str(ROOT / "assets" / "pdf_editor.ico"), "assets"), (str(ROOT / "assets" / "pdf_editor.png"), "assets"),
           (str(ROOT / "assets" / "app.png"), "assets")],
    hiddenimports=hiddenimports + all_app_modules,
    excludes=excludes,
    **common,
)
a_cli = Analysis(
    [str(ROOT / "run_cli.py")],
    datas=[],
    hiddenimports=hiddenimports + converter_modules,
    excludes=excludes + ["PySide6", "shiboken6"],
    **common,
)
for a in (a_gui, a_edit, a_cli):
    a.binaries = [b for b in a.binaries if keep(b)]
    a.datas = [d for d in a.datas if keep(d)]

pyz_gui = PYZ(a_gui.pure)
exe_gui = EXE(
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="FileConversionTool",
    icon=str(ROOT / "assets" / "app.ico"),
    version=str(ROOT / "packaging" / "version_gui.txt"),
    console=False,
    upx=False,
    disable_windowed_traceback=False,
)

pyz_edit = PYZ(a_edit.pure)
exe_edit = EXE(
    pyz_edit,
    a_edit.scripts,
    [],
    exclude_binaries=True,
    name="PDFEditor",
    icon=str(ROOT / "assets" / "pdf_editor.ico"),
    version=str(ROOT / "packaging" / "version_pdfeditor.txt"),
    console=False,
    upx=False,
    disable_windowed_traceback=False,
)

pyz_cli = PYZ(a_cli.pure)
exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name="fct-cli",
    icon=str(ROOT / "assets" / "app.ico"),
    version=str(ROOT / "packaging" / "version_cli.txt"),
    console=True,
    upx=False,
)

coll = COLLECT(
    exe_gui, a_gui.binaries, a_gui.datas,
    exe_edit, a_edit.binaries, a_edit.datas,
    exe_cli, a_cli.binaries, a_cli.datas,
    strip=False,
    upx=False,
    name="FileConversionTool",
)
