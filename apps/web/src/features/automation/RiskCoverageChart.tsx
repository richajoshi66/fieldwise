import { useState, type PointerEvent } from "react";
import type { CurvePoint } from "../../api/schemas";
import { percent } from "../../lib/format";
import { byCoverage, pointAt } from "../../lib/policy";
import { useWidth } from "../../lib/useWidth";

interface Props {
  validation: readonly CurvePoint[];
  test: readonly CurvePoint[];
  target: number;
  threshold: number | null;
}

const HEIGHT = 300;
const PAD = { top: 16, right: 20, bottom: 44, left: 52 };

function stepPath(points: CurvePoint[], x: (v: number) => number, y: (v: number) => number) {
  return points
    .map((p, i) => `${i ? "L" : "M"}${x(p.coverage).toFixed(1)},${y(p.accuracy).toFixed(1)}`)
    .join("");
}

function nearest(points: CurvePoint[], coverage: number): CurvePoint | undefined {
  return points.reduce<CurvePoint | undefined>(
    (best, p) =>
      !best || Math.abs(p.coverage - coverage) < Math.abs(best.coverage - coverage) ? p : best,
    undefined,
  );
}

/**
 * Risk-coverage, drawn as accuracy against coverage: how accurate the accepted
 * fields are for each share of fields accepted. One axis, two curves: where
 * the threshold is chosen (validation) and what it achieved (held-out test).
 */
export function RiskCoverageChart({ validation, test, target, threshold }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const v = byCoverage(validation);
  const t = byCoverage(test);
  const lowest = Math.min(...v.map((p) => p.accuracy), ...t.map((p) => p.accuracy), target);
  const yMin = Math.max(0, Math.floor(lowest * 50) / 50 - 0.01);
  const inner = { w: Math.max(width - PAD.left - PAD.right, 50), h: HEIGHT - PAD.top - PAD.bottom };
  const x = (c: number) => PAD.left + c * inner.w;
  const y = (a: number) => PAD.top + (1 - (a - yMin) / (1 - yMin)) * inner.h;

  const yTicks: number[] = [];
  const step = 1 - yMin > 0.12 ? 0.04 : 0.02;
  for (let a = Math.ceil(yMin / step) * step; a <= 1.0001; a += step) yTicks.push(a);
  const xTicks = [0, 0.25, 0.5, 0.75, 1];

  const promised = threshold === null ? null : pointAt(validation, threshold);
  const measured = threshold === null ? null : pointAt(test, threshold);
  // Keep the two direct labels apart when the points are close.
  let promisedY = promised ? y(promised.accuracy) : 0;
  let measuredY = measured ? y(measured.accuracy) : 0;
  if (promised && measured && Math.abs(promisedY - measuredY) < 18) {
    const mid = (promisedY + measuredY) / 2;
    const up = promised.accuracy >= measured.accuracy;
    promisedY = mid + (up ? -9 : 9);
    measuredY = mid + (up ? 9 : -9);
  }
  const labelLeft = (c: number) => x(c) > PAD.left + inner.w * 0.7;

  function onMove(event: PointerEvent<SVGRectElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const c = (event.clientX - box.left) / box.width;
    setHover(Math.max(0, Math.min(1, c)));
  }
  const hv = hover === null ? undefined : nearest(v, hover);
  const ht = hover === null ? undefined : nearest(t, hover);

  return (
    <figure className="chart" aria-labelledby="chart-caption">
      <figcaption id="chart-caption" className="chart-head">
        <span className="chart-title">Accuracy of accepted fields, by share accepted</span>
        <ul className="legend">
          <li>
            <span className="swatch line-validation" aria-hidden="true" /> Validation: where the
            threshold is chosen
          </li>
          <li>
            <span className="swatch line-test" aria-hidden="true" /> Held-out test: what it achieved
          </li>
          <li>
            <span className="swatch line-target" aria-hidden="true" /> Target
          </li>
        </ul>
      </figcaption>
      <div ref={ref} className="chart-body">
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label="Risk-coverage chart; the table below has the numbers"
        >
          <g className="grid">
            {yTicks.map((a) => (
              <g key={a}>
                <line x1={PAD.left} x2={PAD.left + inner.w} y1={y(a)} y2={y(a)} />
                <text x={PAD.left - 8} y={y(a)} dy="0.32em" textAnchor="end">
                  {percent(a, 0)}
                </text>
              </g>
            ))}
            {xTicks.map((c) => (
              <text key={c} x={x(c)} y={HEIGHT - PAD.bottom + 18} textAnchor="middle">
                {percent(c, 0)}
              </text>
            ))}
            <text
              className="axis-title"
              x={PAD.left + inner.w / 2}
              y={HEIGHT - 6}
              textAnchor="middle"
            >
              Fields accepted automatically
            </text>
          </g>
          <line
            className="target-line"
            x1={PAD.left}
            x2={PAD.left + inner.w}
            y1={y(target)}
            y2={y(target)}
          />
          <path className="curve curve-validation" d={stepPath(v, x, y)} />
          <path className="curve curve-test" d={stepPath(t, x, y)} />
          {promised && (
            <line
              className="operating-guide"
              x1={x(promised.coverage)}
              x2={x(promised.coverage)}
              y1={y(promised.accuracy)}
              y2={PAD.top + inner.h}
            />
          )}
          {measured && (
            <g className="marker marker-test">
              <circle cx={x(measured.coverage)} cy={y(measured.accuracy)} r="5.5" />
              <text
                x={x(measured.coverage) + (labelLeft(measured.coverage) ? -10 : 10)}
                y={measuredY}
                dy="0.32em"
                textAnchor={labelLeft(measured.coverage) ? "end" : "start"}
              >
                measured {percent(measured.accuracy)} · {percent(measured.coverage, 0)} accepted
              </text>
            </g>
          )}
          {promised && (
            <g className="marker marker-validation">
              <circle cx={x(promised.coverage)} cy={y(promised.accuracy)} r="5.5" />
              <text
                x={x(promised.coverage) + (labelLeft(promised.coverage) ? -10 : 10)}
                y={promisedY}
                dy="0.32em"
                textAnchor={labelLeft(promised.coverage) ? "end" : "start"}
              >
                promised {percent(promised.accuracy)}
              </text>
            </g>
          )}
          {hover !== null && hv && ht && (
            <g className="crosshair">
              <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + inner.h} />
              <circle className="dot-validation" cx={x(hv.coverage)} cy={y(hv.accuracy)} r="3.5" />
              <circle className="dot-test" cx={x(ht.coverage)} cy={y(ht.accuracy)} r="3.5" />
            </g>
          )}
          <rect
            className="hit"
            x={PAD.left}
            y={PAD.top}
            width={inner.w}
            height={inner.h}
            onPointerMove={onMove}
            onPointerLeave={() => {
              setHover(null);
            }}
          />
        </svg>
        {hover !== null && hv && ht && (
          <div
            className="tooltip"
            style={{
              left: Math.min(x(hover) + 12, width - 210),
              top: PAD.top + 8,
            }}
          >
            <p>
              Threshold <strong>{percent(hv.threshold, 1)}</strong>
            </p>
            <p>
              <span className="swatch line-validation" /> {percent(hv.accuracy)} right ·{" "}
              {percent(hv.coverage, 0)} accepted
            </p>
            <p>
              <span className="swatch line-test" /> {percent(ht.accuracy)} right ·{" "}
              {percent(ht.coverage, 0)} accepted
            </p>
          </div>
        )}
      </div>
      <details className="chart-table">
        <summary>Show the numbers</summary>
        <div className="table-scroll">
          <table>
            <caption className="visually-hidden">Validation and test curve points</caption>
            <thead>
              <tr>
                <th scope="col">Curve</th>
                <th scope="col">Threshold</th>
                <th scope="col">Accepted</th>
                <th scope="col">Accuracy</th>
              </tr>
            </thead>
            <tbody>
              {[
                ...validation.map((p) => ["Validation", p] as const),
                ...test.map((p) => ["Test", p] as const),
              ].map(([name, p]) => (
                <tr key={`${name}-${p.threshold}`}>
                  <td>{name}</td>
                  <td>{percent(p.threshold, 2)}</td>
                  <td>{percent(p.coverage)}</td>
                  <td>{percent(p.accuracy, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
