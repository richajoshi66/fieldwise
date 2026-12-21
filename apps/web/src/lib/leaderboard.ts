// Pure helpers for the model comparison page.

export interface RowLike {
  model: string;
  status: "measured" | "not_run";
  field_accuracy: number | null;
  field_accuracy_low: number | null;
  field_accuracy_high: number | null;
}

/** Models in the order the catalogue lists them, so a model keeps its colour. */
export function modelOrder(datasets: readonly { rows: readonly RowLike[] }[]): string[] {
  const seen: string[] = [];
  for (const d of datasets) for (const r of d.rows) if (!seen.includes(r.model)) seen.push(r.model);
  return seen;
}

/** The accuracy axis: from just below the lowest interval to 100%, in 5-point steps. */
export function accuracyDomain(rows: readonly RowLike[]): [number, number] {
  const lows = rows.map((r) => r.field_accuracy_low).filter((v): v is number => v !== null);
  if (!lows.length) return [0.8, 1];
  const low = Math.floor((Math.min(...lows) - 0.005) * 20) / 20;
  return [Math.max(0, Math.min(low, 0.95)), 1];
}

export function ticks([low, high]: [number, number]): number[] {
  const span = high - low;
  const step = span > 0.3 ? 0.1 : span > 0.12 ? 0.05 : 0.02;
  const out: number[] = [];
  for (let v = Math.ceil(low / step - 1e-9) * step; v <= high + 1e-9; v += step) {
    out.push(Math.round(v * 1000) / 1000);
  }
  return out;
}

/** "$0.82", "$12", or "—" for an unknown cost. */
export function money(value: number | null): string {
  if (value === null) return "—";
  return value < 10 ? `$${value.toFixed(2)}` : `$${Math.round(value).toString()}`;
}
