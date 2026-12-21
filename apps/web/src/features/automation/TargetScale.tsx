import { percent } from "../../lib/format";

interface Props {
  min: number;
  max: number;
  reachable: number;
  value: number;
  applied: number;
  onChange: (value: number) => void;
}

/**
 * The accuracy target as one long scale. A native range input covers the whole
 * ruler, so dragging, arrow keys and screen readers all work; the ruler, the
 * zone no threshold can reach, the applied mark and the pointer are drawn under it.
 */
export function TargetScale({ min, max, reachable, value, applied, onChange }: Props) {
  const at = (v: number) => `${((v - min) / (max - min)) * 100}%`;
  const ticks: number[] = [];
  for (let t = Math.ceil(min * 200) / 200; t <= max + 1e-9; t += 0.005) {
    ticks.push(Math.round(t * 1000) / 1000);
  }
  const isMajor = (t: number) => Math.abs(t * 100 - Math.round(t * 100)) < 1e-6;
  return (
    <div className="scale">
      <div className="scale-ruler" aria-hidden="true">
        <span className="scale-unreachable" style={{ left: at(reachable), right: 0 }} />
        {ticks.map((t) => (
          <span
            key={t}
            className={`scale-tick${isMajor(t) ? " is-major" : ""}`}
            style={{ left: at(t) }}
          />
        ))}
        {ticks.filter(isMajor).map((t) => (
          <span key={t} className="scale-label" style={{ left: at(t) }}>
            {Math.round(t * 100)}%
          </span>
        ))}
        {Math.abs(applied - value) > 1e-9 && (
          <span className="scale-applied" style={{ left: at(applied) }} />
        )}
        <span className="scale-pointer" style={{ left: at(value) }}>
          <span className="scale-pointer-head" />
          <span className="scale-pointer-line" />
        </span>
      </div>
      <input
        className="scale-input"
        type="range"
        min={min}
        max={max}
        step={0.001}
        value={value}
        aria-label="Accuracy target for automatically accepted fields"
        aria-valuetext={`${percent(value)} target`}
        onChange={(e) => {
          onChange(Math.min(Number(e.target.value), reachable));
        }}
      />
      <div className="scale-ends" aria-hidden="true">
        <span>← Automate more</span>
        <span className="scale-key">
          <span className="swatch swatch-hatch" /> No threshold reaches this
          {Math.abs(applied - value) > 1e-9 && (
            <>
              <span className="swatch swatch-applied" /> Applied
            </>
          )}
        </span>
        <span>Stricter →</span>
      </div>
    </div>
  );
}
