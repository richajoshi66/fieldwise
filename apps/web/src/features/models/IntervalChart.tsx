import { useState } from "react";
import type { Leaderboard, LeaderboardRow } from "../../api/schemas";
import { percent } from "../../lib/format";
import { accuracyDomain, money, ticks } from "../../lib/leaderboard";
import { useWidth } from "../../lib/useWidth";

const ROW = 34;
const GROUP_GAP = 18;
const GROUP_HEAD = 26;
const PAD = { top: 8, right: 24, bottom: 40, left: 132 };

interface Placed {
  dataset: Leaderboard["datasets"][number];
  row: LeaderboardRow;
  y: number;
}

/**
 * Field accuracy per model and dataset: a dot for the measured rate and a bar
 * for its 95% interval. Overlapping bars mean the data cannot tell the models
 * apart. Models not run yet keep their row, so the gap is visible.
 */
export function IntervalChart({ board, models }: { board: Leaderboard; models: string[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<Placed | null>(null);
  const all = board.datasets.flatMap((d) => d.rows);
  // The legend names only models with marks; the rest say "not run yet" in place.
  const measured = models.filter((m) => all.some((r) => r.model === m && r.status === "measured"));
  const domain = accuracyDomain(all);
  const inner = Math.max(width - PAD.left - PAD.right, 80);
  const x = (v: number) => PAD.left + ((v - domain[0]) / (domain[1] - domain[0])) * inner;

  const placed: Placed[] = [];
  const groups: { label: string; y: number }[] = [];
  let y = PAD.top;
  for (const dataset of board.datasets) {
    groups.push({ label: dataset.label, y });
    y += GROUP_HEAD;
    for (const row of dataset.rows) {
      placed.push({ dataset, row, y: y + ROW / 2 });
      y += ROW;
    }
    y += GROUP_GAP;
  }
  const height = y - GROUP_GAP + PAD.bottom;
  const plotBottom = height - PAD.bottom;
  // The value sits right of the interval, or left of it when there is no room.
  const valueLabel = (low: number, high: number) =>
    high + 64 > PAD.left + inner
      ? { x: low - 10, textAnchor: "end" as const }
      : { x: high + 10, textAnchor: "start" as const };
  const series = (model: string) => `series-${Math.max(0, models.indexOf(model)) % 4}`;

  return (
    <figure className="chart interval-chart" aria-labelledby="interval-caption">
      <figcaption id="interval-caption" className="chart-head">
        <span className="chart-title">
          Field accuracy on held-out test pages, with 95% interval
        </span>
        <ul className="legend">
          {measured.map((m) => (
            <li key={m}>
              <span className={`swatch dot ${series(m)}`} aria-hidden="true" /> {m}
            </li>
          ))}
        </ul>
      </figcaption>
      <div ref={ref} className="chart-body">
        <svg
          width={width}
          height={height}
          role="img"
          aria-label="Field accuracy by model and dataset; the table below has the numbers"
        >
          <g className="grid">
            {ticks(domain).map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={PAD.top} y2={plotBottom} />
                <text x={x(t)} y={plotBottom + 18} textAnchor="middle">
                  {percent(t, 0)}
                </text>
              </g>
            ))}
            <text
              className="axis-title"
              x={PAD.left + inner / 2}
              y={height - 4}
              textAnchor="middle"
            >
              Fields right, of all fields scored
            </text>
          </g>
          {groups.map((g) => (
            <text key={g.label} className="group-label" x={0} y={g.y + 14}>
              {g.label}
            </text>
          ))}
          {placed.map((p) => {
            const { row } = p;
            const key = `${p.dataset.key}-${row.model}`;
            const active = hover?.dataset.key === p.dataset.key && hover.row.model === row.model;
            return (
              <g
                key={key}
                className={`interval ${series(row.model)}${active ? " is-active" : ""}`}
                onPointerEnter={() => {
                  setHover(p);
                }}
                onPointerLeave={() => {
                  setHover(null);
                }}
              >
                <rect
                  className="hit"
                  x={0}
                  y={p.y - ROW / 2}
                  width={PAD.left + inner + PAD.right}
                  height={ROW}
                />
                <text className="row-label" x={12} y={p.y} dy="0.32em">
                  {row.model}
                </text>
                {row.status === "measured" &&
                row.field_accuracy !== null &&
                row.field_accuracy_low !== null &&
                row.field_accuracy_high !== null ? (
                  <>
                    <line
                      className="interval-bar"
                      x1={x(row.field_accuracy_low)}
                      x2={x(row.field_accuracy_high)}
                      y1={p.y}
                      y2={p.y}
                    />
                    <circle className="interval-dot" cx={x(row.field_accuracy)} cy={p.y} r="6" />
                    <text
                      className="interval-value"
                      {...valueLabel(x(row.field_accuracy_low), x(row.field_accuracy_high))}
                      y={p.y}
                      dy="0.32em"
                    >
                      {percent(row.field_accuracy)}
                    </text>
                  </>
                ) : (
                  <>
                    <line
                      className="interval-missing"
                      x1={PAD.left}
                      x2={PAD.left + inner}
                      y1={p.y}
                      y2={p.y}
                    />
                    <text className="interval-pending" x={PAD.left + 8} y={p.y - 8}>
                      not run yet
                    </text>
                  </>
                )}
              </g>
            );
          })}
        </svg>
        {hover && (
          <div
            className="tooltip"
            style={{ left: Math.min(PAD.left + 12, width - 230), top: hover.y + 18 }}
          >
            <p>
              <strong>{hover.row.model}</strong> · {hover.row.provider_model}
            </p>
            {hover.row.status === "measured" && hover.row.field_accuracy !== null ? (
              <>
                <p>
                  {percent(hover.row.field_accuracy)} right (
                  {percent(hover.row.field_accuracy_low ?? 0)} to{" "}
                  {percent(hover.row.field_accuracy_high ?? 0)})
                </p>
                <p>
                  {hover.row.fields_scored} fields ·{" "}
                  {money(hover.row.pipeline_cost_per_1000_documents)} per 1,000 pages
                </p>
              </>
            ) : (
              <p>Not run on this dataset yet.</p>
            )}
          </div>
        )}
      </div>
    </figure>
  );
}
