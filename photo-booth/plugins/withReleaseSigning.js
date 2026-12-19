/**
 * Signs release builds with photo-booth's own key instead of the debug one.
 *
 * `expo prebuild` regenerates android/ on every build, so the signing config
 * is applied here rather than edited by hand. The key comes from environment
 * variables, which scripts/build-apk.sh sets from ai-tools/.env; nothing
 * secret is written into android/:
 *
 *   PHOTO_BOOTH_KEYSTORE            path to the .jks (inside the build container)
 *   PHOTO_BOOTH_KEYSTORE_PASSWORD
 *   PHOTO_BOOTH_KEY_ALIAS
 *   PHOTO_BOOTH_KEY_PASSWORD
 *
 * Every update must be signed with the same key, or Android refuses to install
 * it over the previous version.
 */
const { withAppBuildGradle } = require('expo/config-plugins')

const RELEASE_CONFIG = `        release {
            if (System.getenv('PHOTO_BOOTH_KEYSTORE')) {
                storeFile file(System.getenv('PHOTO_BOOTH_KEYSTORE'))
                storePassword System.getenv('PHOTO_BOOTH_KEYSTORE_PASSWORD')
                keyAlias System.getenv('PHOTO_BOOTH_KEY_ALIAS')
                keyPassword System.getenv('PHOTO_BOOTH_KEY_PASSWORD')
            }
        }
`

function replaceOnce(source, pattern, replacement, what) {
  if (!pattern.test(source)) {
    throw new Error(`withReleaseSigning: could not find ${what} in android/app/build.gradle; the Expo template changed`)
  }
  return source.replace(pattern, replacement)
}

module.exports = function withReleaseSigning(config) {
  return withAppBuildGradle(config, (mod) => {
    let gradle = mod.modResults.contents
    if (gradle.includes("System.getenv('PHOTO_BOOTH_KEYSTORE')")) return mod
    // Add a `release` signing config after the debug one.
    gradle = replaceOnce(
      gradle,
      /(signingConfigs \{\n\s*debug \{[^}]*\}\n)/,
      `$1${RELEASE_CONFIG}`,
      'the debug signing config',
    )
    // The release build type uses it when a key is given (the build script requires one).
    gradle = replaceOnce(
      gradle,
      /(release \{\n(?:\s*\/\/.*\n)*\s*)signingConfig signingConfigs\.debug/,
      "$1signingConfig System.getenv('PHOTO_BOOTH_KEYSTORE') ? signingConfigs.release : signingConfigs.debug",
      'the release build type',
    )
    mod.modResults.contents = gradle
    return mod
  })
}
