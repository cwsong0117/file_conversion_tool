# File Converter for Android

The phone edition of File Conversion Tool: convert pictures, PDF, audio, video, text and data
files on your phone, scan documents to PDF, and put the **front and back of an ID card on one page**.
Everything happens on the phone. The app has **no internet permission**, so Android itself
guarantees that your files and scans can never be uploaded by it.

Signed APK: `release/FileConverter-1.0.0.apk` (about 4 MB, Android 10 or newer).

## Install on your phone

1. Copy `FileConverter-1.0.0.apk` to the phone (USB cable, Google Drive, e-mail, or a messenger).
2. Open it on the phone. Android asks to allow installing apps from this source
   (Settings → *Install unknown apps*): allow it for the app you opened the file with.
3. Tap **Install**. If Play Protect says the developer is unknown, choose **Install anyway**
   (the app is signed with your own key, not distributed through the Play Store).

## What it does

| Feature | Details |
|---|---|
| **Convert files** | Pictures: JPG, PNG, WebP, HEIC, AVIF, GIF, BMP → JPG / PNG / WebP / PDF. PDF → JPG / PNG (one file per page). Text → PDF. Word (.docx) → text. CSV ↔ JSON. Audio and video → M4A, WAV or MP4 (using the phone's hardware codecs). Pick several files, choose a target for each (or one for all), convert, then open or share the result. |
| **Photos to PDF** | Several pictures become one PDF, one picture per page. JPEG photos are embedded without recompression. |
| **ID card copy** | Front and back on one A4 / US Letter page at real size (85.6 × 54 mm), saved as PDF or JPG. Take the photos with the camera (automatic edge detection) or choose them from the gallery (the card is found automatically; drag the corner handles to fine-tune). Rotate buttons fix sideways cards. |
| **Scan to PDF** | Google's document scanner: camera, automatic cropping, filters, multi-page PDF. |
| **Share into the app** | Use Android's *Share* from Gallery, Files or WhatsApp and choose **File Converter**. |

Results are saved in `Pictures/`, `Movies/`, `Music/` or `Download/` inside a folder named
**File Conversion Tool**, and listed under *Recent files* on the home screen.

### Not available on the phone
Word / Excel / PowerPoint / OpenDocument conversions, eBooks, archives and fonts need the
desktop edition. Password-protected PDFs and Office files are refused with a clear message.
Camera scanning needs Google Play services (phones without them can still use *Gallery*).

## Build from source

Requirements: Android Studio (includes the JDK and SDK). From this folder:

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat assembleDebug          # app\build\outputs\apk\debug\app-debug.apk
.\gradlew.bat assembleRelease        # signed, shrunk APK: app\build\outputs\apk\release\app-release.apk
```

`local.properties` must contain `sdk.dir=C:/Users/<you>/AppData/Local/Android/Sdk`.

### Signing key — keep a backup!
`keystore/fct-release.jks` and `keystore.properties` (passwords) sign the release APK. Neither is
in version control. **Back both up somewhere safe**: Android only installs an update over an
installed app if it is signed with the same key, so if the key is lost, a new version can only be
installed after uninstalling the old one (its saved settings are lost).

### Tests

```powershell
.\gradlew.bat testDebugUnitTest          # 18 JVM tests: CSV/JSON, formats, PDF writer structure, WAV header
.\gradlew.bat connectedDebugAndroidTest  # 33 tests on a running emulator or phone
```

The emulator tests run every converter and re-open each result with an independent reader
(PdfRenderer, BitmapFactory, MediaExtractor), render the ID page and check card positions in pixels,
and test card detection with tilted, rotated, white-on-dark and striped cards. Uninstall a
release-signed copy of the app from the test device first (different signature).

`tools/` holds emulator helpers used during development (`ui.py` taps through the UI,
`drag_corners.py` performs the corner-handle drags, `push_samples.sh` copies sample files over).

## Code map

```
app/src/main/java/com/fileconversiontool/app/
  core/      Formats, Converter (dispatcher), ImageOps, PdfTools, JpegPdf (PDF writer), DataConvert,
             DocxText, MediaConvert (Media3 Transformer + MediaCodec WAV), Output (MediaStore saving)
  idcard/    IdCard (page layout, PDF/JPG), Perspective (corner warp), CardDetector (automatic card finding)
  ui/        Compose screens: Home, Convert, IdCard, CornerEditor, Settings; Google scanner wrapper
  AppViewModel.kt, MainActivity.kt
```
