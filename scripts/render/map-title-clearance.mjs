// How far down a map's colour scale (visualMap) must start, when it sits in a
// top corner, to clear the chart title and subtitle. Shared by the live chart
// builder (embed/widgets/chart-options.ts) and the server-side renderer
// (echarts-ssr.mjs) so the scale lands in the same place in the SPA, embeds
// and PDF/thumbnail exports. Plain JS: the SSR script runs under bare `node`.
//
// The title is measured from the very option both renderers draw it with
// (buildChartTitleOption in chart-title-from-config.mjs), so a custom font
// size, padding, gap or `top` moves the scale exactly as far as it moves the
// title. No DOM measurement: heights come from font sizes, which is what
// ECharts lays the title out from.

import { buildChartTitleOption, chartTitleBlockHeight } from './chart-title-from-config.mjs'

const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v)

/** Gap between the bottom of the title block and the scale; also the inset with no title. */
export const MAP_SCALE_EDGE_INSET = 8

/**
 * Pixels from the top of the chart to the bottom of its title block, or 0 when
 * the chart has no title or subtitle (or the title is hidden / not anchored by
 * a pixel `top`, e.g. `top: 'bottom'`).
 */
export function mapTitleBlockHeight(config) {
  return chartTitleBlockHeight(buildChartTitleOption(config))
}

/** `top` for a colour scale in a top corner: below the title block, or the plain edge inset. */
export function mapVisualMapTopInset(config) {
  return MAP_SCALE_EDGE_INSET + mapTitleBlockHeight(config)
}

/**
 * Where a map's colour scale (its visualMap) sits. A choropleth has no series
 * legend, so `config.legend` places this scale instead: `false` hides it
 * (handled by the caller, which sets `show`), and `{ position }` picks one of
 * the four corners the editor offers. Every corner is a vertical scale. Unset,
 * `true`, 'bottom-left' or any other value (including the old edge positions
 * 'top' / 'bottom' / 'left' / 'right') is bottom-left. The top corners start
 * below the chart title (mapVisualMapTopInset); the bottom ones sit on the
 * plain edge inset.
 */
export function mapVisualMapLayout(config) {
  const cfg = isObj(config) ? config : {}
  const pos = isObj(cfg.legend) ? cfg.legend.position : undefined
  const edge = MAP_SCALE_EDGE_INSET
  switch (pos) {
    case 'top-left': return { orient: 'vertical', left: edge, top: mapVisualMapTopInset(cfg) }
    case 'top-right': return { orient: 'vertical', right: edge, top: mapVisualMapTopInset(cfg) }
    case 'bottom-right': return { orient: 'vertical', right: edge, bottom: edge }
    default: return { orient: 'vertical', left: edge, bottom: edge }
  }
}
