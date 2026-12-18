// How a chart's `config.title` / `config.subtitle` become an ECharts `title`
// option, and how tall that title block is. The single source for both: the
// live builder (titleConfig in embed/widgets/chart-options.ts) and the server
// renderer (renderChart in echarts-ssr.mjs) draw the title from
// buildChartTitleOption, and the map colour-scale clearance
// (map-title-clearance.mjs) measures the same built option with
// chartTitleBlockHeight, so the export, the canvas and the inset never drift.
// Plain JS: the SSR script runs under bare `node`.
//
//   - string `config.title` (and/or a string `config.subtitle`): the house
//     layout, left 4 / top 2, a 13px semibold title over an 11px subtitle.
//   - object `config.title`: ECharts title options, kept as written: its own
//     text, subtext, layout and font sizes. Only colours it does not set are
//     filled from the theme. `config.subtitle` is not merged into it; an
//     object title carries its subtitle as `subtext`.

const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v)

/**
 * The ECharts `title` option for a chart, or undefined when it has none.
 * `titleColor` / `subtitleColor` are the theme's title and muted text colours.
 */
export function buildChartTitleOption(config, { titleColor = undefined, subtitleColor = undefined } = {}) {
  const cfg = isObj(config) ? config : {}
  const title = cfg.title
  const subtext = cfg.subtitle
  if (!title && !subtext) return undefined
  if (typeof title === 'string' || title == null) {
    // Left-aligned by default: matches how analytics products anchor a card's
    // title to its reading edge.
    return {
      text: title || '',
      subtext: subtext || '',
      left: 4,
      top: 2,
      textStyle: { color: titleColor, fontSize: 13, fontWeight: 600 },
      subtextStyle: { color: subtitleColor, fontSize: 11 },
    }
  }
  if (!isObj(title)) return title
  // Object form: the author's options win; a colour is only filled in where
  // they left it unset, so an object title stays readable on a dark tile.
  const withColor = (style, color) => {
    const s = isObj(style) ? style : {}
    return color !== undefined && s.color === undefined ? { ...s, color } : style
  }
  const out = { ...title }
  const textStyle = withColor(title.textStyle, titleColor)
  const subtextStyle = withColor(title.subtextStyle, subtitleColor)
  if (textStyle !== undefined) out.textStyle = textStyle
  if (subtextStyle !== undefined) out.subtextStyle = subtextStyle
  return out
}

// ECharts' own title defaults (TitleModel.defaultOption): what an object title
// that leaves a field unset is drawn with.
const ECHARTS_TITLE_DEFAULTS = { top: 0, padding: 5, itemGap: 10, fontSize: 18, subFontSize: 12 }
// A text line is taller than its font size; 1.2 is the usual "normal" line
// height and covers descenders.
const LINE_HEIGHT_RATIO = 1.2

const num = (v, fallback) => {
  const n = typeof v === 'string' && v.trim() !== '' ? Number(v) : v
  return typeof n === 'number' && Number.isFinite(n) ? n : fallback
}

/** Lines of text (ECharts honours "\n"); 0 when empty. */
function lineCount(text) {
  if (text == null || text === '') return 0
  return String(text).split('\n').length
}

/** Height of `lines` lines in a text style: explicit lineHeight, else fontSize × 1.2. */
function textHeight(lines, style, defaultFontSize) {
  if (!lines) return 0
  const s = isObj(style) ? style : {}
  const fontSize = num(s.fontSize, defaultFontSize)
  return lines * num(s.lineHeight, Math.ceil(fontSize * LINE_HEIGHT_RATIO))
}

/** ECharts padding (number | [v, h] | [t, r, b, l]) → [top, bottom]. */
function verticalPadding(padding) {
  const d = ECHARTS_TITLE_DEFAULTS.padding
  if (Array.isArray(padding)) {
    if (padding.length === 2) { const v = num(padding[0], d); return [v, v] }
    if (padding.length === 4) return [num(padding[0], d), num(padding[2], d)]
  }
  const p = num(padding, d)
  return [p, p]
}

/**
 * Pixels from the top of the chart to the bottom of a built title option
 * (buildChartTitleOption), from its font sizes, line heights, padding and
 * gap. 0 when there is no title, it is hidden or empty, or it is not pinned by
 * a pixel `top` (a keyword such as 'bottom' or a percentage puts it elsewhere).
 */
export function chartTitleBlockHeight(titleOption) {
  if (!isObj(titleOption) || titleOption.show === false) return 0
  const titleLines = lineCount(typeof titleOption.text === 'string' ? titleOption.text : '')
  const subLines = lineCount(typeof titleOption.subtext === 'string' ? titleOption.subtext : '')
  if (!titleLines && !subLines) return 0

  let top = ECHARTS_TITLE_DEFAULTS.top
  if (titleOption.top !== undefined && titleOption.top !== 'top') {
    top = num(titleOption.top, NaN)
    if (!Number.isFinite(top)) return 0
  }
  const [padTop, padBottom] = verticalPadding(titleOption.padding)
  const gap = titleLines && subLines ? num(titleOption.itemGap, ECHARTS_TITLE_DEFAULTS.itemGap) : 0
  return top + padTop
    + textHeight(titleLines, titleOption.textStyle, ECHARTS_TITLE_DEFAULTS.fontSize)
    + gap
    + textHeight(subLines, titleOption.subtextStyle, ECHARTS_TITLE_DEFAULTS.subFontSize)
    + padBottom
}
