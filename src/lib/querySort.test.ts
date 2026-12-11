import test from 'node:test'
import assert from 'node:assert/strict'
import { compareQueriesByLabel } from './querySort.js'

test('sorts A→Z by name', () => {
  const rows = [{ id: 'q1', name: 'Revenue' }, { id: 'q2', name: 'active users' }, { id: 'q3', name: 'Churn' }]
  assert.deepEqual([...rows].sort(compareQueriesByLabel).map(q => q.id), ['q2', 'q3', 'q1'])
})

test('falls back to id when name is missing or empty', () => {
  const rows = [{ id: 'zeta', name: '' }, { id: 'q2', name: 'Beta' }, { id: 'alpha' }]
  assert.deepEqual([...rows].sort(compareQueriesByLabel).map(q => q.id), ['alpha', 'q2', 'zeta'])
})

test('breaks label ties on _localId ?? id', () => {
  const rows = [{ id: 'b', name: 'Same' }, { id: 'x', _localId: 'a', name: 'Same' }]
  assert.deepEqual([...rows].sort(compareQueriesByLabel).map(q => q.id), ['x', 'b'])
})

test('sorting a copy leaves the source order intact', () => {
  const rows = [{ id: 'b', name: 'B' }, { id: 'a', name: 'A' }]
  const sorted = [...rows].sort(compareQueriesByLabel)
  assert.deepEqual(rows.map(q => q.id), ['b', 'a'])
  assert.deepEqual(sorted.map(q => q.id), ['a', 'b'])
})
