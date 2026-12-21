import { useRef, useState, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { useDocuments, useMetrics, type QueueFilter } from "../../api/hooks";
import { Failure, Loading } from "../../components/States";
import { StatusBar, StatusLegend } from "../../components/StatusBar";
import { StatusPill } from "../../components/StatusPill";
import { count, percent } from "../../lib/format";

const FILTERS: { value: QueueFilter; label: string }[] = [
  { value: "needs_review", label: "Needs review" },
  { value: "completed", label: "Completed" },
  { value: "all", label: "All" },
];

function Overview() {
  const metrics = useMetrics();
  const all = metrics.data ?? [];
  if (!all.length) return null;
  const sum = (pick: (m: (typeof all)[number]) => number) => all.reduce((s, m) => s + pick(m), 0);
  const documents = sum((m) => m.documents);
  const straight = sum((m) => m.straight_through);
  const automated = sum((m) => m.fields.auto_accepted);
  const fields = sum(
    (m) => m.fields.auto_accepted + m.fields.needs_review + m.fields.confirmed + m.fields.corrected,
  );
  const waiting = sum((m) => m.fields.needs_review);
  const checked = sum((m) => m.answer_key.auto_accepted_checked);
  const right = sum((m) => m.answer_key.auto_accepted_right);
  return (
    <dl className="kpis">
      <div className="kpi kpi-lead">
        <dt>Straight through</dt>
        <dd>
          <span className="kpi-value">{percent(documents ? straight / documents : 0, 0)}</span>
          <span className="kpi-note">
            {straight} of {count(documents, "document")} needed nobody
          </span>
        </dd>
      </div>
      <div className="kpi">
        <dt>Fields automated</dt>
        <dd>
          <span className="kpi-value">{percent(fields ? automated / fields : 0)}</span>
          <span className="kpi-note">{count(automated, "field")} accepted without review</span>
        </dd>
      </div>
      <div className="kpi">
        <dt>Waiting for a person</dt>
        <dd>
          <span className="kpi-value">{waiting}</span>
          <span className="kpi-note">fields below the confidence threshold</span>
        </dd>
      </div>
      {checked > 0 && (
        <div className="kpi">
          <dt>Automated and right</dt>
          <dd>
            <span className="kpi-value">{percent(right / checked)}</span>
            <span className="kpi-note">
              checked against the dataset’s answer key ({right} of {checked})
            </span>
          </dd>
        </div>
      )}
    </dl>
  );
}

export function QueuePage() {
  const [params, setParams] = useSearchParams();
  const filter = (params.get("show") as QueueFilter | null) ?? "needs_review";
  const documents = useDocuments(filter);
  const list = useRef<HTMLOListElement>(null);
  const [focused, setFocused] = useState(0);

  const [shownFilter, setShownFilter] = useState(filter);
  if (shownFilter !== filter) {
    setShownFilter(filter);
    setFocused(0);
  }

  function onListKey(event: KeyboardEvent<HTMLOListElement>) {
    const links = list.current?.querySelectorAll<HTMLAnchorElement>("a.queue-row");
    if (!links?.length) return;
    const move = { j: 1, ArrowDown: 1, k: -1, ArrowUp: -1 }[event.key];
    if (move === undefined) return;
    event.preventDefault();
    const next = Math.max(0, Math.min(links.length - 1, focused + move));
    setFocused(next);
    links[next]?.focus();
  }

  return (
    <section className="page" aria-labelledby="queue-title">
      <header className="page-head">
        <div>
          <h1 id="queue-title">Review queue</h1>
          <p className="lead">
            Every field gets a calibrated confidence. Fields above the threshold go straight
            through; only the doubtful ones wait here.
          </p>
        </div>
      </header>
      <Overview />
      <div className="queue-tools">
        <div className="segmented" role="radiogroup" aria-label="Show documents">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              role="radio"
              aria-checked={filter === f.value}
              onClick={() => {
                setParams(f.value === "needs_review" ? {} : { show: f.value });
              }}
            >
              {f.label}
            </button>
          ))}
        </div>
        <StatusLegend />
      </div>
      {documents.isPending && <Loading label="Loading documents" />}
      {documents.isError && (
        <Failure error={documents.error} retry={() => void documents.refetch()} />
      )}
      {documents.data && documents.data.items.length === 0 && (
        <div className="empty-state">
          <h2>{filter === "needs_review" ? "Nothing waits for review" : "No documents"}</h2>
          <p>
            {filter === "needs_review"
              ? "Every field is either automated or reviewed."
              : "Upload a page, or seed the demo data: uv run python -m evals.seed_demo"}
          </p>
        </div>
      )}
      {documents.data && documents.data.items.length > 0 && (
        <>
          <p className="queue-count">
            {count(documents.data.total, "document")}
            {filter === "needs_review" && ", least confident first"}
          </p>
          <ol className="queue" ref={list} onKeyDown={onListKey} aria-label="Documents">
            {documents.data.items.map((d, i) => (
              <li key={d.id} style={{ "--i": Math.min(i, 20) } as React.CSSProperties}>
                <Link
                  to={`/documents/${d.id}`}
                  className="queue-row"
                  tabIndex={i === focused ? 0 : -1}
                  onFocus={() => {
                    setFocused(i);
                  }}
                >
                  <span className="queue-ref">
                    <strong>{d.reference}</strong>
                    <span className="muted">{d.document_type.replaceAll("_", " ")}</span>
                  </span>
                  {d.fields_total === 0 ? (
                    <span
                      className={`status-bar status-bar-${d.status === "failed" ? "failed" : "reading"}`}
                      aria-hidden="true"
                    />
                  ) : (
                    <StatusBar document={d} />
                  )}
                  <span className="queue-open">
                    {d.fields_total === 0 ? (
                      <StatusPill status={d.status} />
                    ) : d.needs_review > 0 ? (
                      <>
                        <strong>{d.needs_review}</strong> to review
                      </>
                    ) : (
                      <StatusPill status="completed" />
                    )}
                  </span>
                  <span className="queue-low">
                    {d.fields_total > 0 && (
                      <>
                        <span className="muted">lowest</span> {percent(d.lowest_confidence, 0)}
                      </>
                    )}
                  </span>
                </Link>
              </li>
            ))}
          </ol>
          <p className="hint">
            <kbd>J</kbd> <kbd>K</kbd> move · <kbd>Enter</kbd> open
          </p>
        </>
      )}
    </section>
  );
}
