// Palette presets are shared by the SPA/embed builder and the SSR renderer.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { PALETTE_PRESETS, PALETTE_PRESET_OPTIONS, PRESET_EXCLUDED_CHART_TYPES, presetConfigFor, presetPalette } from './chart-palettes.mjs'
import { safeColor } from './colors.mjs'

test('sixteen presets, every entry a plain hex colour', () => {
  assert.equal(Object.keys(PALETTE_PRESETS).length, 16)
  for (const [id, colors] of Object.entries(PALETTE_PRESETS)) {
    assert.ok(colors.length > 0, id)
    for (const c of colors) assert.equal(safeColor(c), c, `${id} ${c}`)
  }
})

test('no preset repeats a colour', () => {
  for (const [id, colors] of Object.entries(PALETTE_PRESETS)) {
    assert.equal(new Set(colors.map((c) => c.toLowerCase())).size, colors.length, id)
  }
})

test('labels are Palette 1 to Palette 16', () => {
  assert.equal(PALETTE_PRESET_OPTIONS.length, 16)
  assert.deepEqual(PALETTE_PRESET_OPTIONS[0], { value: 'palette1', label: 'Palette 1' })
  assert.deepEqual(PALETTE_PRESET_OPTIONS[9], { value: 'palette10', label: 'Palette 10' })
  assert.deepEqual(PALETTE_PRESET_OPTIONS[10], { value: 'palette11', label: 'Palette 11' })
  assert.deepEqual(PALETTE_PRESET_OPTIONS[15], { value: 'palette16', label: 'Palette 16' })
})

test('presetPalette returns a copy for known ids and null otherwise', () => {
  const p = presetPalette({ palettePreset: 'palette13' })
  assert.deepEqual(p, ['#20b9cd', '#4dc7d7', '#79d5e1', '#a6e3eb'])
  p.push('#000000')
  assert.equal(PALETTE_PRESETS.palette13.length, 4)
  for (const cfg of [undefined, null, {}, { palettePreset: 'app' }, { palettePreset: 'toString' }, { palettePreset: 3 }]) {
    assert.equal(presetPalette(cfg), null)
  }
})

test('presetConfigFor strips palettePreset on a copy for excluded types only', () => {
  assert.deepEqual([...PRESET_EXCLUDED_CHART_TYPES].sort(), ['candlestick', 'gauge', 'heatmap', 'map', 'waterfall'])
  const config = { palettePreset: 'palette13', palette: ['#111111'], gaugeStyle: 'ring' }
  const out = presetConfigFor('gauge', config)
  assert.deepEqual(out, { palette: ['#111111'], gaugeStyle: 'ring' })
  assert.notEqual(out, config)
  assert.equal(config.palettePreset, 'palette13')
  assert.equal(presetConfigFor('pie', config), config)
  const plain = { gaugeStyle: 'ring' }
  assert.equal(presetConfigFor('gauge', plain), plain)
})
