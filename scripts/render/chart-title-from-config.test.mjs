// The chart title option shared by the live builder and the SSR export, and
// the title block height the map colour-scale clearance is measured from.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { buildChartTitleOption, chartTitleBlockHeight } from './chart-title-from-config.mjs'
import { buildChartOption } from './echarts-ssr.mjs'
import { mapVisualMapTopInset, MAP_SCALE_EDGE_INSET } from './map-title-clearance.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const colors = { titleColor: '#111111', subtitleColor: '#777777' }

test('no title and no subtitle → no title option', () => {
  for (const cfg of [undefined, null, {}, { title: '' }, { title: null, subtitle: '' }]) {
    assert.equal(buildChartTitleOption(cfg, colors), undefined, JSON.stringify(cfg))
  }
})

test('string title gets the house layout and theme colours', () => {
  assert.deepEqual(buildChartTitleOption({ title: 'Sales' }, colors), {
    text: 'Sales', subtext: '', left: 4, top: 2,
    textStyle: { color: '#111111', fontSize: 13, fontWeight: 600 },
    subtextStyle: { color: '#777777', fontSize: 11 },
  })
})

test('string title + config.subtitle; subtitle alone', () => {
  const both = buildChartTitleOption({ title: 'Sales', subtitle: 'By province' }, colors)
  assert.equal(both.text, 'Sales')
  assert.equal(both.subtext, 'By province')
  const subOnly = buildChartTitleOption({ subtitle: 'By province' }, colors)
  assert.equal(subOnly.text, '')
  assert.equal(subOnly.subtext, 'By province')
})

test('object title keeps its own font size, layout and subtext; only missing colours are filled', () => {
  const cfg = {
    title: {
      text: 'Sales', subtext: 'By province', left: 'center', top: 12, padding: 8, itemGap: 4,
      textStyle: { fontSize: 20, color: '#ff0000' }, subtextStyle: { fontSize: 14 },
    },
    subtitle: 'ignored for an object title',
  }
  const t = buildChartTitleOption(cfg, colors)
  assert.equal(t.text, 'Sales')
  assert.equal(t.subtext, 'By province')
  assert.equal(t.left, 'center')
  assert.equal(t.top, 12)
  assert.equal(t.padding, 8)
  assert.equal(t.itemGap, 4)
  assert.deepEqual(t.textStyle, { fontSize: 20, color: '#ff0000' })
  assert.deepEqual(t.subtextStyle, { fontSize: 14, color: '#777777' })
  // The author's object is not mutated.
  assert.equal(cfg.title.subtextStyle.color, undefined)
})

test('object title without styles gets colour-only styles; no colours given → untouched', () => {
  const t = buildChartTitleOption({ title: { text: 'Sales' } }, colors)
  assert.deepEqual(t, { text: 'Sales', textStyle: { color: '#111111' }, subtextStyle: { color: '#777777' } })
  assert.deepEqual(buildChartTitleOption({ title: { text: 'Sales' } }), { text: 'Sales' })
})

test('hidden object title is passed through and has no height', () => {
  const t = buildChartTitleOption({ title: { text: 'Sales', show: false } }, colors)
  assert.equal(t.show, false)
  assert.equal(chartTitleBlockHeight(t), 0)
})

test('block height follows the built option: object titles use ECharts defaults for unset fields', () => {
  // ECharts draws an unstyled object title at 18px from top 0; the house
  // string title is 13px from top 2. Both are measured from what is drawn.
  const house = chartTitleBlockHeight(buildChartTitleOption({ title: 'Sales' }))
  const echartsDefault = chartTitleBlockHeight(buildChartTitleOption({ title: { text: 'Sales' } }))
  assert.ok(echartsDefault > house, `${echartsDefault} > ${house}`)
  const big = chartTitleBlockHeight(buildChartTitleOption({ title: { text: 'Sales', textStyle: { fontSize: 32 } } }))
  assert.ok(big > echartsDefault)
})

// The export path end to end: the SSR script draws the title it is given.
function renderSvgs(widgets) {
  const res = spawnSync(process.execPath, [join(HERE, 'echarts-ssr.mjs')], {
    input: JSON.stringify({ widgets }), encoding: 'utf8',
  })
  assert.equal(res.status, 0, res.stderr)
  return Object.fromEntries(JSON.parse(res.stdout).widgets.map((w) => [w.id, w.svg || '']))
}
const titleText = (svg, text) => svg.match(new RegExp(`<text[^>]*>${text}</text>`))?.[0] || ''

test('SSR export draws the title the live builder builds, custom font size included', () => {
  const map = (id, config) => ({
    id, type: 'chart', chart_type: 'map', encoding: { name: 'p', value: 'v' },
    config: { map: 'south-africa', legend: { position: 'top-left' }, ...config },
    columns: ['p', 'v'], rows: [['Gauteng', 10], ['Western Cape', 4]],
  })
  const svgs = renderSvgs([
    map('house', { title: 'HouseTitle', subtitle: 'HouseSub' }),
    map('big', { title: { text: 'BigTitle', textStyle: { fontSize: 28 } } }),
  ])
  // House string title: 13px title over an 11px subtitle, as on the canvas.
  assert.match(titleText(svgs.house, 'HouseTitle'), /font-size:13px/)
  assert.match(titleText(svgs.house, 'HouseSub'), /font-size:11px/)
  // Object title: its own font size, not the house 13px.
  assert.match(titleText(svgs.big, 'BigTitle'), /font-size:28px/)

  // And the colour scale clears that bigger title by more than the house one.
  const cols = { p: ['Gauteng', 'Western Cape'], v: [10, 4] }
  const big = { title: { text: 'BigTitle', textStyle: { fontSize: 28 } }, legend: { position: 'top-left' } }
  const opt = buildChartOption({ chart_type: 'map', encoding: { name: 'p', value: 'v' }, config: { map: 'south-africa', ...big } }, cols)
  assert.equal(opt.visualMap.top, mapVisualMapTopInset(big))
  assert.ok(opt.visualMap.top > mapVisualMapTopInset({ title: 'Sales' }))
  assert.ok(mapVisualMapTopInset({ title: 'Sales' }) > MAP_SCALE_EDGE_INSET)
})
