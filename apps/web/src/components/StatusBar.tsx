import type { DocumentSummary } from "../api/schemas";
import { count } from "../lib/format";

/** One document's fields as a thin segmented bar: automated, waiting, reviewed. */
export function StatusBar({ document }: { document: DocumentSummary }) {
  const reviewed = document.confirmed + document.corrected;
  const parts = [
    { key: "auto", n: document.auto_accepted },
    { key: "review", n: document.needs_review },
    { key: "done", n: reviewed },
  ].filter((p) => p.n > 0);
  const label = [
    count(document.auto_accepted, "field") + " automated",
    `${document.needs_review} waiting for review`,
    `${reviewed} reviewed`,
  ].join(", ");
  return (
    <div className="status-bar" role="img" aria-label={label}>
      {parts.map((p) => (
        <span key={p.key} className={`status-seg seg-${p.key}`} style={{ flexGrow: p.n }} />
      ))}
    </div>
  );
}

export function StatusLegend() {
  return (
    <ul className="legend" aria-label="Bar colours">
      <li>
        <span className="swatch seg-auto" aria-hidden="true" /> Accepted automatically
      </li>
      <li>
        <span className="swatch seg-review" aria-hidden="true" /> Waiting for review
      </li>
      <li>
        <span className="swatch seg-done" aria-hidden="true" /> Reviewed by a person
      </li>
    </ul>
  );
}
