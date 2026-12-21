import { describe, expect, it } from "vitest";
import { acceptedCount, byCoverage, pointAt, round4, thresholdFor } from "./policy";

// Higher thresholds accept fewer fields, more of them right. Mirrors the
// server's tests/unit/test_policy.py so both sides agree on the rule.
const validation = [
  { threshold: 0.2, coverage: 1.0, accuracy: 0.9 },
  { threshold: 0.6, coverage: 0.8, accuracy: 0.96 },
  { threshold: 0.9, coverage: 0.5, accuracy: 0.99 },
];

describe("thresholdFor", () => {
  it.each([
    [0.9, 0.2],
    [0.95, 0.6],
    [0.96, 0.6],
    [0.99, 0.9],
    [0.995, null],
  ])("target %f needs threshold %s", (target, threshold) => {
    expect(thresholdFor(validation, target)).toBe(threshold);
  });
});

describe("pointAt", () => {
  it("lands on the last group a threshold still accepts", () => {
    expect(pointAt(validation, 0.6)).toEqual(validation[1]);
    expect(pointAt(validation, 0.5)).toEqual(validation[1]);
  });

  it("accepts nothing above every point", () => {
    expect(pointAt(validation, 0.95)).toEqual({ threshold: 0.95, coverage: 0, accuracy: 1 });
  });
});

describe("acceptedCount", () => {
  const open = [0.1, 0.3, 0.3, 0.5, 0.9346, 0.97];

  it("counts confidences at or above the threshold", () => {
    expect(acceptedCount(open, 0.3)).toBe(5);
    expect(acceptedCount(open, 0.31)).toBe(3);
    expect(acceptedCount(open, 0)).toBe(6);
    expect(acceptedCount(open, 1)).toBe(0);
    expect(acceptedCount([], 0.5)).toBe(0);
  });

  it("compares at four places, as the database does", () => {
    expect(round4(0.93456)).toBe(0.9346);
    expect(acceptedCount(open, 0.93456)).toBe(2);
  });

  it("agrees with a plain filter for any threshold", () => {
    const sorted = Array.from({ length: 200 }, (_, i) => round4(((i * 7919) % 1000) / 1000)).sort(
      (a, b) => a - b,
    );
    for (let t = 0; t <= 1; t += 0.0137) {
      expect(acceptedCount(sorted, t)).toBe(sorted.filter((c) => c >= round4(t)).length);
    }
  });
});

it("orders a curve left to right by coverage", () => {
  expect(byCoverage(validation).map((p) => p.coverage)).toEqual([0.5, 0.8, 1.0]);
});
