#!/usr/bin/env bash
# Тесты логики клавиатуры (Т9, жесты, разбор HTML) на обычной JVM, без Android.
# Нужны: kotlinc (скачивается build_apk.sh в .tools/), android.jar из пакета android-sdk-platform-23, java.
set -euo pipefail
cd "$(dirname "$0")/.."
ANDROID_JAR="${ANDROID_JAR:-/usr/lib/android-sdk/platforms/android-23/android.jar}"
KOTLINC=".tools/kotlinc/bin/kotlinc"
SRC=app/src/main/java/app/richpost/keyboard
OUT=$(mktemp -d)
"$KOTLINC" -nowarn -cp "$ANDROID_JAR" -jvm-target 1.8 -d "$OUT" tests/Tests.kt \
  $SRC/Suggest.kt $SRC/TextCtx.kt $SRC/Seed.kt $SRC/Phrases.kt $SRC/Prefs.kt $SRC/Draft.kt $SRC/HtmlClip.kt $SRC/TelegramHtml.kt
java -Dstdout.encoding=UTF-8 -cp "$OUT:.tools/kotlinc/lib/kotlin-stdlib.jar:$ANDROID_JAR" TestsKt app/src/main/assets
