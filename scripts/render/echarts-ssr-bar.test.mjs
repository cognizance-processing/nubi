// Server-side bar layout must match the live builder (chart-options.ts
// buildBar): orientation 'horizontal' swaps the axes, value on x and category
// on y, for flat, colour-by-category and grouped bars alike.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildChartOption } from './echarts-ssr.mjs'
import { PALETTE_PRESETS } from './chart-palettes.mjs'

const COL_MAP = {
  m: ['Jan', 'Feb', 'Mar', 'Jan', 'Feb', 'Mar'],
  v: [1, 2, 3, 4, 5, 6],
  g: ['A', 'A', 'A', 'B', 'B', 'B'],
}
const FLAT = { m: ['Jan', 'Feb', 'Mar'], v: [1, 2, 3] }

const bar = (colMap, { chart_type = 'bar', color, config } = {}) =>
  buildChartOption({ chart_type, encoding: { x: 'm', y: 'v', color }, config }, colMap)

test('vertical bar: category on x, value on y', () => {
  const opt = bar(FLAT)
  assert.equal(opt.xAxis.type, 'category')
  assert.deepEqual(opt.xAxis.data, ['Jan', 'Feb', 'Mar'])
  assert.equal(opt.yAxis.type, 'value')
  assert.deepEqual(opt.series[0].data, [1, 2, 3])
})

test('horizontal bar: value on x, category on y', () => {
  const opt = bar(FLAT, { config: { orientation: 'horizontal' } })
  assert.equal(opt.xAxis.type, 'value')
  assert.equal(opt.yAxis.type, 'category')
  assert.deepEqual(opt.yAxis.data, ['Jan', 'Feb', 'Mar'])
  assert.deepEqual(opt.series[0].data, [1, 2, 3])
  assert.equal(opt.grid.left, 80)
})

test('horizontal colorByPoint paints each bar from the preset', () => {
  const opt = bar(FLAT, { config: { orientation: 'horizontal', colorByPoint: true, palettePreset: 'palette14' } })
  assert.equal(opt.yAxis.type, 'category')
  assert.deepEqual(opt.series[0].data.map((d) => d.itemStyle.color), PALETTE_PRESETS.palette14.slice(0, 3))
})

test('horizontal colorByPoint: a custom palette wins over the preset', () => {
  const opt = bar(FLAT, { config: { orientation: 'horizontal', colorByPoint: true, palettePreset: 'palette14', palette: ['#111111', '#222222'] } })
  assert.deepEqual(opt.series[0].data.map((d) => d.itemStyle.color), ['#111111', '#222222', '#111111'])
})

test('grouped bar: vertical unchanged, horizontal swaps the axes', () => {
  const v = bar(COL_MAP, { color: 'g' })
  assert.equal(v.xAxis.type, 'category')
  assert.deepEqual(v.xAxis.data, ['Jan', 'Feb', 'Mar'])
  assert.deepEqual(v.series.map((s) => s.name), ['A', 'B'])

  const h = bar(COL_MAP, { color: 'g', config: { orientation: 'horizontal' } })
  assert.equal(h.xAxis.type, 'value')
  assert.equal(h.yAxis.type, 'category')
  assert.deepEqual(h.yAxis.data, ['Jan', 'Feb', 'Mar'])
  assert.deepEqual(h.series.map((s) => s.data), v.series.map((s) => s.data))
})

test('legacy hbar renders horizontal through the bar path, grouped too', () => {
  const flat = bar(FLAT, { chart_type: 'hbar' })
  assert.deepEqual(flat, bar(FLAT, { config: { orientation: 'horizontal' } }))
  const grouped = bar(COL_MAP, { chart_type: 'hbar', color: 'g' })
  assert.equal(grouped.yAxis.type, 'category')
  assert.deepEqual(grouped.series.map((s) => s.name), ['A', 'B'])
})
