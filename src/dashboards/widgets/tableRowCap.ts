/**
 * The row cap a TableWidget sends with its query: the rows it can show plus
 * one, so it can tell there are more.
 *
 * `props.pushLimit: false` sends no cap, so the query runs exactly as written.
 * That matters when the query's ORDER BY leaves ties: a pushed LIMIT can make
 * the warehouse order tied rows differently (BigQuery switches to a top-N
 * sort), so the table no longer lists rows in the order the same query gives
 * elsewhere, e.g. the legacy board a migrated one has to match row for row.
 * The table still shows at most `props.limit` rows; only the query is uncapped,
 * so use it on tables whose query returns a bounded number of rows.
 */
export function tableRowCap(props: { pushLimit?: unknown } | null | undefined, limit: number): number | undefined {
  return props?.pushLimit === false ? undefined : limit + 1
}
