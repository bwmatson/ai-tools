/**
 * Lets the mail libraries (Jakarta Mail and its Angus implementation) build
 * together: each jar ships its own META-INF/LICENSE.md, NOTICE.md and so on,
 * and Android's resource merge refuses duplicates. Keeping the first copy is
 * harmless: they are licence texts, not code the app reads.
 */
const { withAppBuildGradle } = require('expo/config-plugins')

const MARK = 'withMailPackaging'

module.exports = function withMailPackaging(config) {
  return withAppBuildGradle(config, (mod) => {
    let gradle = mod.modResults.contents
    if (gradle.includes(MARK)) return mod
    const anchor = /^(\s*)packagingOptions \{/m
    if (!anchor.test(gradle)) {
      throw new Error(`${MARK}: could not find packagingOptions in android/app/build.gradle; the Expo template changed`)
    }
    gradle = gradle.replace(
      anchor,
      `$1// ${MARK}\n$1packaging {\n$1    resources {\n$1        pickFirsts += ['META-INF/LICENSE*', 'META-INF/NOTICE*', 'META-INF/DEPENDENCIES']\n$1    }\n$1}\n$1packagingOptions {`,
    )
    mod.modResults.contents = gradle
    return mod
  })
}
