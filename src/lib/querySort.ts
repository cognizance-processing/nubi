// Display-order helpers for query lists.

type SortableQuery = { id?: string | null; name?: string | null; _localId?: string | null }

/** A→Z by display label (name, falling back to id); ties break on _localId ?? id. */
export function compareQueriesByLabel(a: SortableQuery, b: SortableQuery): number {
  const byLabel = (a.name || a.id || '').localeCompare(b.name || b.id || '')
  if (byLabel !== 0) return byLabel
  return (a._localId ?? a.id ?? '').localeCompare(b._localId ?? b.id ?? '')
}
