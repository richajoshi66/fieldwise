import { describe, expect, it } from "vitest";
import { accuracyDomain, modelOrder, money, ticks, type RowLike } from "./leaderboard";

const row = (model: string, low: number | null = null): RowLike => ({
  model,
  status: low === null ? "not_run" : "measured",
  field_accuracy: low === null ? null : low + 0.01,
  field_accuracy_low: low,
  field_accuracy_high: low === null ? null : low + 0.02,
});

describe("modelOrder", () => {
  it("keeps the catalogue order across datasets", () => {
    const datasets = [
      { rows: [row("extract.fast", 0.9), row("extract.strong")] },
      { rows: [row("extract.fast", 0.8), row("extract.strong")] },
    ];
    expect(modelOrder(datasets)).toEqual(["extract.fast", "extract.strong"]);
  });
});

describe("accuracyDomain", () => {
  it("starts just below the lowest interval, on a 5-point step", () => {
    expect(accuracyDomain([row("a", 0.852), row("b", 0.972)])).toEqual([0.8, 1]);
    expect(accuracyDomain([row("a", 0.972)])).toEqual([0.95, 1]);
  });

  it("has a default when nothing was measured", () => {
    expect(accuracyDomain([row("a")])).toEqual([0.8, 1]);
  });
});

describe("ticks", () => {
  it("chooses a step that suits the span", () => {
    expect(ticks([0.8, 1])).toEqual([0.8, 0.85, 0.9, 0.95, 1]);
    expect(ticks([0.95, 1])).toEqual([0.96, 0.98, 1]);
    expect(ticks([0.5, 1])).toEqual([0.5, 0.6, 0.7, 0.8, 0.9, 1]);
  });
});

describe("money", () => {
  it("shows cents below ten dollars and whole dollars above", () => {
    expect(money(0.824)).toBe("$0.82");
    expect(money(12.4)).toBe("$12");
    expect(money(null)).toBe("—");
  });
});
