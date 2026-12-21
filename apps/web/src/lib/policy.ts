// The same rules as fieldwise.pipeline.policy, so the slider previews exactly
// what the server will do when the target is applied.
import type { CurvePoint } from "../api/schemas";

/** The lowest threshold whose accepted validation fields reach `target`, or null. */
export function thresholdFor(validation: readonly CurvePoint[], target: number): number | null {
  const reached = validation.filter((p) => p.accuracy >= target).map((p) => p.threshold);
  return reached.length ? Math.min(...reached) : null;
}

/** The curve point a threshold lands on: the last group it still accepts. */
export function pointAt(curve: readonly CurvePoint[], threshold: number): CurvePoint {
  const accepted = curve.filter((p) => p.threshold >= threshold);
  if (!accepted.length) return { threshold, coverage: 0, accuracy: 1 };
  return accepted.reduce((a, b) => (b.threshold < a.threshold ? b : a));
}

/** Stored confidences have four places; the server compares them that way. */
export function round4(value: number): number {
  return Math.round(value * 10_000) / 10_000;
}

/** How many open fields a threshold would accept; `ascending` must be sorted. */
export function acceptedCount(ascending: readonly number[], threshold: number): number {
  const t = round4(threshold);
  let lo = 0;
  let hi = ascending.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if ((ascending[mid] ?? 0) < t) lo = mid + 1;
    else hi = mid;
  }
  return ascending.length - lo;
}

/** Points sorted by coverage, for drawing a curve left to right. */
export function byCoverage(curve: readonly CurvePoint[]): CurvePoint[] {
  return [...curve].sort((a, b) => a.coverage - b.coverage || b.threshold - a.threshold);
}
