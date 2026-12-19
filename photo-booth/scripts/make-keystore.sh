#!/usr/bin/env bash
# Creates photo-booth's release signing key, once. Every APK update must be
# signed with this same key or Android won't install it over the old version
# (and uninstalling first would delete the app's data, queued emails included).
# BACK IT UP: the keystore file and the PHOTO_BOOTH_* lines this adds to .env.
#
# The keystore goes outside the repo (default ~/.config/ai-tools/photo-booth-release.jks);
# its path and passwords go in ai-tools/.env (gitignored), where build-apk.sh reads them.
set -euo pipefail

app=$(cd "$(dirname "$0")/.." && pwd)
root=$(cd "$app/.." && pwd)
keystore=${1:-$HOME/.config/ai-tools/photo-booth-release.jks}
image=ai-tools-android-build

if grep -qE '^PHOTO_BOOTH_KEYSTORE=' "$root/.env" 2>/dev/null; then
    echo "ai-tools/.env already names a photo-booth key; not making another." >&2
    exit 1
fi
if [ -e "$keystore" ]; then
    echo "$keystore already exists; not overwriting it." >&2
    exit 1
fi

mkdir -p "$(dirname "$keystore")"
password=$(head -c 24 /dev/urandom | base64 | tr -d '/+=')
docker build -q --build-arg UID="$(id -u)" --build-arg GID="$(id -g)" -t "$image" "$app/android-build" >/dev/null
# PKCS12 keystores use one password for the store and the key. It reaches
# keytool through an env file, never the command line.
envfile=$(mktemp)
chmod 600 "$envfile"
trap 'rm -f "$envfile"' EXIT
echo "KS_PASS=$password" >"$envfile"
docker run --rm --env-file "$envfile" -v "$(dirname "$keystore"):/out" "$image" \
    keytool -genkeypair -storetype PKCS12 -keystore "/out/$(basename "$keystore")" \
    -storepass:env KS_PASS -keypass:env KS_PASS \
    -alias photo-booth -keyalg RSA -keysize 4096 -validity 36500 -dname "CN=photo-booth"
chmod 600 "$keystore"

{
    echo ""
    echo "# photo-booth release signing (photo-booth/scripts/make-keystore.sh). Back these up with the keystore."
    echo "PHOTO_BOOTH_KEYSTORE=$keystore"
    echo "PHOTO_BOOTH_KEYSTORE_PASSWORD=$password"
    echo "PHOTO_BOOTH_KEY_ALIAS=photo-booth"
    echo "PHOTO_BOOTH_KEY_PASSWORD=$password"
} >>"$root/.env"
echo "Created $keystore and recorded it in ai-tools/.env. Back up both."
