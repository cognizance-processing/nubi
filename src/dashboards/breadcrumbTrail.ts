/**
 * breadcrumbTrail.ts — pure trail logic for BreadcrumbWidget.
 *
 * Kept out of the component (same rationale as legacyWidgetText.ts) so the
 * branching — append vs hierarchical, clear-downstream, display slicing — is
 * testable under node:test without React.
 *
 * Drill order is the order of `props.variables` (outermost first). In
 * hierarchical mode each tracked variable owns one level of the trail, at its
 * index in that list.
 *
 * Hierarchical invariants (enforced here, relied on by the widget):
 *  1. Coverage — every tracked level with a non-empty live value has a crumb,
 *     gaps included ('current' display is a render-only slice of that).
 *  2. Agreement — a level's crumb snapshot is always
 *     buildSnapshot(tracked, values, level, clearDownstream) of the live values.
 *  3. One materialization — forward updates, first paint and crumb clicks all
 *     rebuild the trail with hierarchicalTrail(); nothing truncates steps.
 *  4. Stale-only clear — clearDownstream nulls only levels below the change
 *     that did not change in the same tick (a drilldown may set several).
 *
 * Future importer (not implemented): legacy BasicBreadcrumb settings map as
 *   hierarchicalTrail      → trailMode: 'hierarchical'
 *   resetDownstreamFilters → clearDownstream
 *   showHistory === false  → trailDisplay: 'current'
 *   trackedWidgetIds       → variables (via the board's filter → variable mapping)
 */

import { chipLabel, isEmptyValue } from "./legacyWidgetText.js";

export type TrailStep = {
  /** Variable that owns this level (hierarchical) or that changed (append). */
  name: string;
  label: string;
  /** Values of every tracked variable to restore when this crumb is clicked. */
  snapshot: Record<string, unknown>;
};

type Values = Record<string, unknown>;
type Labels = Record<string, string>;

/** Crumb text: "Region: West", or the bare value when the label is ''. */
export function stepLabel(
  name: string,
  value: unknown,
  labels: Labels = {},
): string {
  const text = chipLabel(value);
  const prefix = labels[name] ?? name;
  return prefix === "" ? text : `${prefix}: ${text}`;
}

/**
 * Append mode (the default, and the original behaviour): the first tracked
 * variable that changed to a non-empty value appends one step carrying the
 * full snapshot; the trail keeps its newest `maxSteps`. Returns null when
 * nothing should be appended.
 */
export function appendModeUpdate(
  steps: TrailStep[],
  prev: Values,
  snapshot: Values,
  tracked: string[],
  labels: Labels,
  maxSteps: number,
): TrailStep[] | null {
  for (const name of tracked) {
    const before = prev[name];
    const after = snapshot[name];
    if (JSON.stringify(before) === JSON.stringify(after)) continue;
    if (isEmptyValue(after)) continue; // clearing a filter drills OUT, it isn't a new step
    const next = [
      ...steps,
      { name, label: stepLabel(name, after, labels), snapshot },
    ];
    return next.length > maxSteps ? next.slice(-maxSteps) : next;
  }
  return null;
}

/** One step per tracked variable, in drill order; the latest step for a name wins. */
export function normalizeStepsByVariableOrder(
  steps: TrailStep[],
  tracked: string[],
): TrailStep[] {
  const byName = new Map<string, TrailStep>();
  for (const step of steps) {
    if (step?.name && tracked.includes(step.name)) byName.set(step.name, step);
  }
  return tracked
    .map((name) => byName.get(name))
    .filter((s): s is TrailStep => Boolean(s));
}

/**
 * Tracked values up to and including `upToIndex`; variables below that level
 * are null when `clearDownstream`, otherwise their live value.
 */
export function buildSnapshot(
  tracked: string[],
  values: Values,
  upToIndex: number,
  clearDownstream: boolean,
): Values {
  const out: Values = {};
  tracked.forEach((name, i) => {
    out[name] =
      i <= upToIndex || !clearDownstream ? (values[name] ?? null) : null;
  });
  return out;
}

function sameValue(a: unknown, b: unknown): boolean {
  // null / undefined / '' / [] all mean "unset" — a variable cleared to null
  // must not read as a change from an absent key.
  if (isEmptyValue(a) && isEmptyValue(b)) return true;
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Index (in drill order) of the outermost tracked variable that changed, or -1. */
export function findHierarchicalChange(
  prev: Values,
  snapshot: Values,
  tracked: string[],
): number {
  return tracked.findIndex((name) => !sameValue(prev[name], snapshot[name]));
}

/**
 * Tracked variables below `index` to set to null after a change at `index`:
 * set now and unchanged from `prev`. A variable written in the same tick as
 * the upstream change (a chart drilldown setting region + store) is kept.
 */
export function downstreamToClear(
  tracked: string[],
  prev: Values,
  values: Values,
  index: number,
): string[] {
  return tracked
    .slice(index + 1)
    .filter(
      (name) => !isEmptyValue(values[name]) && sameValue(prev[name], values[name]),
    );
}

/**
 * Live values after a hierarchical change at `index`: with `clearDownstream`,
 * the stale downstream variables (see downstreamToClear) become null. Returns
 * the settled values and the names the caller must write null to.
 */
export function settleHierarchical(
  tracked: string[],
  prev: Values,
  values: Values,
  index: number,
  clearDownstream: boolean,
): { values: Values; cleared: string[] } {
  const cleared = clearDownstream
    ? downstreamToClear(tracked, prev, values, index)
    : [];
  const out: Values = {};
  for (const name of tracked)
    out[name] = cleared.includes(name) ? null : (values[name] ?? null);
  return { values: out, cleared };
}

/**
 * The hierarchical trail for the given live values: one crumb per tracked
 * level that holds a value, in drill order (gaps allowed). Each crumb's
 * snapshot is buildSnapshot at its level, so the trail always agrees with the
 * filters it was built from.
 */
export function hierarchicalTrail(
  tracked: string[],
  values: Values,
  labels: Labels,
  clearDownstream: boolean,
): TrailStep[] {
  const out: TrailStep[] = [];
  tracked.forEach((name, i) => {
    if (isEmptyValue(values[name])) return;
    out.push({
      name,
      label: stepLabel(name, values[name], labels),
      snapshot: buildSnapshot(tracked, values, i, clearDownstream),
    });
  });
  return out;
}

/**
 * Clicking the crumb at drill level `level`: the values to write (that level's
 * snapshot of the live values) and the full trail rebuilt from them. With
 * clearDownstream off this keeps every set level — the click resyncs, it
 * doesn't truncate or null anything.
 */
export function restoreHierarchicalStep(
  level: number,
  tracked: string[],
  values: Values,
  labels: Labels,
  clearDownstream: boolean,
): { values: Values; steps: TrailStep[] } {
  const restored = buildSnapshot(tracked, values, level, clearDownstream);
  return {
    values: restored,
    steps: hierarchicalTrail(tracked, restored, labels, clearDownstream),
  };
}

/**
 * Crumbs to render: 'full' keeps the newest `maxSteps`, 'current' only the
 * deepest. `maxSteps` is an append-mode cap — hierarchical callers pass
 * Number.POSITIVE_INFINITY so every level shows. The result is always a suffix of `steps`, so the original index of
 * displayed[k] is `steps.length - displayed.length + k`.
 */
export function displayedSteps(
  steps: TrailStep[],
  {
    trailDisplay = "full",
    maxSteps = 10,
  }: { trailDisplay?: "full" | "current"; maxSteps?: number } = {},
): TrailStep[] {
  if (trailDisplay === "current")
    return steps.length > 0 ? [steps[steps.length - 1]] : [];
  return steps.length > maxSteps ? steps.slice(-maxSteps) : steps;
}
