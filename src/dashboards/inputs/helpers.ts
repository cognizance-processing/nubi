/**
 * helpers.js — pure value-shape + preset helpers for the dashboard input
 * primitives (Track F).
 *
 * These are intentionally framework-free (no React) so they can be unit tested
 * in isolation and reused by both the input primitives and, eventually, the
 * VariableStore `pick` bindings.
 *
 * Multiselect variable value shape
 * --------------------------------
 *   ["a", "b"]                                 legacy plain array → include
 *   { mode: "include", values: ["a", "b"] }
 *   { mode: "exclude", values: ["a", "b"] }    "all but those selected"
 *   { mode: "all" }                            explicit no-constraint
 *
 * `undefined` / `null` / empty array / empty include all collapse to "all".
 */

export type MultiMode = 'all' | 'include' | 'exclude'

export interface NormMulti {
  mode: MultiMode
  values: string[]
}

// ---------------------------------------------------------------------------
// Multiselect value shape
// ---------------------------------------------------------------------------

/** Normalise any supported multiselect value to { mode, values }. */
export function normMulti(value: unknown): NormMulti {
  if (value == null) return { mode: 'all', values: [] }
  if (Array.isArray(value)) {
    const values = value.map(String)
    return values.length === 0 ? { mode: 'all', values: [] } : { mode: 'include', values }
  }
  if (typeof value === 'object') {
    const v = value as Record<string, any>
    const mode: MultiMode = v.mode === 'exclude' ? 'exclude'
      : v.mode === 'all' ? 'all'
      : v.mode === 'include' ? 'include'
      : 'include'
    const values = Array.isArray(v.values) ? v.values.map(String) : []
    if (mode === 'all') return { mode: 'all', values: [] }
    if (values.length === 0 && mode === 'include') return { mode: 'all', values: [] }
    return { mode, values }
  }
  // Scalar — treat as a single include value.
  return { mode: 'include', values: [String(value)] }
}

/** True when the value represents "all but the selected" semantics. */
export function isExclude(value: unknown): boolean {
  return normMulti(value).mode === 'exclude'
}

/**
 * True when a filter value is actually narrowing the data.
 *
 * "Has a value" and "is filtering" are not the same thing, and the difference
 * is what a filter count should report: an untouched multiselect is `[]`, a
 * cleared date range is `{from:'', to:''}`, and an unset dropdown is `''` —
 * all of them present, none of them filtering anything. Counting filter
 * WIDGETS instead tells the reader how many controls exist, which they can
 * already see; counting applied ones tells them whether what they are looking
 * at is the whole picture.
 *
 * Handles every value shape the filter widgets emit: multiselect arrays and
 * `{mode, values}` objects, date ranges as `{from, to}` or `{preset}`, and
 * plain scalars from single-select / text.
 */
export function isFilterApplied(value: unknown): boolean {
  if (value == null || value === '') return false
  if (Array.isArray(value)) return value.length > 0
  if (typeof value === 'object') {
    const v = value as Record<string, any>
    // Date range: applied when either end is set, or a preset is chosen.
    if ('from' in v || 'to' in v || 'preset' in v) {
      return Boolean(v.preset) || Boolean(v.from) || Boolean(v.to)
    }
    // Multiselect object form — 'all' means unfiltered even with a mode set.
    if ('values' in v || 'mode' in v) return normMulti(value).mode !== 'all'
    return Object.values(v).some(x => x != null && x !== '')
  }
  return true
}

/** The selected values array (strings) regardless of include/exclude. */
export function valuesOf(value: unknown): string[] {
  return normMulti(value).values
}

/** 'all' | 'include' | 'exclude'. */
export function modeOf(value: unknown): MultiMode {
  return normMulti(value).mode
}

/**
 * Build a multiselect value from a mode + values pair, collapsing to the most
 * backward-compatible representation:
 *   - include with values  → plain array (legacy-compatible)
 *   - include with none     → [] (empty array == all, legacy-compatible)
 *   - exclude               → { mode:'exclude', values }
 *   - all                   → []
 */
export function makeMulti(mode, values) {
  const v = Array.isArray(values) ? values.map(String) : []
  if (mode === 'exclude') {
    return v.length === 0 ? [] : { mode: 'exclude', values: v }
  }
  // include / all → plain array (empty == all). Keeps legacy consumers working.
  return v
}

// ---------------------------------------------------------------------------
// Date range presets
// ---------------------------------------------------------------------------

/** Format a Date as a local YYYY-MM-DD string (no timezone shift). */
export function toISODate(d) {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

/** Default preset rail order. */
export const DEFAULT_PRESETS = [
  'today',
  'yesterday',
  'last_7d',
  'last_30d',
  'last_90d',
  'mtd',
  'qtd',
  'ytd',
  'custom',
]

export const PRESET_LABELS = {
  today: 'Today',
  yesterday: 'Yesterday',
  last_7d: 'Last 7 days',
  last_30d: 'Last 30 days',
  last_90d: 'Last 90 days',
  mtd: 'Month to date',
  qtd: 'Quarter to date',
  ytd: 'Year to date',
  custom: 'Custom',
}

/**
 * Resolve a relative preset key to a concrete { from, to } pair.
 *
 * Stored dashboards keep the relative key (`{ preset: "last_30d" }`) so they
 * stay relative; this resolves to dates at param-resolution time.
 *
 * @param {string} preset
 * @param {Date}   [now]  injectable clock for tests (defaults to new Date()).
 * @returns {{from: string, to: string} | null}  null for "custom"/unknown.
 */
export function resolvePreset(preset, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const end = toISODate(today)

  const minus = (days) => {
    const d = new Date(today)
    d.setDate(d.getDate() - days)
    return toISODate(d)
  }

  switch (preset) {
    case 'today':
      return { from: end, to: end }
    case 'yesterday': {
      const y = minus(1)
      return { from: y, to: y }
    }
    case 'last_7d':
      return { from: minus(6), to: end }
    case 'last_30d':
      return { from: minus(29), to: end }
    case 'last_90d':
      return { from: minus(89), to: end }
    case 'mtd':
      return { from: toISODate(new Date(today.getFullYear(), today.getMonth(), 1)), to: end }
    case 'qtd': {
      const q = Math.floor(today.getMonth() / 3) * 3
      return { from: toISODate(new Date(today.getFullYear(), q, 1)), to: end }
    }
    case 'ytd':
      return { from: toISODate(new Date(today.getFullYear(), 0, 1)), to: end }
    case 'custom':
    default:
      return null
  }
}

/**
 * Resolve a daterange variable value to a concrete { from, to }.
 * Accepts { preset } (relative), { from, to } (absolute), or null.
 */
export function resolveDateRange(value, now = new Date()) {
  if (!value) return { from: '', to: '' }
  if (typeof value === 'object' && value.preset && value.preset !== 'custom') {
    const r = resolvePreset(value.preset, now)
    if (r) return r
  }
  return { from: value.from ?? '', to: value.to ?? '' }
}

// ---------------------------------------------------------------------------
// Shared filter chrome
// ---------------------------------------------------------------------------

/**
 * Container classes for a filter control's [label + input] stack.
 *
 * Every filter primitive (Combobox, MultiSelect, DateRangePicker) MUST use
 * this so a row of mixed filter types aligns on one baseline — they had
 * drifted to different paddings (`px-3 py-2` vs `px-5 py-4`) and different
 * label sizes, which made the labels in one filter row sit at three
 * different heights.
 *
 * `overflow-hidden` + `min-h-0` matter: dashboards migrated from other tools
 * often declare filter cells shorter than the chrome needs, and without
 * clipping the centered content bleeds ABOVE the card and reads as a
 * detached, cut-off heading.
 */
export const FILTER_SHELL_CLS =
  'flex flex-col gap-1.5 h-full justify-center px-3 py-2 min-w-0 min-h-0 overflow-hidden'

/**
 * Label classes for a filter control. Pair with FILTER_SHELL_CLS.
 *
 * `shrink-0` is load-bearing: the shell is a flex column, so when a cell is
 * even slightly shorter than the chrome the label — the smallest flex item —
 * is squashed to height 0 and silently disappears while the control stays
 * full size. Pinning it means a tight cell trims the control instead, and the
 * label a filter is useless without is always rendered.
 */
export const FILTER_LABEL_CLS =
  'shrink-0 text-[10.5px] font-semibold text-muted/80 uppercase tracking-[0.06em] leading-none truncate'

/**
 * Box classes for a filter control (select, multiselect, date range, text).
 *
 * Filter boxes are the one rounded, outlined and raised control on a board,
 * so readers spot a board's filters at a glance. Radius, outline and shadow
 * are theme tokens (--radius-filter, --border-filter, --shadow-filter in
 * index.css). The outline stays the same once a value is picked: the dot,
 * chips or text inside the box show that a filter is applied.
 */
export const FILTER_BOX_CLS =
  'rounded-filter border border-filter bg-surface shadow-filter hover:border-fg'

/**
 * Which option list a filter shows (FilterWidget).
 *
 * A filter whose options come from its own query (search mode, or a list
 * linked to other filters through options_params refs) shows that query's
 * answer once it has arrived, even when the answer is empty. A linked list
 * that the other picks leave empty must offer nothing: falling back to the
 * list loaded when the board opened offered values that match none of the
 * other picks, and picking one emptied every box. Until the first answer
 * arrives, and for a plain static filter, the list SpecRenderer's loader
 * fetched (the seed) is shown.
 */
export function chooseFilterOptions<T>({ live, loaded, queryOptions, seedOptions }: {
  live: boolean
  loaded: boolean
  queryOptions: T[]
  seedOptions: T[]
}): T[] {
  return live && loaded ? queryOptions : seedOptions
}
