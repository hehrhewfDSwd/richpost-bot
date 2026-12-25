#!/usr/bin/env bash
# Сборка APK без Android Studio и Gradle: только Kotlin-компилятор + aapt/dx/apksigner.
# Нужны (Ubuntu/Debian):  sudo apt install aapt apksigner zipalign dalvik-exchange android-sdk-platform-23 openjdk-17-jdk unzip curl
# Kotlin-компилятор скачивается автоматически в .tools/.
# Результат: ../webapp/downloads/richpost-keyboard.apk (+ version.json), его отдаёт сайт на /download/richpost-keyboard.apk
set -euo pipefail
cd "$(dirname "$0")"

VERSION_NAME="${VERSION_NAME:-1.3.0}"
VERSION_CODE="${VERSION_CODE:-4}"
NOTES="${NOTES:-Жесты и ввод свайпом, раскладки по алфавиту и другие форматы, быстрые настройки, иконки вместо меню, rich-буфер с премиум-эмодзи.}"
KOTLIN_VERSION="1.9.24"
ANDROID_JAR="${ANDROID_JAR:-/usr/lib/android-sdk/platforms/android-23/android.jar}"
DX="${DX:-/usr/lib/android-sdk/build-tools/debian/dx}"
KEYSTORE="${KEYSTORE:-richpost-release.keystore}"
KS_PASS="${KS_PASS:?Укажите пароль от ключа подписи: KS_PASS=... ./build_apk.sh}"
SRC=app/src/main
OUT=build
OUTDIR=../webapp/downloads

rm -rf "$OUT" && mkdir -p "$OUT"/{gen,classes,dex,apk} "$OUTDIR"

if [ ! -x .tools/kotlinc/bin/kotlinc ]; then
  mkdir -p .tools
  curl -sSL -o .tools/kotlin.zip "https://github.com/JetBrains/kotlin/releases/download/v${KOTLIN_VERSION}/kotlin-compiler-${KOTLIN_VERSION}.zip"
  unzip -q -o .tools/kotlin.zip -d .tools
fi

# версия в манифест
sed -E "s/android:versionCode=\"[0-9]+\"/android:versionCode=\"$VERSION_CODE\"/; s/android:versionName=\"[^\"]*\"/android:versionName=\"$VERSION_NAME\"/" \
  "$SRC/AndroidManifest.xml" > "$OUT/AndroidManifest.xml"

echo "== ресурсы и R.java"
aapt package -f -m -J "$OUT/gen" -M "$OUT/AndroidManifest.xml" -S "$SRC/res" -I "$ANDROID_JAR" \
  --min-sdk-version 26 --target-sdk-version 34 --version-code "$VERSION_CODE" --version-name "$VERSION_NAME"
javac -nowarn -source 8 -target 8 -cp "$ANDROID_JAR" -d "$OUT/classes" $(find "$OUT/gen" -name "*.java")

echo "== Kotlin"
.tools/kotlinc/bin/kotlinc -nowarn -cp "$ANDROID_JAR:$OUT/classes" -jvm-target 1.8 -Xlambdas=class -Xsam-conversions=class \
  -d "$OUT/classes" $(find "$SRC/java" -name '*.kt')

echo "== dex"
# берём из stdlib только kotlin/** (без META-INF/versions и module-info, которые dx не любит)
mkdir -p "$OUT/stdlib" && (cd "$OUT/stdlib" && unzip -q -o ../../.tools/kotlinc/lib/kotlin-stdlib.jar 'kotlin/*' -x 'kotlin/streams/*' 'kotlin/uuid/*' )
"$DX" --dex --min-sdk-version=26 --output="$OUT/dex/classes.dex" "$OUT/classes" "$OUT/stdlib" 2>&1 | grep -v '^$' || true

echo "== упаковка"
aapt package -f -M "$OUT/AndroidManifest.xml" -S "$SRC/res" -A "$SRC/assets" -I "$ANDROID_JAR" \
  --min-sdk-version 26 --target-sdk-version 34 --version-code "$VERSION_CODE" --version-name "$VERSION_NAME" -F "$OUT/unsigned.apk"
cp "$OUT/dex/classes.dex" "$OUT/apk/classes.dex"
(cd "$OUT/apk" && aapt add -f ../unsigned.apk classes.dex >/dev/null)
zipalign -f -p 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"

if [ ! -f "$KEYSTORE" ]; then
  echo "ВНИМАНИЕ: файла $KEYSTORE нет, создаю НОВЫЙ ключ. APK с новым ключом не установится поверх приложения, подписанного старым."
  keytool -genkeypair -keystore "$KEYSTORE" -storepass "$KS_PASS" -keypass "$KS_PASS" -alias richpost \
    -keyalg RSA -keysize 2048 -validity 36500 -dname "CN=RichPost Keyboard, O=RichPost, C=RU"
fi
apksigner sign --v4-signing-enabled false --ks "$KEYSTORE" --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" --ks-key-alias richpost \
  --out "$OUTDIR/richpost-keyboard.apk" "$OUT/aligned.apk"
apksigner verify --print-certs "$OUTDIR/richpost-keyboard.apk" | head -3

cat > "$OUTDIR/version.json" <<JSON
{"versionName": "$VERSION_NAME", "versionCode": $VERSION_CODE, "minAndroid": "8.0", "notes": "$NOTES"}
JSON
ls -la "$OUTDIR/richpost-keyboard.apk"
