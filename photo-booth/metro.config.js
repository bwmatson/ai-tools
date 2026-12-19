const path = require('node:path')
const { getDefaultConfig } = require('expo/metro-config')
const { withNativeWind } = require('nativewind/metro')

const config = getDefaultConfig(__dirname)
// photo-core is a `file:` dependency (a symlink to ../packages/photo-core):
// Metro must watch it to bundle and hot-reload its source.
config.watchFolders = [path.resolve(__dirname, '../packages/photo-core')]

module.exports = withNativeWind(config, { input: './global.css' })
