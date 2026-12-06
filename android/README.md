# File Converter for Android

The phone edition of File Conversion Tool converts pictures, PDF, Office documents, audio, video,
text and data files, edits PDFs, scans documents to PDF, and places the **front and back of an ID
card on one page**. All file processing takes place on the phone.

| Edition | Features and distribution |
|---|---|
| `offline` | Sideloaded APK with all editing and conversion tools. Android blocks app network access. |
| `play` | Google Play bundle with free conversion, scanning, ID card and PDF editing tools. An optional sponsor or AdMob banner appears at the bottom of Home. |

The editions share the package name `com.fileconversiontool.app`. Android installs one edition at a
time and requires matching app signing certificates for an update. See the [marketplace release
guide](../docs/MARKETPLACE_RELEASE.md) for Play Console, signing, sponsor and payout setup.

Signed APK: `release/FileConverter-1.6.0.apk` (about 11 MB, Android 10 or newer). It installs over
any earlier version as an update. Earlier APKs are kept in `release/`; what changed in each version
is listed at the end of this file.

## Install on your phone

1. Get `FileConverter-1.6.0.apk` from the release you trust and verify its SHA-256 against the
   accompanying `.sha256` file before copying it to your phone.
2. Open the APK from Files. If Android asks for *Install unknown apps* permission, allow it for
   Files to complete this installation. You can turn the permission off afterward.
3. Tap **Install** if the package passes Android's checks. Keep Play Protect enabled. If Android
   blocks the installation, verify the package and its source before trying again.

**Updating:** install the newer APK the same way, on top of the old one. It is signed with the same key,
so Android treats it as an update and keeps your settings. (A different key would force an uninstall first.)

## What it does

| Feature | Details |
|---|---|
| **Convert files** | Pictures: JPG, PNG, WebP, HEIC, AVIF, GIF, BMP → JPG / PNG / WebP / PDF. PDF → JPG / PNG (one file per page), Word, Excel or text. Word (.docx) and PowerPoint (.pptx) → PDF or text. Excel (.xlsx) → PDF or CSV. CSV → Excel, JSON or PDF; JSON → CSV. Text → PDF. Audio and video → M4A, WAV or MP4 (using the phone's hardware codecs). Pick several files, choose a target for each (or one for all), convert, then open or share the result. |
| **Photos to PDF** | Several pictures become one PDF, one picture per page. JPEG photos are embedded without recompression. |
| **Combine PDFs** | Several PDF files become one PDF. Pick them (long-press the first file in the picker, then tap the others), put them in order with the up / down arrows, and tap **Combine**. Each file gets a bookmark with its name (switch off with *Add a bookmark for each file*); bookmarks, links, comments and form fields the files already had are kept. A protected PDF asks for its password once; the combined PDF has no password (add one with *Edit a PDF* → ⋮ → *Password…*). Saved as `<first file>_combined.pdf` in `Download/File Conversion Tool`. |
| **ID card copy** | Front and back on one A4 / US Letter page at real size (85.6 × 54 mm), saved as PDF or JPG. Or choose *Save as* → **Separate**: the front and the back become two JPG pictures (`… - front.jpg`, `… - back.jpg` in `Pictures/File Conversion Tool`), each with just the straightened card, for forms that ask for each side on its own. Take the photos with the camera (automatic edge detection) or choose them from the gallery (the card is found automatically; drag the corner handles to fine-tune). Rotate buttons fix sideways cards. |
| **Watermark** (ID card copy, optional) | Prints a line of text diagonally and repeatedly across both card pictures, for example *For rental application only · 25 Nov 2026*, so a soft copy that is sent to someone can't be reused for anything else. Choose the text (or tap a suggestion), whether to add today's date, the strength (light / normal / strong) and the color (red / gray / blue). The page preview shows it live. It is drawn into the pixels of the saved PDF or JPG, so it can't be switched off afterwards; the blank page around the cards stays clean. |
| **Scan to PDF** | Google's document scanner: camera, automatic cropping, filters. Scan one sheet or many: *Scan more* adds the next sheet, the arrows change the order, and the pages are saved as **one PDF** or as **a separate PDF for each page**. |
| **Share into the app** | Use Android's *Share* from Gallery, Files or WhatsApp and choose **File Converter**. |
| **Edit a PDF** | See *PDF editor* below. Open from the home screen, from a PDF in *Recent files*, or with *Open with* → **Edit PDF (File Converter)** in Files, e-mail or a messenger. |
| **Light / dark theme** | *Settings* (the gear on the home screen) → *Appearance* → **System** (follows the phone's dark theme setting), **Light** or **Dark**. PDF pages themselves stay white. On Android 10 and 11 the launch screen follows the phone's setting. |

## PDF editor

Opens PDFs. It also opens pictures, text files, CSV, Word (.docx), Excel (.xlsx) and PowerPoint (.pptx), which
are first turned into a PDF with a simple layout.

**Add things** (move, resize, rotate, duplicate, bring to front or back; unlimited undo / redo):

* **Text:** tap where it goes, then change size, color, bold / italic / underline, font (sans, serif, mono,
  handwriting) and alignment; drag the side handles to change the width; double-tap to edit the words.
  Korean and other languages work: the phone's own fonts are embedded.
* **Pictures** from the gallery, and a **signature** (drawn on a pad, typed in a handwriting font, or
  photographed on white paper; the paper is removed).
* **Markup:** highlight, underline and strike through (drag across the words), sticky notes (saved as real PDF
  annotations), freehand drawing, boxes, ovals, lines, arrows and whiteout. Comments already in a PDF are shown.
* **Links:** drag a box, then give a web or mail address, or a page number.

**Change what is already there**

* **Edit** tool: tap a line of the PDF's own text to change it. The saved copy no longer contains the old words,
  and the new ones sit on the same line in a similar font. Tap a picture in the PDF to move, resize or delete it.
* **Redact:** mark areas that must be gone for good. In the saved copy those pages are turned into pictures with
  the areas blacked out, so the hidden words and pictures are no longer in the file.
* **Forms:** tap a field to fill it in (text, check boxes, option buttons, lists), in any language.

**Pages** (the grid button, or ⋮ → *Pages…*): rotate, move earlier or later, duplicate, delete, add a blank page,
add the pages of another file, or save the chosen pages as a new PDF.

**The ⋮ menu:** *Find text*; *Page numbers…* (six positions, four styles, first number, none on the first page);
*Watermark…* on every page (text, color, strength, diagonal or level); *Document properties…*; *Password…*
(AES-256); *Export…* (Word, Excel, CSV, text, PNG or JPG); *Print* (Android's print screen, which can also save
as PDF).

**Saving:** *Save* writes a new copy to `Download/File Conversion Tool` (the original is never changed) with
*Open* and *Share*. A password-protected PDF asks for its password, and the copies you save from it **keep that
password** unless you remove it under *Password…* (the desktop editor works the same way). Exports and printouts
are not password-protected.

**Good to know**

* Moving or deleting a picture that was already in the PDF only **covers** the original, which stays inside the
  file. Text inside embedded form objects (used by some templates) is covered in the same way. Whiteout only
  covers too. **Use Redact for anything that must really be removed.**
* Redacted pages become pictures, so their text can no longer be selected or searched.
* An edited line does not re-flow the lines after it.
* Scanned pages are pictures: there is no text to edit or find (the phone has no OCR). You can still write on them.
* Forms can be filled in the PDF you opened, not on pages added from another file.
* Word and Excel files are shown with a simpler layout than on the PC, which uses Microsoft Office. Word and Excel
  **exports** are rebuilt from the positions of the text (tables arrive in Word as lines of text), so complex pages
  may need touching up.
* There is no autosave: save before you switch to other apps for a long time.
* Some viewers built on Android's own PDF engine don't show annotations (highlight, underline, strikethrough,
  notes); Google Drive, Chrome, Acrobat and desktop viewers do.

Results are saved in `Pictures/`, `Movies/`, `Music/` or `Download/` inside a folder named
**File Conversion Tool**, and listed under *Recent files* on the home screen.

### Not available on the phone
* **Desktop only:** eBook, archive, font and OpenDocument (.odt, .ods, .odp) conversions; old `.doc`, `.xls` and
  `.ppt` files.
* **PDF editor, desktop only:** selecting and copying text, and exporting to PowerPoint, OpenDocument, RTF, web
  page, Markdown, e-book, XPS or other picture types.
* **Passwords:** password-protected Office files are refused. The converter also refuses protected PDFs; open them
  in the PDF editor and use *Export…* instead.
* Camera scanning needs Google Play services (phones without them can still use *Gallery*).

## Build from source

Requirements: Android Studio (includes the JDK and SDK). From this folder:

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat assembleOfflineDebug    # app\build\outputs\apk\offline\debug\app-offline-debug.apk
.\gradlew.bat assembleOfflineRelease  # app\build\outputs\apk\offline\release\app-offline-release.apk
.\gradlew.bat bundlePlayRelease       # app\build\outputs\bundle\playRelease\app-play-release.aab
```

`local.properties` must contain `sdk.dir=C\:/Users/<you>/AppData/Local/Android/Sdk`.

Set `PRIVACY_POLICY_URL` and `AD_REPORT_URL` to public HTTPS pages for the Play edition. Set
`ADMOB_APP_ID` and `ADMOB_BANNER_ID` to the Android IDs from your AdMob account for production ads.
An optional `SPONSOR_CONFIG_URL` supplies one direct sponsor. An enabled sponsor appears first.
Otherwise, a configured AdMob banner can appear after Google's UMP SDK determines ad eligibility.
Files, scans and conversion results stay on the phone.

Play debug builds use AdMob only when you opt in to safe Google test IDs. Supply HTTPS privacy and
report URLs to exercise the banner. A configured direct sponsor takes priority in debug too.

```powershell
.\gradlew.bat assemblePlayDebug -PADS_TEST_MODE=true -PPRIVACY_POLICY_URL=https://example.com/privacy -PAD_REPORT_URL=https://example.com/report
```

Use AdMob's **Privacy & messaging** to set up consent messages for your app. When Google requires a
privacy entry point, **Settings → Ad privacy settings** reopens those options.
[AdMob Android SDK](https://developers.google.com/admob/android/next-gen/quick-start) · [UMP consent](https://developers.google.com/admob/android/privacy) · [Test ads](https://developers.google.com/admob/android/next-gen/test-ads)

### Signing key — keep a backup!
`keystore/fct-release.jks` and `keystore.properties` (passwords) sign the release APK. Neither is
in version control. **Back both up somewhere safe**: Android only installs an update over an
installed app if it is signed with the same key, so if the key is lost, a new version can only be
installed after uninstalling the old one (its saved settings are lost).

### Tests

```powershell
.\gradlew.bat testOfflineDebugUnitTest          # conversion, PDF editor and theme JVM tests
.\gradlew.bat testPlayDebugUnitTest             # same JVM tests plus sponsor validation checks
.\gradlew.bat connectedOfflineDebugAndroidTest  # conversion, Combine PDFs, Scan to PDF and editor checks on a running emulator or phone
.\gradlew.bat lintOfflineDebug lintPlayDebug    # static checks for both editions
```

The editor's gesture tests use Compose UI testing; Espresso 3.7.0 or newer is required on Android 16+.
For 1.6.0, 67 JVM tests (70 for the Play edition) and 86 emulator tests passed on an Android 17 emulator, and lint found
no errors in either edition and nothing that needs a newer Android than the minimum (10).

The emulator tests run every converter and re-open each result with an independent reader
(PdfRenderer, BitmapFactory, MediaExtractor), render the ID page and check card positions in pixels (and the separate front and back pictures),
and test card detection with tilted, rotated, white-on-dark and striped cards. Uninstall a
release-signed copy of the app from the test device first (different signature). The tests uninstall the
app when they finish, so **never run them on a phone that has your real copy installed** (and when a phone and an
emulator are both attached, pin the run to the emulator: `$env:ANDROID_SERIAL = "emulator-5554"`).

`tools/` holds emulator helpers used during development (`ui.py` taps through the UI,
`drag_corners.py` performs the corner-handle drags, `push_samples.sh` copies sample files over).

## Code map

```
app/src/main/java/com/fileconversiontool/app/
  core/      Formats, Converter (dispatcher), ImageOps, PdfTools, JpegPdf (PDF writer), DataConvert,
             DocxText, MediaConvert (Media3 Transformer + MediaCodec WAV), Output (MediaStore saving),
             OfficeFiles (reads .docx/.xlsx/.pptx, writes .docx/.xlsx/.csv), DocumentPdf (lays them out as
             PDF pages), DocumentImport (turns another kind of file into a PDF), PdfMerge (Combine PDFs)
  idcard/    IdCard (page layout, PDF/JPG, one side as its own picture, Perspective corner warp), CardDetector (automatic card finding),
             Watermark (text printed into the card pictures)
  ui/        Compose screens: Home, Convert, Combine, Scan, IdCard, CornerEditor, Settings; Google scanner wrapper
  pdfedit/   PDF editor:
             pure Kotlin    Geometry, EditObject, ObjectOps, EditorModel (pages, objects, undo), TextLines
             saving         PdfComposer (order of work), PageAssembly (page tools), Forms, TextRemover,
                            OverlayDrawer + OverlayStamper, Decorations (page numbers, watermark), Redaction,
                            AnnotationFlattener
             reading        PageRenderer (Android's PdfRenderer), TextIndex (text positions), PictureFinder,
                            PdfExport
             screens        PdfEditorViewModel, PdfEditorScreen, PagesScreen, PageCanvas (gestures), EditorBars,
                            EditorDialogs, MoreDialogs, ImageStore, SignatureImages, PrintSupport
  AppViewModel.kt, CombineViewModel.kt (the Combine PDFs list), ScanViewModel.kt (scanned pages waiting to be
  saved), MainActivity.kt
```

**How the editor saves:** pages are first rearranged (removed pages are taken out of the file, not just hidden), then
form values are written. On each page, text the user changed is deleted from the page's drawing instructions
(`TextRemover`), and added objects are drawn by Android into an overlay page (so the phone's fonts are embedded and
text stays real text) that PDFBox stamps on top; markers, notes and links become PDF annotations. Then the document
properties are set, pages with redactions are turned into pictures, and the password (if any) is applied last. A
protected PDF is unlocked into a working copy in the app's private cache, which is deleted when the editor is
closed.

Android's `PdfRenderer` (used for display) must be given an explicit scale matrix: without one it scales by the page
size cut to whole points. It also never draws annotations or form fields, so the editor shows a copy with existing
comments painted into the pages and draws form values itself.

## Third-party software added for the PDF editor

* **PDFBox-Android 2.0.27.0** (Apache License 2.0), a port of Apache PDFBox by Tom Roush.
* **Bouncy Castle** 1.72 (`bcprov`, `bcpkix`, `bcutil`; Bouncy Castle Licence, MIT style), used by PDFBox.

## Version history

- **1.6.0** (versionCode 8) – **ID card copy** can save the front and the back as **two separate JPG pictures**
  (*Save as* → *Separate*), each with just the straightened card and the watermark if it is on. The preview then shows
  both pictures, the *Saved* box lists each file with its own *Open*, and *Share* sends both.
- **1.5.0** (versionCode 7) – **Scan to PDF** takes as many sheets as you like: after each scan the pages appear in a
  list where *Scan more* adds the next sheet, the arrows change the order and the bin removes a page. Save them as
  **one PDF** or as **a separate PDF for each page**. Pages you leave unsaved wait for you (the Home card shows how
  many). Scanned pages go into the PDF without being compressed a second time, on the page size chosen in Settings.
- **1.4.0** (versionCode 6) – **Combine PDFs** on the home screen: join several PDF files into one, in the order you
  choose, with a bookmark for each file; protected PDFs are unlocked with their password. New `play` edition for Google
  Play: free tools with an optional direct sponsor or AdMob banner on Home (the `offline` APK has no ads and no internet
  permission).
- **1.3.0** (versionCode 5) – *Settings → Appearance*: choose the **System**, **Light** or **Dark** theme. The status
  bar and, on Android 12 and later, the launch screen match the choice.
- **1.2.0** (versionCode 4) – the PDF editor gets most of the desktop editor's features: page tools, page numbers,
  watermark, document properties, passwords, links, form filling, find, editing the PDF's own text and pictures, redaction,
  export and print; it also opens pictures, text, CSV, Word, Excel and PowerPoint files. The converter adds Word /
  PowerPoint / Excel / CSV → PDF, PDF → Word / Excel / text, Excel ↔ CSV and PowerPoint → text.
- **1.2.0-beta1** (versionCode 3, preview) – **PDF editor**: text, pictures, signatures, markup, drawing, shapes,
  whiteout, notes, undo / redo, save a copy; "Open with" for PDFs. The APK grows by about 6 MB (PDFBox-Android).
- **1.1.0** – ID card copy: optional watermark (your text, today's date, strength and color) printed across both
  card pictures of the saved PDF or JPG. Larger page preview.
- **1.0.0** – first release: file conversion, photos to PDF, ID card copy, scan to PDF.
