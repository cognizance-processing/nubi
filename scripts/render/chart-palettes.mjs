// Named chart palette presets (`config.palettePreset`), shared by the live
// chart builder (embed/widgets/chart-options.ts) and the server-side renderer
// (echarts-ssr.mjs) so a preset paints the same colours in the SPA, embeds and
// PDF/thumbnail exports. Plain JS: the SSR script runs under bare `node`.
//
// Resolution order (both renderers): a non-empty `config.palette` array wins,
// then a known `config.palettePreset`, then the app theme palette.

export const PALETTE_PRESETS = Object.freeze({
  palette1: ['#ff6384', '#ff9f40', '#ffcd56', '#4bc0c0', '#36a2eb', '#9966ff', '#c9cbcf', '#e3dfff', '#fffbff', '#7d451b'],
  palette2: ['#d4afb9', '#d1cfe2', '#9cadce', '#7ec4cf', '#52b2cf', '#87a878', '#cd886e', '#a4c08d', '#bc8fd1', '#d9ad86'],
  palette3: ['#f2bc53', '#4b4b4b', '#f45c5c', '#e1d5c6', '#8c9494', '#fdd792', '#878787', '#ff9b9b', '#f0e0d3', '#b3bbbb'],
  palette4: ['#3f51b5', '#2196f3', '#4caf50', '#ffc107', '#ff5722', '#9c27b0', '#ff9800', '#e91e63', '#009688', '#ffeb3b'],
  palette5: ['#007bff', '#ffc107', '#9c27b0', '#00a885', '#ff5722', '#2196f3', '#c84336', '#3f51b5', '#8bc34a', '#ff9800'],
  palette6: ['#809bce', '#95b8d1', '#b8e0d2', '#d6eadf', '#eac4d5', '#aecddb', '#8acfcf', '#d3d79b', '#c3a9db', '#b3d7bd'],
  palette7: ['#79addc', '#ffc09f', '#ffee93', '#fcf5c7', '#adf7b6', '#bedbff', '#ffd699', '#fff993', '#dbe39e', '#baffcc'],
  palette8: ['#008ffb', '#00e396', '#feb019', '#ff4560', '#775dd0', '#aaffa9', '#ffb899', '#89dbff', '#fd79a8', '#abe637'],
  palette9: ['#a300d6', '#7d02eb', '#5653fe', '#2983ff', '#00b1f2', '#db00ff', '#b166ff', '#8968ff', '#249dff', '#05f3fc'],
  palette10: ['#9086a6', '#e0c1d2', '#eff0ed', '#9dd4c9', '#75a3ba', '#ca9fd6', '#b5d3e8', '#f2c3a6', '#bae8dd', '#8cb5a5'],
  palette11: ['#20b9cd', '#6ebbfd', '#404041', '#faf233', '#79d5e1', '#a8d6fe', '#8c8c8d', '#fcf785', '#a6e3eb', '#666667'],
  palette12: ['#4dc7d7', '#8bc9fd', '#b3b3b3', '#666667', '#79d5e1', '#c5e4fe', '#fdfaad', '#a6e3eb', '#fcf785', '#666667'],
  palette13: ['#20b9cd', '#4dc7d7', '#79d5e1', '#a6e3eb'],
  palette14: ['#6ebbfd', '#8bc9fd', '#a8d6fe', '#c5e4fe'],
  palette15: ['#20b9cd', '#4dc7d7', '#79d5e1', '#a6e3eb', '#6ebbfd', '#8bc9fd', '#a8d6fe', '#c5e4fe'],
  palette16: ['#faf233', '#fbf55c', '#fcf785', '#fdfaad', '#666667', '#8c8c8d', '#b3b3b3'],
})

/** Inspector options, in display order. */
export const PALETTE_PRESET_OPTIONS = Object.freeze(
  Object.keys(PALETTE_PRESETS).map((value) => ({
    value, label: `Palette ${value.slice('palette'.length)}`,
  })),
)

/**
 * Chart types that ignore `palettePreset` (and get no Theme palette dropdown):
 * their colours carry meaning or have their own settings, so a series palette
 * would only partly apply. Waterfall / candlestick: up/down = gain/loss.
 * Gauge: arc colour settings + the needle's theme bands. Heatmap: a value
 * ramp. Map: a two-stop low/high choropleth.
 */
export const PRESET_EXCLUDED_CHART_TYPES = Object.freeze(['waterfall', 'candlestick', 'gauge', 'heatmap', 'map'])

/**
 * The config a renderer should build `chartType` from: a shallow copy without
 * `palettePreset` for excluded types, else `config` itself. Never mutates the
 * caller's object (it is usually `widget.config`).
 */
export function presetConfigFor(chartType, config) {
  if (!config || !PRESET_EXCLUDED_CHART_TYPES.includes(chartType) || !('palettePreset' in config)) return config
  const { palettePreset: _ignored, ...rest } = config
  return rest
}

/** The preset colours a config asks for, or null (unset, 'app', unknown id). */
export function presetPalette(config) {
  const id = config && config.palettePreset
  if (typeof id !== 'string' || !Object.prototype.hasOwnProperty.call(PALETTE_PRESETS, id)) return null
  return PALETTE_PRESETS[id].slice()
}
