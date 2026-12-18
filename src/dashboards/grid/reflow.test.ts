/**
 * reflow.test.ts — widgets follow a table whose height fits its rows.
 *
 * Run with:  node --import tsx --test src/dashboards/grid/reflow.test.ts
 */

import { test, describe } from 'node:test'
import assert from 'node:assert/strict'
import { fitRows, reflowLayout, rowsForHeight } from './reflow.js'

type Item = { i: string; x: number; y: number; w: number; h: number }
const byId = (layout: Item[]) => Object.fromEntries(layout.map((it) => [it.i, it]))

/** True when no two widgets share a grid cell. */
function noOverlap(layout: Item[]) {
  for (const a of layout) {
    for (const b of layout) {
      if (a === b) continue
      const cols = a.x < b.x + b.w && b.x < a.x + a.w
      const rows = a.y < b.y + b.h && b.y < a.y + a.h
      if (cols && rows) return false
    }
  }
  return true
}

describe('rowsForHeight', () => {
  test('rows of 1px with 10px gaps: 11px per row, the last row has no gap', () => {
    assert.equal(rowsForHeight(1, 1, 10), 1)
    assert.equal(rowsForHeight(12, 1, 10), 2) // 2 rows = 1 + 10 + 1 = 12px
    assert.equal(rowsForHeight(13, 1, 10), 3)
    assert.equal(rowsForHeight(760, 1, 10), 70) // the saved h=70 of a 760px card
  })
  test('rows of 60px with 12px gaps', () => {
    assert.equal(rowsForHeight(60, 60, 12), 1)
    assert.equal(rowsForHeight(61, 60, 12), 2)
    assert.equal(rowsForHeight(132, 60, 12), 2)
  })
  test('nothing measured yet -> 1 row, never 0', () => {
    assert.equal(rowsForHeight(0, 1, 10), 1)
    assert.equal(rowsForHeight(NaN, 1, 10), 1)
  })
})

describe('fitRows', () => {
  // 1px rows with a 10px gap, as board 3: 11px a row
  const saved = new Map([['paged', 70], ['all', 40]])
  test('a box that may grow takes the rows its height needs, past its saved rows', () => {
    assert.deepEqual(fitRows({ paged: { px: 1000, grow: true } }, saved, 1, 10), { paged: 92 })
  })
  test('a box that may not grow shrinks to its rows', () => {
    assert.deepEqual(fitRows({ all: { px: 200, grow: false } }, saved, 1, 10), { all: 20 })
  })
  test('a box that may not grow keeps its saved rows when it needs more', () => {
    assert.deepEqual(fitRows({ all: { px: 5000, grow: false } }, saved, 1, 10), { all: 40 })
  })
  test('a box with no saved rows takes the rows it needs', () => {
    assert.deepEqual(fitRows({ other: { px: 200, grow: false } }, saved, 1, 10), { other: 20 })
  })
})

describe('reflowLayout', () => {
  // A board like "3 - Business Builders Activity": filters, a chart, then
  // three full-width tables, 2 rows apart.
  const board: Item[] = [
    { i: 'filter', x: 0, y: 10, w: 9, h: 8 },
    { i: 'chart', x: 0, y: 19, w: 48, h: 67 },
    { i: 'retention', x: 0, y: 88, w: 48, h: 70 },
    { i: 'second', x: 0, y: 160, w: 48, h: 67 },
    { i: 'third', x: 0, y: 228, w: 48, h: 104 },
  ]

  test('no heights reported -> the same layout object', () => {
    assert.equal(reflowLayout(board, {}), board)
    assert.equal(reflowLayout(board, { retention: 70 }), board)
  })

  test('a table that shrinks pulls everything below it up, keeping the gaps', () => {
    const out = byId(reflowLayout(board, { retention: 30 }))
    assert.deepEqual(out.retention, { i: 'retention', x: 0, y: 88, w: 48, h: 30 })
    assert.equal(out.second.y, 120) // 88 + 30 + the same 2-row gap
    assert.equal(out.third.y, 188)
    assert.equal(out.chart.y, 19) // above it: untouched
    assert.equal(out.filter.y, 10)
  })

  test('a table that grows pushes everything below it down', () => {
    const out = byId(reflowLayout(board, { retention: 100 }))
    assert.equal(out.second.y, 190)
    assert.equal(out.third.y, 258)
  })

  test('two tables resized: moves add up', () => {
    const out = byId(reflowLayout(board, { retention: 30, second: 20 }))
    assert.equal(out.second.y, 120)
    assert.equal(out.second.h, 20)
    assert.equal(out.third.y, 141) // 120 + 20 + 1-row gap as saved (227 -> 228)
  })

  test('side-by-side tables: the one below rests on the taller of the two', () => {
    const layout: Item[] = [
      { i: 'left', x: 0, y: 0, w: 24, h: 50 },
      { i: 'right', x: 24, y: 0, w: 24, h: 50 },
      { i: 'below', x: 0, y: 52, w: 48, h: 10 },
    ]
    const out = byId(reflowLayout(layout, { left: 20, right: 35 }))
    assert.equal(out.below.y, 37) // 35 + the 2-row gap
    assert.ok(noOverlap(Object.values(out)))
  })

  test('a widget beside a shrinking table, reaching below it, holds back what is under both', () => {
    const layout: Item[] = [
      { i: 'table', x: 0, y: 0, w: 24, h: 50 },
      { i: 'tall', x: 24, y: 0, w: 24, h: 80 },
      { i: 'under-table', x: 0, y: 52, w: 24, h: 10 },
      { i: 'under-both', x: 0, y: 82, w: 48, h: 10 },
    ]
    const out = byId(reflowLayout(layout, { table: 20 }))
    assert.equal(out['under-table'].y, 22) // follows the table
    assert.equal(out.tall.y, 0) // beside it: stays
    assert.equal(out['under-both'].y, 82) // still under the tall widget
    assert.ok(noOverlap(Object.values(out)))
  })

  test('a widget beside a growing table stays; what is under both moves down', () => {
    const layout: Item[] = [
      { i: 'table', x: 0, y: 0, w: 24, h: 50 },
      { i: 'side', x: 24, y: 0, w: 24, h: 50 },
      { i: 'under-both', x: 0, y: 52, w: 48, h: 10 },
    ]
    const out = byId(reflowLayout(layout, { table: 90 }))
    assert.equal(out.side.y, 0)
    assert.equal(out['under-both'].y, 92)
    assert.ok(noOverlap(Object.values(out)))
  })

  test('a widget laid over a table moves with nothing (only edges above count)', () => {
    const layout: Item[] = [
      { i: 'table', x: 0, y: 10, w: 48, h: 50 },
      { i: 'badge', x: 40, y: 12, w: 6, h: 4 },
      { i: 'below', x: 0, y: 62, w: 48, h: 10 },
    ]
    const out = byId(reflowLayout(layout, { table: 20 }))
    assert.equal(out.badge.y, 12)
    assert.equal(out.below.y, 32)
  })

  test('random layouts: never an overlap, never above the top', () => {
    let seed = 7
    const rnd = (n: number) => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % n }
    for (let run = 0; run < 300; run++) {
      // Stack random rows of side-by-side widgets.
      const layout: Item[] = []
      let y = 0
      for (let r = 0; r < 6; r++) {
        let x = 0
        while (x < 48) {
          const w = Math.min(48 - x, 8 + rnd(30))
          layout.push({ i: `w${layout.length}`, x, y: y + rnd(3), w, h: 5 + rnd(40) })
          x += w
        }
        y = Math.max(...layout.map((it) => it.y + it.h)) + rnd(4)
      }
      const rows: Record<string, number> = {}
      for (const it of layout) if (rnd(3) === 0) rows[it.i] = 1 + rnd(60)
      const out = reflowLayout(layout, rows)
      assert.ok(noOverlap(out), `overlap in run ${run}`)
      for (const it of out) assert.ok(it.y >= 0)
    }
  })
})
