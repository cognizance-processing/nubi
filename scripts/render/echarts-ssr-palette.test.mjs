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
