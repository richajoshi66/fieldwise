import { percent } from "../../lib/format";

/** A short ruler: the field's confidence as a fill, the policy threshold as the pointer. */
export function ConfidenceGauge({
  confidence,
  threshold,
}: {
  confidence: number;
  threshold: number | null;
}) {
  const above = threshold === null || confidence >= threshold;
  return (
    <div className="gauge">
      <div
        className="gauge-track"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(confidence * 1000) / 10}
        aria-valuetext={`${percent(confidence)} confidence${
          threshold === null ? "" : `, threshold ${percent(threshold)}`
        }`}
        aria-label="Confidence"
      >
        <span
          className={`gauge-fill${above ? "" : " is-below"}`}
          style={{ width: `${confidence * 100}%` }}
        />
        {[0.25, 0.5, 0.75].map((t) => (
          <span key={t} className="gauge-tick" style={{ left: `${t * 100}%` }} />
        ))}
        {threshold !== null && (
          <span className="gauge-threshold" style={{ left: `${threshold * 100}%` }} />
        )}
      </div>
      <span className="gauge-value">{percent(confidence)}</span>
    </div>
  );
}
