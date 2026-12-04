import { test } from 'node:test'
import assert from 'node:assert/strict'
import { tableRowCap } from './tableRowCap.js'

test('by default the query is capped at the rows the table shows, plus one to detect more', () => {
  assert.equal(tableRowCap({}, 50), 51)
  assert.equal(tableRowCap(undefined, 100000), 100001)
  assert.equal(tableRowCap(null, 25), 26)
})

test('pushLimit false sends no cap, so the query runs uncapped', () => {
  assert.equal(tableRowCap({ pushLimit: false }, 100000), undefined)
})

test('only an explicit false turns the cap off', () => {
  assert.equal(tableRowCap({ pushLimit: true }, 50), 51)
  for (const v of [undefined, null, 0, '', 'false']) {
    assert.equal(tableRowCap({ pushLimit: v }, 50), 51, `pushLimit ${JSON.stringify(v)}`)
  }
})
