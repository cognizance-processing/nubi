/**
 * breadcrumbTrail.test.ts — pure trail logic behind BreadcrumbWidget:
 * append (default), hierarchical materialization, stale-only clear-downstream,
 * crumb restore and
 * full/current display. Rendering is not covered here.
 *
 * Run (Windows-safe): node --import tsx --test "src/dashboards/breadcrumbTrail.test.ts"
 */

import { test, describe } from "node:test";
import assert from "node:assert/strict";

import {
  appendModeUpdate,
  buildSnapshot,
  displayedSteps,
  downstreamToClear,
  findHierarchicalChange,
  hierarchicalTrail,
  normalizeStepsByVariableOrder,
  restoreHierarchicalStep,
  settleHierarchical,
  stepLabel,
} from "./breadcrumbTrail.js";

const TRACKED = ["region", "store", "sku"];
const step = (name, label, snapshot = {}) => ({ name, label, snapshot });

describe("stepLabel", () => {
  test("prefixes with the variable name by default", () => {
    assert.equal(stepLabel("region", "West"), "region: West");
  });
  test("uses the authored label, and a bare value for an empty label", () => {
    assert.equal(
      stepLabel("region", "West", { region: "Region" }),
      "Region: West",
    );
    assert.equal(stepLabel("region", "West", { region: "" }), "West");
  });
});

describe("appendModeUpdate (default trail mode)", () => {
  test("appends one step for the first changed non-empty variable", () => {
    const prev = { region: null, store: null, sku: null };
    const snap = { region: "West", store: null, sku: null };
    const next = appendModeUpdate([], prev, snap, TRACKED, {}, 10);
    assert.deepEqual(next, [
      { name: "region", label: "region: West", snapshot: snap },
    ]);
  });

  test("only the first changed variable appends, even if several changed", () => {
    const prev = { region: null, store: null, sku: null };
    const snap = { region: "West", store: "42", sku: null };
    const next = appendModeUpdate([], prev, snap, TRACKED, {}, 10);
    assert.equal(next.length, 1);
    assert.equal(next[0].name, "region");
  });

  test("a cleared variable is skipped, not appended", () => {
    const prev = { region: "West", store: null, sku: null };
    const snap = { region: null, store: null, sku: null };
    assert.equal(appendModeUpdate([], prev, snap, TRACKED, {}, 10), null);
  });

  test("a cleared variable does not hide a later change", () => {
    const prev = { region: "West", store: null, sku: null };
    const snap = { region: null, store: "42", sku: null };
    const next = appendModeUpdate([], prev, snap, TRACKED, {}, 10);
    assert.equal(next[0].name, "store");
  });

  test("re-selecting an upstream variable appends, never replaces", () => {
    const s1 = step("region", "region: West");
    const s2 = step("store", "store: 42");
    const prev = { region: "West", store: "42", sku: null };
    const snap = { region: "East", store: "42", sku: null };
    const next = appendModeUpdate([s1, s2], prev, snap, TRACKED, {}, 10);
    assert.deepEqual(
      next.map((s) => s.label),
      ["region: West", "store: 42", "region: East"],
    );
  });

  test("keeps only the newest maxSteps", () => {
    const steps = [step("region", "a"), step("region", "b")];
    const next = appendModeUpdate(
      steps,
      { region: "b" },
      { region: "c" },
      ["region"],
      {},
      2,
    );
    assert.deepEqual(
      next.map((s) => s.label),
      ["b", "region: c"],
    );
  });

  test("no change → null", () => {
    const snap = { region: "West" };
    assert.equal(
      appendModeUpdate([], snap, { ...snap }, ["region"], {}, 10),
      null,
    );
  });
});

describe("normalizeStepsByVariableOrder", () => {
  test("one step per variable, in drill order, latest wins", () => {
    const steps = [
      step("store", "s1"),
      step("region", "r1"),
      step("store", "s2"),
      step("gone", "x"),
    ];
    assert.deepEqual(
      normalizeStepsByVariableOrder(steps, TRACKED).map((s) => s.label),
      ["r1", "s2"],
    );
  });
});

describe("buildSnapshot", () => {
  const values = { region: "West", store: "42", sku: "A" };
  test("clearDownstream nulls levels after the index", () => {
    assert.deepEqual(buildSnapshot(TRACKED, values, 0, true), {
      region: "West",
      store: null,
      sku: null,
    });
  });
  test("without clearDownstream keeps live values", () => {
    assert.deepEqual(buildSnapshot(TRACKED, values, 0, false), values);
  });
  test("missing values become null", () => {
    assert.deepEqual(buildSnapshot(TRACKED, {}, 2, false), {
      region: null,
      store: null,
      sku: null,
    });
  });
});

describe("findHierarchicalChange", () => {
  test("returns the outermost changed index", () => {
    const prev = { region: "West", store: "42", sku: "A" };
    assert.equal(
      findHierarchicalChange(
        prev,
        { region: "West", store: "7", sku: "B" },
        TRACKED,
      ),
      1,
    );
  });
  test('null and undefined are the same "unset"', () => {
    assert.equal(findHierarchicalChange({ region: null }, {}, TRACKED), -1);
    assert.equal(
      findHierarchicalChange({ region: [] }, { region: null }, TRACKED),
      -1,
    );
  });
});

describe("hierarchicalTrail (materialized from live values)", () => {
  test("one crumb per set level, in drill order", () => {
    const values = { region: "West", store: "42", sku: null };
    const next = hierarchicalTrail(TRACKED, values, {}, true);
    assert.deepEqual(
      next.map((x) => x.label),
      ["region: West", "store: 42"],
    );
    assert.deepEqual(next[1].snapshot, {
      region: "West",
      store: "42",
      sku: null,
    });
  });

  test("snapshots agree with buildSnapshot at each level", () => {
    const values = { region: "West", store: "42", sku: "A" };
    for (const clear of [true, false]) {
      const next = hierarchicalTrail(TRACKED, values, {}, clear);
      next.forEach((s, i) =>
        assert.deepEqual(s.snapshot, buildSnapshot(TRACKED, values, i, clear)),
      );
    }
  });

  test("gap levels are skipped, later set levels still get a crumb", () => {
    const values = { region: "East", store: null, sku: "A" };
    const next = hierarchicalTrail(TRACKED, values, {}, false);
    assert.deepEqual(
      next.map((x) => x.label),
      ["region: East", "sku: A"],
    );
  });

  test("filter preset on load: upstream crumb present (finding 2)", () => {
    // First paint seeds from live values; a later store pick rebuilds the
    // same way, so region is never lost.
    assert.deepEqual(
      hierarchicalTrail(TRACKED, { region: "West" }, {}, false).map((x) => x.label),
      ["region: West"],
    );
    assert.deepEqual(
      hierarchicalTrail(TRACKED, { region: "West", store: "42" }, {}, false).map(
        (x) => x.label,
      ),
      ["region: West", "store: 42"],
    );
  });

  test("uses authored labels and ignores untracked values", () => {
    const next = hierarchicalTrail(
      TRACKED,
      { region: "West", other: "x" },
      { region: "Region" },
      false,
    );
    assert.deepEqual(
      next.map((x) => x.label),
      ["Region: West"],
    );
  });

  test("nothing set → empty trail", () => {
    assert.deepEqual(hierarchicalTrail(TRACKED, {}, {}, true), []);
  });
});

describe("downstreamToClear", () => {
  test("lists set, unchanged variables below the index", () => {
    const prev = { region: "W", store: null, sku: "A" };
    assert.deepEqual(
      downstreamToClear(TRACKED, prev, { ...prev, region: "E" }, 0),
      ["sku"],
    );
    const all = { region: "W", store: "1", sku: "A" };
    assert.deepEqual(downstreamToClear(TRACKED, all, all, 2), []);
  });

  test("keeps downstream written in the same tick (finding 3)", () => {
    const prev = { region: null, store: null, sku: "A" };
    const values = { region: "East", store: "7", sku: "A" };
    assert.deepEqual(downstreamToClear(TRACKED, prev, values, 0), ["sku"]);
  });
});

describe("settleHierarchical", () => {
  test("clearDownstream on: upstream-only change clears every set level below", () => {
    const prev = { region: "West", store: "42", sku: "A" };
    const values = { region: "East", store: "42", sku: "A" };
    const settled = settleHierarchical(TRACKED, prev, values, 0, true);
    assert.deepEqual(settled.cleared, ["store", "sku"]);
    assert.deepEqual(settled.values, { region: "East", store: null, sku: null });
    assert.deepEqual(
      hierarchicalTrail(TRACKED, settled.values, {}, true).map((x) => x.label),
      ["region: East"],
    );
  });

  test("clearDownstream on: batch region + store keeps both (finding 3)", () => {
    const prev = { region: null, store: null, sku: null };
    const values = { region: "East", store: "7", sku: null };
    const settled = settleHierarchical(TRACKED, prev, values, 0, true);
    assert.deepEqual(settled.cleared, []);
    assert.deepEqual(settled.values, values);
    assert.deepEqual(
      hierarchicalTrail(TRACKED, settled.values, {}, true).map((x) => x.label),
      ["region: East", "store: 7"],
    );
  });

  test("clearing a level clears stale levels below it (clearDownstream on)", () => {
    const prev = { region: "West", store: "42", sku: "A" };
    const values = { region: "West", store: null, sku: "A" };
    const settled = settleHierarchical(TRACKED, prev, values, 1, true);
    assert.deepEqual(settled.cleared, ["sku"]);
    assert.deepEqual(
      hierarchicalTrail(TRACKED, settled.values, {}, true).map((x) => x.label),
      ["region: West"],
    );
  });

  test("clearDownstream off: nothing cleared, downstream crumbs rebuilt", () => {
    const prev = { region: "West", store: "42", sku: "A" };
    const values = { region: "East", store: "42", sku: "A" };
    const settled = settleHierarchical(TRACKED, prev, values, 0, false);
    assert.deepEqual(settled.cleared, []);
    const next = hierarchicalTrail(TRACKED, settled.values, {}, false);
    assert.deepEqual(
      next.map((x) => x.label),
      ["region: East", "store: 42", "sku: A"],
    );
    assert.deepEqual(next[0].snapshot, values);
  });
});

describe("restoreHierarchicalStep (crumb click)", () => {
  test("clearDownstream off: upstream click keeps filters and the full trail (finding 1)", () => {
    // Drilled West › 42 › A, then switched region to East.
    const live = { region: "East", store: "42", sku: "A" };
    const { values, steps } = restoreHierarchicalStep(0, TRACKED, live, {}, false);
    assert.deepEqual(values, live);
    assert.deepEqual(
      steps.map((x) => x.label),
      ["region: East", "store: 42", "sku: A"],
    );
  });

  test("clearDownstream on: clicking a level nulls below and trims the trail", () => {
    const live = { region: "West", store: "42", sku: "A" };
    const { values, steps } = restoreHierarchicalStep(1, TRACKED, live, {}, true);
    assert.deepEqual(values, { region: "West", store: "42", sku: null });
    assert.deepEqual(
      steps.map((x) => x.label),
      ["region: West", "store: 42"],
    );
  });
});

describe("displayedSteps", () => {
  const steps = ["a", "b", "c"].map((l) => step("region", l));
  test("full is the default and caps at maxSteps", () => {
    assert.equal(displayedSteps(steps).length, 3);
    assert.deepEqual(
      displayedSteps(steps, { maxSteps: 2 }).map((s) => s.label),
      ["b", "c"],
    );
  });
  test("current shows only the deepest step, ignoring maxSteps", () => {
    assert.deepEqual(
      displayedSteps(steps, { trailDisplay: "current", maxSteps: 10 }).map(
        (s) => s.label,
      ),
      ["c"],
    );
    assert.deepEqual(displayedSteps([], { trailDisplay: "current" }), []);
  });
  test("hierarchical full trail: uncapped maxSteps shows one crumb per level", () => {
    // BreadcrumbWidget passes POSITIVE_INFINITY in hierarchical mode, so a
    // small maxSteps left over from append authoring can't hide levels.
    const levels = hierarchicalTrail(
      TRACKED,
      { region: "West", store: "42", sku: "A" },
      {},
      false,
    );
    assert.equal(levels.length, 3);
    assert.deepEqual(
      displayedSteps(levels, { maxSteps: Number.POSITIVE_INFINITY }).map(
        (s) => s.name,
      ),
      TRACKED,
    );
  });
});
