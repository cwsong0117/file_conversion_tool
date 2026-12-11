# File Conversion Tool

A Windows desktop application that converts files between more than 80 formats — images,
PDF, Word, Excel, PowerPoint, eBooks, data files, audio, video, archives and fonts — fully
offline. Inspired by online converters (CloudConvert, Convertio, FreeConvert): drop files,
pick a target format per file (or for all), convert in parallel, open the results.

* End-user documentation: [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
* Installer: `dist\installer\FileConversionTool-Setup-1.5.0.exe` (after building)
* Android app: see [android/README.md](android/README.md)
* iPhone and iPad app: open [ios/FileConverter.xcodeproj](ios/FileConverter.xcodeproj) in Xcode 26 or later
* [Marketplace release guide](docs/MARKETPLACE_RELEASE.md) for free mobile editions, banner ads, and ad payouts
* Linux desktop app and installer: [Linux guide](docs/LINUX.md)
* Website, installation steps, and versions: [file-conversion-tool.pages.dev](https://file-conversion-tool.pages.dev) ([how the site is built](website/README.md))

![Main window after a batch conversion](docs/screenshot.png)

## Features

* Drag & drop, folders, paste; per-file target picker with search; "convert all to"
* 81 input formats, ~1,200 conversion paths; multi-step routes (e.g. Markdown → HTML → DOCX)
  are planned automatically, with automatic fallback to the next best route if one fails
* Batch conversion with a thread pool, per-file and overall progress, cancel at any time,
  no partial files left behind (outputs are written to a temp folder and moved on success)
* Never overwrites by default (`name (1).ext`); never touches the source file
* Combine many images into one PDF; multi-page outputs grouped in a folder
* **Combine PDFs**: join several PDF files into one in the order you choose (drag to reorder, sort by name);
  keeps links, comments, form fields and bookmarks, adds a bookmark per file, unlocks protected PDFs with
  their password (`fct-cli convert a.pdf b.pdf --to pdf --merge` too)
* **ID card copy**: front and back of an ID card on one A4/Letter page at real size (85.6 × 54 mm) —
  automatic card detection and perspective correction (OpenCV), manual corner editor, flatbed
  scanning through Windows Image Acquisition; output PDF, JPG or PNG (`fct-cli idcard` too).
  An optional **watermark** (your text plus today's date, e.g. *For verification only*) can be printed across both
  cards, so a copy you send can't be reused for something else
* Microsoft Office / LibreOffice used automatically when installed, in an isolated helper
  process with a watchdog; built-in fallbacks otherwise
* Light/dark theme, settings for quality, resizing, page size, DPI, page ranges, bitrate,
  resolution, smart video remux, GIF options, CSV options …
* Single instance + Explorer right-click menu and "Send to" integration (installer tasks)
* Command-line tool `fct-cli.exe` for scripting
* **PDF Editor** (`PDFEditor.exe`, same installer): edit existing text in place, add text in any
  font, import pictures and move / resize / rotate them anywhere, signatures (draw, type, photo),
  highlight / underline / strike-through, notes, shapes, arrows, freehand drawing, links, whiteout and
  true redaction, form filling, page thumbnails with drag-to-reorder, rotate / delete / duplicate /
  extract / insert pages, page numbers, watermarks, find, password protection, print, unlimited undo.
  Opens Word / Excel / CSV / PowerPoint / text / web pages / pictures / e-books by converting them to
  PDF first, and **exports** the edited document as Word (.docx, .doc), Excel (.xlsx), CSV, PowerPoint,
  OpenDocument, RTF, text, HTML, Markdown, EPUB, XPS or pictures (PNG, JPEG, TIFF, WebP, GIF, BMP, HEIC,
  AVIF, SVG) — with a page range and resolution — through the converter engine.
* Logs in `%LOCALAPPDATA%\FileConversionTool\logs`

## Tech stack

| Area | Library |
|---|---|
| GUI | PySide6 (Qt 6) |
| Images | Pillow, pillow-heif (HEIC/AVIF), PyMuPDF (SVG, PDF) |
| PDF | PyMuPDF (render, text, tables, HTML→PDF via `Story`), pdf2docx (PDF→Word) |
| PDF Editor | PyMuPDF (render, save, redact), Qt text engine + graphics scene (editable overlay objects); opens / exports other file types with the converter engine |
| Documents | python-docx, mammoth, python-pptx, Markdown, markdownify, BeautifulSoup/lxml, striprtf, odfpy, EbookLib |
| Office fidelity | Microsoft Office via COM (pywin32) in a helper process, or LibreOffice headless |
| Data | openpyxl, xlrd, odfpy, PyYAML, defusedxml |
| Audio/Video | FFmpeg (static build shipped by imageio-ffmpeg) |
| Archives / fonts | zipfile, tarfile, py7zr / fontTools, brotli |
| Packaging | PyInstaller (one-folder), Inno Setup 6 |

## Project layout

```
fileconverter/
  core/          formats catalogue, options, route planner (registry), engine, errors, paths
  converters/    image, pdf, document, office, data, ebook, media, archive, font
  gui/           main window, widgets (drop zone, format picker, file rows), settings, theme,
                 ID card and Combine PDFs dialogs
  pdfeditor/     PDF Editor: document model, canvas, tools, text layout, panels, dialogs
  cli.py         command-line interface (also hosts the Office helper: `fct-cli office-host`)
run_gui.py / run_cli.py / run_pdfeditor.py   entry points
tests/           sample generator, full conversion matrix, GUI flow tests, ID card and Combine PDFs tests
packaging/       PyInstaller spec, version resources, Inno Setup script, notices
tools/           icon / installer artwork generator
build.ps1        one-step build (venv → assets → PyInstaller → smoke test → installer)
```

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_gui.py                     # start the app
.\.venv\Scripts\python.exe run_cli.py convert file.jpg --to pdf
.\.venv\Scripts\python.exe run_pdfeditor.py [file.pdf]       # start the PDF Editor
```

### Tests

```powershell
.\.venv\Scripts\python.exe tests\make_samples.py tests\samples   # one sample per input format
.\.venv\Scripts\python.exe tests\run_matrix.py --workers 5         # every offered conversion, validated
.\.venv\Scripts\python.exe tests\gui_flow.py                       # drives the real window offscreen
.\.venv\Scripts\python.exe -m pytest tests\test_core.py tests\test_idcard.py tests\test_pdfmerge.py -q   # engine, ID card, Combine PDFs
.\.venv\Scripts\python.exe tests\gui_combine.py <work-dir>          # drives Combine PDFs offscreen (button, dialog, passwords, order)
.\.venv\Scripts\python.exe tests\pdfeditor_flow.py <work-dir>          # drives the PDF Editor offscreen (48 checks)
.\.venv\Scripts\python.exe tests\pdfeditor_sweep.py <work-dir>         # long edits, every control/tool/action; fails on any unhandled exception
.\.venv\Scripts\python.exe tests\pdfeditor_export.py <work-dir>        # opens docx/xlsx/csv/pptx/... and exports to every type, re-read with independent readers
```

`run_matrix.py` converts every sample to every target the app offers and re-opens each
output with an independent reader (Pillow, PyMuPDF, python-docx, openpyxl, FFmpeg probe,
zip/tar/7z readers, fontTools …). Add `--exe dist\FileConversionTool\fct-cli.exe` to run
the same matrix against the packaged build.

### Build the installer

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Requires Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

## License

File Conversion Tool is free software, released under the **GNU Affero General Public License
v3.0** (see [LICENSE](LICENSE)). That matches its strictest components: PyMuPDF and EbookLib are
AGPL-3.0 and the bundled FFmpeg build is GPL-3.0. Every other bundled component keeps its own
license (see `packaging/THIRD_PARTY_NOTICES.txt`). Anyone who redistributes the installer must make
the corresponding source code, this repository, available under the same terms.
