# Libraries used here (Compose, ML Kit, Media3) ship their own consumer rules.
# Keep line numbers so crash reports stay readable.
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile

# PDFBox-Android: the optional JPEG 2000 (JPX) library is not bundled. PDFs with JPX pictures are shown by Android itself;
# the editor never decodes pictures with PDFBox.
-dontwarn com.gemalto.jp2.**
