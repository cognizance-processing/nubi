// Map colour-scale clearance below the chart title: shared by the live builder
// and the SSR renderer, so these cover both. No fixed pixel values are asserted
// for titled charts; what matters is that the inset grows with the title block.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  MAP_SCALE_EDGE_INSET, mapTitleBlockHeight, mapVisualMapTopInset, mapVisualMapLayout,
} from './map-title-clearance.mjs'

test('no title (or a hidden / empty one) has no block, so the inset is the plain edge', () => {
  for (const cfg of [undefined, null, {}, { title: '' }, { title: { text: '' } }, { title: { text: 'Sales', show: false } }]) {
    assert.equal(mapTitleBlockHeight(cfg), 0, JSON.stringify(cfg))
    assert.equal(mapVisualMapTopInset(cfg), MAP_SCALE_EDGE_INSET)
  }
})

test('inset is edge padding plus the title block height', () => {
  for (const cfg of [{ title: 'Sales' }, { title: 'Sales', subtitle: 'By province' }, { subtitle: 'Only a subtitle' }]) {
    assert.equal(mapVisualMapTopInset(cfg), MAP_SCALE_EDGE_INSET + mapTitleBlockHeight(cfg))
    assert.ok(mapTitleBlockHeight(cfg) > 0, JSON.stringify(cfg))
  }
})

test('a subtitle and extra lines make the block taller', () => {
  const title = mapTitleBlockHeight({ title: 'Sales' })
  assert.ok(mapTitleBlockHeight({ title: 'Sales', subtitle: 'By province' }) > title)
  assert.ok(mapTitleBlockHeight({ title: 'Sales\nFY26' }) > title)
  // Object form: the subtitle is the title's own `subtext`.
  assert.ok(mapTitleBlockHeight({ title: { text: 'Sales', subtext: 'By province' } }) > title)
})

test('the string form and an object styled like it match; an unstyled object is ECharts-sized', () => {
  const house = mapTitleBlockHeight({ title: 'Sales' })
  assert.equal(mapTitleBlockHeight({ title: { text: 'Sales', top: 2, textStyle: { fontSize: 13 } } }), house)
  // ECharts draws an object title with no font size at 18px: measured as drawn.
  assert.ok(mapTitleBlockHeight({ title: { text: 'Sales' } }) > house)
})

test('font size, line height, top, padding and itemGap all move the block', () => {
  const base = mapTitleBlockHeight({ title: { text: 'Sales', subtext: 'By province' } })
  const grow = [
    { textStyle: { fontSize: 28 } },
    { subtextStyle: { fontSize: 20 } },
    { textStyle: { lineHeight: 40 } },
    { top: 30 },
    { top: '30' },
    { padding: 20 },
    { padding: [20, 8] },
    { padding: [5, 5, 30, 5] },
    { itemGap: 30 },
  ]
  for (const extra of grow) {
    const h = mapTitleBlockHeight({ title: { text: 'Sales', subtext: 'By province', ...extra } })
    assert.ok(h > base, `${JSON.stringify(extra)}: ${h} > ${base}`)
  }
  // Bigger title font → bigger inset, strictly increasing.
  const insets = [13, 18, 24, 32].map(fontSize => mapVisualMapTopInset({ title: { text: 'Sales', textStyle: { fontSize } } }))
  for (let i = 1; i < insets.length; i++) assert.ok(insets[i] > insets[i - 1], insets.join(' < '))
})

test('a title not pinned by a pixel top is not in the top corners\' way', () => {
  for (const top of ['bottom', 'middle', '50%']) {
    assert.equal(mapTitleBlockHeight({ title: { text: 'Sales', top } }), 0, top)
  }
  // `top: 'top'` is the top edge, so it still counts.
  assert.ok(mapTitleBlockHeight({ title: { text: 'Sales', top: 'top' } }) > 0)
})

test('layout: top corners use the inset, bottom corners and fallbacks the plain edge', () => {
  const cfg = { title: 'Sales', subtitle: 'By province' }
  const inset = mapVisualMapTopInset(cfg)
  assert.deepEqual(mapVisualMapLayout({ ...cfg, legend: { position: 'top-left' } }), { orient: 'vertical', left: MAP_SCALE_EDGE_INSET, top: inset })
  assert.deepEqual(mapVisualMapLayout({ ...cfg, legend: { position: 'top-right' } }), { orient: 'vertical', right: MAP_SCALE_EDGE_INSET, top: inset })
  assert.deepEqual(mapVisualMapLayout({ ...cfg, legend: { position: 'bottom-right' } }), { orient: 'vertical', right: MAP_SCALE_EDGE_INSET, bottom: MAP_SCALE_EDGE_INSET })
  const bottomLeft = { orient: 'vertical', left: MAP_SCALE_EDGE_INSET, bottom: MAP_SCALE_EDGE_INSET }
  for (const legend of [undefined, true, false, {}, { position: 'bottom-left' }, { position: 'top' }, { position: 'right' }, { position: 'nope' }]) {
    assert.deepEqual(mapVisualMapLayout({ ...cfg, legend }), bottomLeft, JSON.stringify(legend))
  }
})
