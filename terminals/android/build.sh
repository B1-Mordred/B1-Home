#!/bin/sh
# No network, Gradle, external repositories or exported signing keys.
set -eu
umask 077
[ "$#" -eq 4 ] || { echo "build.sh B1-IP ca.crt keystore.p12 ausgabe.apk" >&2; exit 2; }
src=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
sdk=${ANDROID_HOME:?Android SDK mit Plattform 35 erforderlich}
tools="$sdk/build-tools/35.0.0"
jar="$sdk/platforms/android-35/android.jar"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/res/raw" "$tmp/res/xml" "$tmp/res/drawable" "$tmp/classes" "$tmp/dex"
python3 "$src/../provision.py" "$1" "$2" "$tmp" android
cp "$src/trust.xml" "$tmp/res/xml/"
cp "$src/ring.xml" "$tmp/res/drawable/"
"$tools/aapt2" compile --dir "$tmp/res" -o "$tmp/res.zip"
"$tools/aapt2" link -I "$jar" --manifest "$src/AndroidManifest.xml" "$tmp/res.zip" -o "$tmp/app.apk"
java -m jdk.compiler/com.sun.tools.javac.Main -source 11 -target 11 -cp "$jar" -d "$tmp/classes" "$tmp/Station.java" "$src/Terminal.java"
"$tools/d8" --min-api 28 --lib "$jar" --output "$tmp/dex" "$tmp/classes/de/b1home/terminal/"*.class
(cd "$tmp/dex" && zip -q "$tmp/app.apk" classes.dex)
"$tools/zipalign" -f -p 4 "$tmp/app.apk" "$tmp/aligned.apk"
"$tools/apksigner" sign --ks "$3" --out "$tmp/terminal.apk" "$tmp/aligned.apk"
"$tools/apksigner" verify --verbose "$tmp/terminal.apk"
cp "$tmp/terminal.apk" "$4"
