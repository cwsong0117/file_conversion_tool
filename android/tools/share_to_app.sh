#!/bin/bash
# Share one file (a MediaStore content URI) to the app, like "Share" from another app. Usage: share_to_app.sh <mime> <content-uri>
export MSYS_NO_PATHCONV=1
ADB="$LOCALAPPDATA/Android/Sdk/platform-tools/adb.exe"
"$ADB" shell am start -n com.fileconversiontool.app/.MainActivity -a android.intent.action.SEND -t "$1" --eu android.intent.extra.STREAM "$2" --grant-read-uri-permission 2>&1 | grep -v "^Starting"
