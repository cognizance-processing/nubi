// Palette presets are shared by the SPA/embed builder and the SSR renderer.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { PALETTE_PRESETS, PALETTE_PRESET_OPTIONS, presetPalette } from './chart-palettes.mjs'
import { safeColor } from './colors.mjs'

test('sixteen presets, every entry a plain hex colour', () => {
  assert.equal(Object.keys(PALETTE_PRESETS).length, 16)
  for (const [id, colors] of Object.entries(PALETTE_PRESETS)) {
    assert.ok(colors.length > 0, id)
    for (const c of colors) assert.equal(safeColor(c), c, `${id} ${c}`)
  }
})

test('labels follow the Keydash names', () => {
  assert.equal(PALETTE_PRESET_OPTIONS.length, 16)
  assert.deepEqual(PALETTE_PRESET_OPTIONS[0], { value: 'palette1', label: 'Palette 1' })
  assert.deepEqual(PALETTE_PRESET_OPTIONS[9], { value: 'palette10', label: 'Palette 10' })
  assert.deepEqual(PALETTE_PRESET_OPTIONS[10], { value: 'palette11', label: 'Palette 11 -Mac' })
  assert.deepEqual(PALETTE_PRESET_OPTIONS[15], { value: 'palette16', label: 'Palette 16 -Mac' })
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
