#!/usr/bin/env bash
# Builds photo-booth's APK inside the Android toolchain image
# (android-build/Dockerfile), so the host needs only Docker.
#
#   build-apk.sh [release] [--mirror]   signed with the key named in ai-tools/.env
#                                       -> dist/photo-booth-<version>-<versionCode>.apk
#   build-apk.sh release --emulator     x86_64 only, for the Android emulator on this machine
#                                       -> dist/photo-booth-emulator-<version>-<versionCode>.apk
#   build-apk.sh debug [--mirror]       dev client (loads its JS from Metro, `poe photo-booth`, port 7720)
#                                       -> dist/photo-booth-dev-<version>-<versionCode>.apk
#
# CPU types: 64-bit ARM (arm64-v8a) by default, which the S24 needs and which
# halves the C++ compiling. --mirror adds 32-bit ARM (armeabi-v7a) for the
# mirror's board, which may run 32-bit Android: use it for the build that goes
# on the mirror. PHOTO_BOOTH_ABIS overrides both.
#
# Gradle's build cache lives in the ai-tools-android-gradle volume, so modules
# that didn't change aren't recompiled even though prebuild regenerates android/.
# `expo prebuild --clean` regenerates android/ every time: app.json and
# plugins/ are the source, android/ is never edited by hand.
set -euo pipefail

variant=release
abis=arm64-v8a
for arg in "$@"; do
    case "$arg" in
    release | debug) variant=$arg ;;
    --mirror) abis=arm64-v8a,armeabi-v7a ;;
    --emulator) abis=x86_64 ;;
    *)
        echo "usage: $0 [release|debug] [--mirror|--emulator]" >&2
        exit 2
        ;;
    esac
done
abis=${PHOTO_BOOTH_ABIS:-$abis}
case "$variant" in
release) task=assembleRelease prefix=photo-booth ;;
debug) task=assembleDebug prefix=photo-booth-dev ;;
esac

app=$(cd "$(dirname "$0")/.." && pwd) # photo-booth/
root=$(cd "$app/.." && pwd)           # ai-tools/
image=ai-tools-android-build

env_value() { grep -E "^$1=" "$root/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true; }

[ -d "$app/node_modules" ] || (cd "$app" && npm ci)

echo "Building the toolchain image (cached after the first time)..."
docker build -q --build-arg UID="$(id -u)" --build-arg GID="$(id -g)" -t "$image" "$app/android-build" >/dev/null

run_args=(--rm -v "$root:/work" -v ai-tools-android-gradle:/home/builder/.gradle -w /work/photo-booth)
envfile=$(mktemp)
chmod 600 "$envfile"
trap 'rm -f "$envfile"' EXIT
if [ "$variant" = release ]; then
    keystore=$(env_value PHOTO_BOOTH_KEYSTORE)
    if [ -z "$keystore" ] || [ ! -f "$keystore" ]; then
        echo "No release key. Run photo-booth/scripts/make-keystore.sh once (it records PHOTO_BOOTH_KEYSTORE in .env)." >&2
        exit 1
    fi
    # Passwords go through an env file, not the command line (which `ps` shows).
    {
        echo "PHOTO_BOOTH_KEYSTORE=/keystore/release.jks"
        for name in PHOTO_BOOTH_KEYSTORE_PASSWORD PHOTO_BOOTH_KEY_ALIAS PHOTO_BOOTH_KEY_PASSWORD; do
            echo "$name=$(env_value "$name")"
        done
    } >"$envfile"
    run_args+=(-v "$keystore:/keystore/release.jks:ro")
fi
run_args+=(--env-file "$envfile")

echo "Building $variant for $abis..."
docker run "${run_args[@]}" "$image" bash -euo pipefail -c "
    # Gradle settings for every build, in the cache volume (they outrank
    # android/gradle.properties, which prebuild regenerates): reuse compiled
    # modules across builds, and enough memory that the build doesn't stall.
    printf '%s\\n' \\
        'org.gradle.caching=true' \\
        'org.gradle.parallel=true' \\
        'org.gradle.jvmargs=-Xmx4g -XX:MaxMetaspaceSize=1g -XX:+HeapDumpOnOutOfMemoryError' \\
        >\"\$GRADLE_USER_HOME/gradle.properties\"
    npx expo prebuild --platform android --clean --no-install
    cd android
    ./gradlew --no-daemon --console=plain $task -PreactNativeArchitectures=$abis
"

version=$(node -p "require('$app/app.json').expo.version")
code=$(node -p "require('$app/app.json').expo.android.versionCode")
out="$app/android/app/build/outputs/apk/$variant/app-$variant.apk"
mkdir -p "$app/dist"
[ "$abis" = x86_64 ] && prefix=$prefix-emulator
dest="$app/dist/$prefix-$version-$code.apk"
cp "$out" "$dest"
echo "Built $dest"
