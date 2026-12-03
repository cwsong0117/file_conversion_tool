# File Conversion Tool — User Guide

File Conversion Tool converts files between more than 80 formats — images, PDF, Word,
Excel, PowerPoint, eBooks, data files, audio, video, archives and fonts. Everything runs
**on your own computer**: no file is ever uploaded to the internet.

It can also **combine several PDFs into one** (section 1).

The installation also contains the **PDF Editor** — a separate program for changing the
text of a PDF, adding pictures and signatures, filling in forms and organising pages
(see section 3).

---

## 1. Converting files

1. **Add files** — drag them onto the window, click **Choose files**, or **Add folder**
   (adds every file inside a folder, including sub-folders). You can also paste copied
   files with `Ctrl+V`.
2. **Pick the target format** — each file shows a button such as `PDF ▾`. Click it to open
   the format picker: choose a category on the left or type in the search box (for
   example `png` or `word`). To give every file the same target, use **Convert all to**.
3. **Choose where to save** — *Same folder as each file* (default) or a *Custom folder*.
4. Click **Convert**. Each file shows its progress; click **Cancel** to stop.
5. When a file is done, click the folder icon (or double-click the row) to open the
   result. Right-click a row for *Show in folder*, *Convert again* and more.

Existing files are never overwritten unless you change that in Settings — a new file is
saved as `name (1).ext` instead.

### Combine images into one PDF
When two or more images are set to **PDF**, tick **Combine all images into one PDF**. The
images are placed in list order into a single file named `<first image>_combined.pdf`.

### Combine PDFs into one PDF
Click **Combine PDFs** at the top of the window. (When the list already holds two or more
PDFs, the link **Combine the PDFs in this list into one PDF…** under the list opens it with
those files.)

1. **Add PDFs…** or drop PDF files onto the list. A password-protected PDF asks for its
   password once; the combined PDF has no password.
2. Put the files in order: drag them, or select one and use **Move up**, **Move down** or
   **Sort by name**. The files are joined from top to bottom.
3. **Add a bookmark for each file** (on by default) gives the new PDF a bookmark with each
   file's name. Bookmarks the files already had are kept and moved to their new pages.
4. Check **Save as** (suggested: `<first file>_combined.pdf` next to the first file;
   **Browse…** to choose another name or folder) and click **Combine**.

Links, comments and form fields are kept. When it is done, **Open** or **Show in folder**.
To change pages afterwards (remove, turn, reorder single pages), open the result in the
PDF Editor.

### Files that produce several outputs
Converting a multi-page PDF or presentation to images (PNG, JPG…) or a workbook with
several sheets to CSV creates one file per page/sheet, saved together in a folder named
`<file>_<format>` (for example `report_png`).

### If a conversion fails
The row turns red with a short explanation. Click the **i** button for details, or the
**↻** button to try again (for example after choosing another target format). Common
reasons: the file is password-protected, damaged, or DRM-protected (eBooks).

---

## 2. ID card copy (front and back on one page)

Click **ID card** at the top of the window.

1. **Front** — click *Choose picture…* (a phone photo, a scan, or a PDF of a scan), drag a
   picture onto the box, or click *Scan…* to use a flatbed scanner.
2. **Back** — the same for the back of the card.
3. The card is found, cut out and straightened automatically ("✓ Card found and
   straightened"). If the edges were not found, or you want to fine-tune them, click the
   corners button (↗) and drag the four handles onto the card's corners. Use ↺ / ↻ to
   turn a side the right way up.
4. Choose the **page** (A4 or US Letter), the **card size** — *Actual size* (85.6 × 54 mm,
   like a photocopy) or *Large* — and **Save as** PDF, JPG or PNG.
5. Click **Save page…**.

**Watermark (optional).** Tick **Add a watermark** under the two pictures to print a line of
text diagonally and repeatedly across both cards, for example *For rental application only ·
25 Nov 2026*, so a soft copy that you send to someone can't be reused for anything else. Click
**Customize…** to choose the text (pick a suggestion or type your own, up to 60 characters),
whether to add today's date, the **strength** (Light / Normal / Strong) and the **color**
(Red / Gray / Blue); a live preview is shown in that window and on the card pictures. The
text is drawn into the pictures themselves (in the PDF as well as in JPG and PNG), so it can't
be switched off by opening the saved file, and the blank page around the cards stays clean.
If the watermark is on but has nothing to print (no text and no date), **Save page…** stays
locked so an unmarked copy is never saved by mistake. Your choices are remembered. Choose
*Light* if the details on the card must stay easy to read.

Tips for good photos: put the card on a dark, plain surface, fill most of the picture with
it, and avoid glare from lamps or the flash.

---

## 3. PDF Editor

Start it from the Start menu (*PDF Editor*), from the **PDF Editor** button at the top of the
converter window, or right-click a PDF in Explorer → *Edit with PDF Editor* (Windows 11:
*Show more options*). Everything happens on your computer. You can open PDF files, and also
Word, Excel, CSV, PowerPoint, text, pictures and other documents, and export your work as
Word, Excel, CSV, PowerPoint and more — see *Other file types* below.

### Edit text
* Choose **Edit** (or press **E**) and click any line of text. A box opens around it with the
  same font, size and colour — type to change it, select words to make them bold, italic or
  another colour. Click outside the box or press **Esc** when you are done.
* **Text** (**T**) adds a new text box anywhere: click the page and type. Use the bar under
  the toolbar to choose the font, size, colour, bold / italic / underline and alignment.
  Drag the right-hand handle to make a box wider. Korean, Chinese, Japanese and other
  languages work too.
* If a font in the PDF is not installed on your PC, a similar one is used for the lines you
  change; the rest of the page is left exactly as it was.

### Pictures and signatures
* **Picture** — pick a JPG, PNG, WebP, HEIC… file, or just **drag a picture onto the page**
  (pasting a picture from the clipboard works too).
* **Move** a picture by dragging it anywhere on its page; **resize** it
  by dragging a corner (hold **Shift** to stretch freely); use the arrow keys to nudge it.
  The bar above the page also lets you rotate it, change its transparency, and bring it to
  the front or send it to the back.
* With **Edit**, click a picture that is already in the PDF to move, resize or delete it.
* **Signature** — draw it with the mouse or finger, type your name in a handwriting style,
  or use a photo of your signature (the white background is removed). Tick *Save this
  signature* to reuse it later.

### Mark up and annotate
**Highlight** (H), **Underline** (U), **Strikethrough** (K): drag across text.
**Note** (N): a sticky note with a comment. **Rectangle** (R), **Ellipse** (O), **Line** (L),
**Arrow** (A) and **Draw** (P, freehand). **Link** adds a clickable link to a web address or
another page. **Whiteout** (W) covers something with a white box. **Redact** permanently
removes the text and pictures under a box — they cannot be recovered from the saved file.
Double-click any object to change its colour, line width or text.

### Forms and pages
* Fill in form fields (text boxes, check boxes, option buttons, drop-down lists) by clicking them with the
  **Select** tool.
* The thumbnail strip on the left shows every page: click to jump, drag to reorder,
  Ctrl- or Shift-click to select several pages. The **Pages** menu rotates, deletes, duplicates and moves pages,
  inserts a blank page or pages from another file, and extracts pages into a new PDF.
* **Insert → Page numbers** and **Insert → Watermark** work on the whole document.
* **Find** (Ctrl+F) searches the text; **File → Password protection…** encrypts the saved
  file (AES-256); **File → Document properties…** edits the title, author and other details.

### Other file types: open and export
**Open** (Ctrl+O) is not limited to PDF. It also takes Word (`.docx`, `.doc`, `.odt`, `.rtf`),
Excel and CSV (`.xlsx`, `.xls`, `.ods`, `.csv`, `.tsv`), PowerPoint (`.pptx`, `.ppt`, `.odp`), text,
Markdown and web pages, pictures, e-books and JSON / XML / YAML files — the *Files of type* list
groups them, and you can also drag any of them onto the window. The file is converted to PDF
first, so you can edit it like any other PDF.

**File → Export…** (**Ctrl+Shift+E**, or the **Export** button in the toolbar; its arrow lists the
types directly) turns the document — with all your changes — into another file type:

| Export as | What you get |
|---|---|
| Word (`.docx`, `.doc`), OpenDocument (`.odt`), Rich Text (`.rtf`) | An editable document. The layout is rebuilt from the PDF, so a complicated page may need touching up in Word. |
| Excel (`.xlsx`) and CSV (`.csv`) | Tables on the pages become Excel sheets, or CSV files (one per table, in a new folder). Without tables, each line of text becomes a row. |
| PowerPoint (`.pptx`) | One slide per page, each page placed on its slide as a picture. |
| Text, web page, Markdown, e-book, XPS | The text and pictures of the document in that format. |
| Pictures (PNG, JPEG, TIFF, WebP, GIF, BMP, HEIC, AVIF, SVG) | One picture per page (a new folder when there are several); choose the resolution in dpi. |

Choose the pages (all, the current one, or a range such as `1-3, 5`), then the file name. For CSV you can
also pick the column separator (comma, semicolon or tab) and whether to export every table or only the
first one. Exporting never changes the PDF you have open. **Save As** (Ctrl+Shift+S) offers the same types
in its *Save as type* list and writes a converted copy. Only the types that work on your PC are listed:
Word 97-2003 (`.doc`) and XPS need Microsoft Word to be installed.

### Saving and shortcuts
Nothing is changed in your file until you save — every edit can be undone (**Ctrl+Z**, redo
**Ctrl+Y**), even after many steps. **Ctrl+S** saves, **Ctrl+Shift+S** saves a copy,
**Ctrl+Shift+E** exports as another file type, **Ctrl+P** prints, **Ctrl+C / X / V / D** copy, cut, paste and duplicate objects, **Delete**
removes the selection, **Ctrl+mouse wheel** zooms, **Space** switches to the Hand tool (scroll by
dragging), and the arrow keys nudge the selected object (hold **Shift** for bigger steps). Links, bookmarks,
form fields and the text of untouched pages stay intact in the saved PDF.

---

## 4. Windows integration (optional, chosen during installation)

* **Right-click menu** — right-click files in Explorer → *Convert with File Conversion
  Tool* (on Windows 11 this is under *Show more options*). Selected files are added to the
  open window.
* **Send to** — right-click → *Send to* → *File Conversion Tool*. Works with any number of
  selected files.
* **Edit with PDF Editor** — right-click a PDF → *Edit with PDF Editor*. The PDF Editor also
  appears under *Open with* for PDF files; it never replaces your default PDF program.

---

## 5. Settings

Open **Settings** in the top-right corner.

| Tab | Options |
|---|---|
| General | Theme (follow Windows / light / dark), how many files convert at once, overwrite or keep both, open the output folder when finished, engine for Office documents, Office time limit |
| Images | Quality for JPG/WebP/AVIF/HEIC, resize (percentage, fit within, exact size), background colour for transparent images saved as JPG/BMP, keep photo information (EXIF), SVG scale |
| PDF | Page size, orientation and margin for *images → PDF*; resolution (DPI) and page range for *PDF → images/Word/Excel…* |
| Documents & Data | Page size and font size for the built-in PDF renderer, CSV separator, UTF-8 BOM for Excel, one or all sheets |
| Audio | Bitrate, sample rate, mono/stereo |
| Video | Resolution, quality, frame rate, remove sound, smart copy (fast container change without re-encoding), GIF frame rate and width |

---

## 6. Supported conversions

Open **Formats** in the app for the complete, searchable list. In short:

| Category | Formats |
|---|---|
| Images | JPG, PNG, WebP, GIF (also animated), BMP, TIFF (multi-page), ICO, HEIC/HEIF, AVIF, SVG, TGA, PPM, JPEG 2000, PSD, PCX, EMF, WMF — and to/from PDF |
| PDF | → Word (DOCX), Excel (tables), PowerPoint, images, SVG, text, HTML, Markdown, EPUB |
| Documents | DOCX, DOC, ODT, RTF, TXT, Markdown, HTML, XPS → PDF, Word, ODT, RTF, text, HTML, Markdown, EPUB, images |
| Spreadsheets | XLSX, XLSM, XLSB, XLS, ODS, CSV, TSV → each other, PDF, HTML, Markdown, JSON, XML, YAML |
| Presentations | PPTX, PPT, PPSX, ODP → PDF, images, PPTX/PPT/ODP, text |
| eBooks | EPUB, MOBI, FB2, CBZ → PDF, EPUB, HTML, text, images |
| Data | JSON, XML, YAML ↔ each other and CSV/Excel |
| Audio | MP3, WAV, OGG, FLAC, AAC, M4A, M4R (iPhone ringtone), WMA, OPUS, AIFF, AMR, AC3, APE, MKA |
| Video | MP4, MKV, AVI, MOV, WebM, WMV, FLV, M4V, MPEG, 3GP, TS, OGV, VOB → each other, animated GIF, or audio only |
| Archives | ZIP, 7Z, TAR, TAR.GZ, TAR.BZ2, TAR.XZ |
| Fonts | TTF, OTF, WOFF, WOFF2 |

**Office documents:** if Microsoft Office (or LibreOffice) is installed, it is used
automatically for the most faithful Word/Excel/PowerPoint conversions. Without Office the
built-in engine still converts most documents, with simpler layout.

**Not supported:** text recognition (OCR) of scanned documents, password-protected or
DRM-protected files, and RAR archives.

---

## 7. Command line (advanced)

The program folder also contains `fct-cli.exe` for scripts and batch jobs:

```
fct-cli convert photo.jpg --to pdf
fct-cli convert "C:\Scans\*.png" --to pdf --merge --out C:\Converted
fct-cli convert part1.pdf part2.pdf part3.pdf --to pdf --merge   (combine PDFs, in this order)
fct-cli convert "C:\Docs\*.pdf" --to pdf --merge --password secret --no-bookmarks
fct-cli convert movie.mkv --to mp4 --resolution 720
fct-cli formats docx          (what can a DOCX become?)
fct-cli info                  (which engines are available)
fct-cli idcard front.jpg back.jpg --out "ID card.pdf"   (ID card copy)
fct-cli idcard front.jpg back.jpg --watermark "For rental application only"   (with a watermark)
```

Run `fct-cli convert --help` for every option.

---

## 8. Troubleshooting

* **Logs:** menu `⋯` → *Open log folder* (`%LOCALAPPDATA%\FileConversionTool\logs`).
* **Settings file:** `%APPDATA%\FileConversionTool\settings.json` — delete it (with the
  app closed) to restore all defaults, or use *Restore Defaults* in Settings.
* **Word/Excel/PowerPoint conversion is slow the first time:** Office is started invisibly
  in the background; following files are faster.
* **Uninstall:** Windows Settings → Apps → *File Conversion Tool* → Uninstall.
