import { describe, expect, it } from "vitest";
import { Runs, restoreRun, runEntries, selectRun } from "./runs";

const list: Runs = {
  runs: [
    { number: 1, mode: "items", hp: "match" },
    { number: 4, mode: "both", hp: "own" },
    { number: 5, mode: "", hp: "" },
  ],
  last: 4,
};
const s = { gameCopy: "random_enemies", randomHp: "" };

describe("the Randomiser's runs", () => {
  it("lists the runs and a new one after the highest", () => {
    expect(runEntries(list).map((e) => [e.number, e.isNew])).toEqual([[1, false], [4, false], [5, false], [6, true]]);
    expect(runEntries({ runs: [], last: 1 })).toEqual([{ number: 1, mode: "", isNew: true }]);
    expect(runEntries({ runs: [{ number: 9999, mode: "", hp: "" }], last: 9999 }).map((e) => e.number)).toEqual([9999]);
  });

  it("preselects the last played, then keeps what was chosen", () => {
    expect(selectRun(list, 0)).toBe(4);
    expect(selectRun(list, 1)).toBe(1);
    expect(selectRun(list, 6)).toBe(6); // the new run, also when it failed to build
    expect(selectRun(list, 42)).toBe(4);
    expect(selectRun({ runs: [], last: 1 }, 0)).toBe(1);
  });

  it("brings back a run's mode and enemy HP", () => {
    expect(restoreRun(list, 4, s)).toEqual({ gameCopy: "random_both", randomHp: "own" });
    expect(restoreRun(list, 1, { gameCopy: "random_both", randomHp: "own" })).toEqual({ gameCopy: "random", randomHp: "own" });
    expect(restoreRun(list, 5, s)).toEqual(s);
    expect(restoreRun(list, 6, s)).toEqual(s);
  });

  it("keeps the Game just chosen and brings back only the HP", () => {
    expect(restoreRun(list, 4, s, true)).toEqual({ gameCopy: "random_enemies", randomHp: "own" });
    expect(restoreRun(list, 1, s, true)).toEqual(s);
  });
});
