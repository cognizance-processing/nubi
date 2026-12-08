/**
 * reflow.ts — let a widget take the height its content needs, and move the
 * widgets below it to follow.
 *
 * A table with `props.autoHeight` measures the rows it shows and asks for that
 * many grid rows instead of the height saved in the spec, so a short table has
 * no empty space under it and a table that gains rows (a later month picked, a
 * group opened) pushes the rest of the board down. Widgets below move by as
 * much as the bottom edge above them moved, so the gaps the author left stay
 * the same and nothing overlaps; widgets beside it stay where they are. Used by
 * the read-only board renderer only: the editor keeps the saved geometry.
 */

export interface ReflowItem { i: string; x: number; y: number; w: number; h: number }

/** Grid rows needed to show `px` pixels, with rows `rowHeight` px tall and `gap` px apart. */
export function rowsForHeight(px: number, rowHeight: number, gap: number): number {
  const pitch = rowHeight + gap
  if (!(px > 0) || !(pitch > 0)) return 1
  return Math.max(1, Math.ceil((px + gap) / pitch))
}

/**
 * The layout with each widget named in `rows` (id -> grid rows) set to that
 * height. Every widget moves by the largest move of the nearest bottom edge
 * above it in each of its columns, so it keeps its distance to the widgets
 * above it; with nothing resized above it, it stays put. Coordinates are the
 * grid's 0-based ones. Returns `layout` itself when no height changes.
 */
export interface FitReport { px: number; grow: boolean }

/**
 * The rows each reporting widget takes: the rows its height needs, but no more
 * than its saved rows when it may not grow (a table without pages scrolls past
 * that). `saved` is each widget's saved height in rows.
 */
export function fitRows(fits: Record<string, FitReport>, saved: Map<string, number>, rowHeight: number, gap: number): Record<string, number> {
  const rows: Record<string, number> = {}
  for (const [id, fit] of Object.entries(fits)) {
    const want = rowsForHeight(fit.px, rowHeight, gap)
    const most = saved.get(id)
    rows[id] = fit.grow || most == null ? want : Math.min(want, most)
  }
  return rows
}

export function reflowLayout<T extends ReflowItem>(layout: T[], rows: Record<string, number>): T[] {
  if (!layout.some((it) => rows[it.i] != null && rows[it.i] !== it.h)) return layout
  const order = layout.map((_, idx) => idx)
    .sort((a, b) => layout[a].y - layout[b].y || layout[a].x - layout[b].x || a - b)
  // Per column: [original bottom edge, how far it moved] of every widget so far.
  const edges = new Map<number, Array<[number, number]>>()
  const out = layout.slice()
  for (const idx of order) {
    const it = layout[idx]
    let shift = -Infinity
    for (let c = it.x; c < it.x + it.w; c++) {
      let nearest = -Infinity
      let moved = 0
      for (const [bottom, d] of edges.get(c) ?? []) {
        if (bottom <= it.y && bottom > nearest) { nearest = bottom; moved = d }
      }
      shift = Math.max(shift, moved)
    }
    if (!Number.isFinite(shift)) shift = 0
    const want = rows[it.i]
    const h = want != null && want >= 1 ? Math.round(want) : it.h
    if (shift !== 0 || h !== it.h) out[idx] = { ...it, y: it.y + shift, h }
    const edge: [number, number] = [it.y + it.h, shift + h - it.h]
    for (let c = it.x; c < it.x + it.w; c++) {
      const list = edges.get(c)
      if (list) list.push(edge)
      else edges.set(c, [edge])
    }
  }
  return out
}
