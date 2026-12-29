#!/bin/sh
# Makes dist/Movie Dub.app and the zip for the Releases page. Needs Apple's command line tools and uv.
set -e
cd "$(dirname "$0")/.."
APP="dist/Movie Dub.app"
rm -rf "$APP" dist/MovieDub.zip
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp mac/Info.plist "$APP/Contents/"
cp mac/AppIcon.icns "$APP/Contents/Resources/"
clang -arch arm64 -mmacosx-version-min=14.0 -O2 -o "$APP/Contents/MacOS/MovieDub" mac/launcher.c
cp app.py ui.html dub.py keystore.py whisper_lines.py gender.py gender_model.py mac/launch.sh LICENSE THIRD_PARTY.md "$(command -v uv)" "$APP/Contents/Resources/"
codesign --force --sign - "$APP/Contents/Resources/uv"
codesign --force --sign - "$APP"
codesign --verify --strict "$APP"
ditto -c -k --keepParent "$APP" dist/MovieDub.zip
ls -lh dist/MovieDub.zip
