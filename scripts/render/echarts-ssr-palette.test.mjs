// SSR palette presets beyond bar, and the CLI entry guard (isMain) when the
// script is invoked through a symlinked / junctioned directory.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, rmSync, symlinkSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { buildChartOption } from './echarts-ssr.mjs'
import { PALETTE_PRESETS } from './chart-palettes.mjs'
import { MAP_SCALE_EDGE_INSET, mapTitleBlockHeight } from './map-title-clearance.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const P16 = PALETTE_PRESETS.palette16
const COLS = { m: ['a', 'b', 'c'], v: [1, 2, 3] }
const build = (chart_type, config, encoding = { x: 'm', y: 'v' }) =>
  buildChartOption({ chart_type, encoding, config }, COLS)

test('palettePreset paints pie, line and bar (matches the live builder)', () => {
  for (const type of ['pie', 'line', 'bar']) assert.deepEqual(build(type, { palettePreset: 'palette16' }).color, P16, type)
})

test('palettePreset is ignored on gauge, heatmap and waterfall exports', () => {
  const json = (o) => JSON.stringify(o)
  const cases = [
    ['gauge', {}, { y: 'v' }],
    ['gauge', { gaugeStyle: 'ring' }, { y: 'v' }],
    ['heatmap', {}, { x: 'm', y: 'm', value: 'v' }],
    ['heatmap', { heatColorBy: 'x' }, { x: 'm', y: 'm', value: 'v' }],
    ['waterfall', {}, { x: 'm', y: 'v' }],
  ]
  for (const [type, extra, enc] of cases) {
    const config = { ...extra, palettePreset: 'palette16' }
    const withPreset = build(type, config, enc)
    assert.equal(json(withPreset), json(build(type, extra, enc)), type)
    assert.ok(!json(withPreset).includes(P16[0]), type)
    assert.equal(config.palettePreset, 'palette16', `${type}: caller config untouched`)
  }
})

test('main() runs when invoked through a symlinked directory', (t) => {
  const tmp = mkdtempSync(join(tmpdir(), 'nubi-ssr-'))
  const link = join(tmp, 'render')
  try {
    // 'junction' needs no admin rights on Windows; ignored elsewhere (dir link).
    symlinkSync(HERE, link, 'junction')
  } catch (err) {
    rmSync(tmp, { recursive: true, force: true })
    t.skip(`cannot create a directory link here: ${err.code || err.message}`)
    return
  }
  try {
    const res = spawnSync(process.execPath, [join(link, 'echarts-ssr.mjs')], {
      input: JSON.stringify({ widgets: [] }), encoding: 'utf8',
    })
    assert.equal(res.status, 0, res.stderr)
    assert.deepEqual(JSON.parse(res.stdout), { widgets: [] })
  } finally {
    rmSync(tmp, { recursive: true, force: true })
  }
})

test('boxplot export: palette[0] border with a 25% tint fill (matches the live builder)', () => {
  const COLS_BOX = { m: ['a', 'a'], v: [1, 3] }
  const style = (config) => buildChartOption({ chart_type: 'boxplot', encoding: { x: 'm', y: 'v' }, config }, COLS_BOX).series[0].itemStyle
  assert.deepEqual(style({ palettePreset: 'palette16' }), { color: 'rgba(250,242,51,0.25)', borderColor: '#faf233' })
  assert.deepEqual(style({ palette: ['url(x)'], palettePreset: 'palette16' }), { color: 'rgba(250,242,51,0.25)', borderColor: '#faf233' })
})

// Map colour scale: same show + position rules as embed/widgets/chart-options.ts.
test('map export: Legend drives the colour scale show + position (matches the live builder)', () => {
  const cols = { p: ['Gauteng', 'Western Cape'], v: [10, 4] }
  const vmOf = (config) =>
    buildChartOption({ chart_type: 'map', encoding: { name: 'p', value: 'v' }, config: { map: 'south-africa', ...config } }, cols).visualMap

  for (const cfg of [{}, { legend: true }]) {
    const vm = vmOf(cfg)
    assert.equal(vm.show, true, JSON.stringify(cfg))
    assert.equal(vm.left, 8)
    assert.equal(vm.bottom, 8)
  }
  // Old edge positions (and anything unknown) fall back to bottom-left.
  for (const position of ['top', 'bottom', 'left', 'right']) {
    assert.deepEqual(vmOf({ legend: { position } }), vmOf({}), position)
  }
  // Corners (what the editor offers), vertical, two sides set.
  const br = vmOf({ legend: { position: 'bottom-right' } })
  assert.equal(br.show, true)
  assert.equal(br.orient, 'vertical')
  assert.equal(br.right, 8)
  assert.equal(br.bottom, 8)
  assert.equal(br.left, undefined)
  assert.equal(br.top, undefined)
  const tl = vmOf({ legend: { position: 'top-left' } })
  assert.equal(tl.orient, 'vertical')
  assert.equal(tl.left, 8)
  assert.equal(tl.top, MAP_SCALE_EDGE_INSET)
  assert.equal(tl.right, undefined)
  assert.equal(tl.bottom, undefined)
  const tr = vmOf({ legend: { position: 'top-right' } })
  assert.equal(tr.right, 8)
  assert.equal(tr.top, MAP_SCALE_EDGE_INSET)
  assert.deepEqual(vmOf({ legend: { position: 'bottom-left' } }), vmOf({}))
  // Top corners clear the title block via the helper the live builder uses.
  for (const extra of [{ title: 'Sales' }, { title: 'Sales', subtitle: 'By province' }, { title: { text: 'Sales', textStyle: { fontSize: 28 } } }]) {
    for (const position of ['top-left', 'top-right']) {
      const cfg = { ...extra, legend: { position } }
      assert.equal(vmOf(cfg).top, MAP_SCALE_EDGE_INSET + mapTitleBlockHeight(cfg), JSON.stringify(cfg))
      assert.ok(vmOf(cfg).top > MAP_SCALE_EDGE_INSET)
    }
  }
  assert.equal(vmOf({ title: 'Sales', legend: { position: 'bottom-right' } }).top, undefined)
  const hidden = vmOf({ legend: false })
  assert.equal(hidden.show, false)
  assert.equal(hidden.inRange.color.length, 2)
})
