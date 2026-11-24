#!/bin/bash
# Push sample files to the emulator's Download folder and print their MediaStore content URIs.
export MSYS_NO_PATHCONV=1
ADB="$LOCALAPPDATA/Android/Sdk/platform-tools/adb.exe"
SRC=E:/File_Conversion_Tool/tests/samples
DEST=/sdcard/Download/fct_test
"$ADB" shell rm -rf "$DEST"
"$ADB" shell mkdir -p "$DEST"
for f in "$@"; do
  "$ADB" push "$SRC/$f" "$DEST/$f" > /dev/null
  "$ADB" shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file://$DEST/$f" > /dev/null 2>&1
done
sleep 4
for coll in downloads images/media audio/media video/media; do
  "$ADB" shell content query --uri "content://media/external/$coll" --projection _id:_display_name:mime_type:relative_path 2>/dev/null | grep fct_test | sed "s#^#$coll  #"
done
