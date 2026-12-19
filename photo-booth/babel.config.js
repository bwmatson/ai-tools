// NativeWind compiles className into styles; babel-preset-expo adds the
// worklets plugin reanimated needs.
module.exports = function (api) {
  api.cache(true)
  return {
    presets: [['babel-preset-expo', { jsxImportSource: 'nativewind' }], 'nativewind/babel'],
  }
}
