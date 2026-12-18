/**
 * src/viz/EChart.tsx — `graphic` is always replaced, never merged by index.
 *
 * ECharts merges `graphic` elements by index, so when a donut's centre label
 * changes shape (the old text graphic → the new group) or is switched off, a
 * plain merge leaves the previous element drawn. EChart passes
 * `replaceMerge: ['graphic']` on every setOption to prevent that.
 */
import { afterEach, describe, expect, test, vi } from 'vitest'
import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { act } from 'react'
import { buildChartOption } from '../widgets/chart-options'

const setOption = vi.fn()
vi.mock('echarts', async (importOriginal) => {
  const actual: any = await importOriginal()
  return {
    ...actual,
    init: () => ({
      setOption,
      clear: vi.fn(), resize: vi.fn(), on: vi.fn(), off: vi.fn(), dispose: vi.fn(),
      isDisposed: () => false,
    }),
  }
})

const { default: EChart, SET_OPTION_REPLACE_MERGE } = await import('../../src/viz/EChart')
// vi.mock above swaps init() for every importer; the SSR checks need the real one.
const realEcharts: typeof import('echarts') = await vi.importActual('echarts')
// jsdom has no canvas; give zrender a rough text measurer so label layout doesn't log errors.
realEcharts.setPlatformAPI({ measureText: (text = '') => ({ width: text.length * 7 }) as TextMetrics })

;(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true

describe('EChart setOption options', () => {
  let root: ReturnType<typeof createRoot> | null = null
  afterEach(() => {
    act(() => root?.unmount())
    root = null
    setOption.mockClear()
  })

  test('passes replaceMerge: [graphic] on merged and replaced updates', () => {
    const el = document.createElement('div')
    document.body.appendChild(el)
    root = createRoot(el)

    act(() => root!.render(createElement(EChart, { option: { a: 1 }, replaceKey: 'donut' })))
    act(() => root!.render(createElement(EChart, { option: { a: 2 }, replaceKey: 'donut' })))
    act(() => root!.render(createElement(EChart, { option: { a: 3 }, replaceKey: 'bar' })))

    expect(SET_OPTION_REPLACE_MERGE).toEqual(['graphic'])
    expect(setOption.mock.calls.map(c => c[1])).toEqual([
      { notMerge: false, replaceMerge: ['graphic'], lazyUpdate: false },
      { notMerge: false, replaceMerge: ['graphic'], lazyUpdate: false },
      { notMerge: true, replaceMerge: ['graphic'], lazyUpdate: false },
    ])
  })
})

describe('replaceMerge: [graphic] against real ECharts', () => {
  const rows = [{ seg: 'A', v: 60 }, { seg: 'B', v: 40 }]
  const donut = (config) => buildChartOption({
    type: 'donut', table: rows, encoding: { x: 'seg', y: 'v' }, config,
  })
  const ssrChart = () => realEcharts.init(null, null, { renderer: 'svg', ssr: true, width: 400, height: 300 })
  const graphicElements = (chart) => (chart.getOption().graphic as any[] | undefined)?.[0]?.elements ?? []

  test('turning the centre label off removes it (plain merge would keep it)', () => {
    const withLabel = donut({ centerLabel: { text: '97.4%' } })
    const withoutLabel = donut({})
    expect(withoutLabel.graphic).toBeUndefined()

    const merged = ssrChart()
    merged.setOption(withLabel)
    merged.setOption(withoutLabel)
    expect(graphicElements(merged).length).toBeGreaterThan(0)
    merged.dispose()

    const replaced = ssrChart()
    replaced.setOption(withLabel)
    replaced.setOption(withoutLabel, { replaceMerge: SET_OPTION_REPLACE_MERGE })
    expect(graphicElements(replaced)).toHaveLength(0)
    replaced.dispose()
  })

  test('an old text centre label is replaced by the new group, not merged into it', () => {
    const oldText = {
      ...donut({}),
      graphic: [{ type: 'text', left: 'center', top: '42%', style: { text: 'old', fontSize: 22 } }],
    }
    const chart = ssrChart()
    chart.setOption(oldText)
    chart.setOption(donut({ centerLabel: { text: '97.4%' } }), { replaceMerge: SET_OPTION_REPLACE_MERGE })
    const els = graphicElements(chart)
    expect(els.map(e => e.type)).toEqual(['group', 'text'])
    expect(els.find(e => e.type === 'text').style.text).toBe('97.4%')
    expect(JSON.stringify(els)).not.toContain('"old"')
    chart.dispose()
  })
})
