import { useEffect, useState } from "react";
import { Link } from "react-router";
import { url } from "../../api/client";
import type { DocumentDetail } from "../../api/schemas";
import { StatusPill } from "../../components/StatusPill";
import { failureReason, stage, untilNext, type Stage } from "../../lib/processing";

const STEPS: { key: string; title: string; detail: string }[] = [
  { key: "stored", title: "Stored", detail: "Re-encoded like the evaluation pages" },
  { key: "read", title: "Read twice", detail: "Two independent passes by the model" },
  { key: "check", title: "Checked", detail: "Found on the page by OCR, totals recomputed" },
  { key: "score", title: "Scored", detail: "Every field gets a calibrated confidence" },
];

function stepState(index: number, current: Stage): "done" | "active" | "todo" | "failed" {
  if (index === 0) return "done";
  if (current === "failed") return index === 1 ? "failed" : "todo";
  if (current === "reading") return "active";
  return "todo";
}

function useNow(enabled: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!enabled) return;
    const timer = window.setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      window.clearInterval(timer);
    };
  }, [enabled]);
  return now;
}

/** A document that has not been read yet, is being read, or could not be read. */
export function ReadingState({ document }: { document: DocumentDetail }) {
  const current = stage(document.status, document.job);
  const now = useNow(current === "retrying");
  const job = document.job;
  const headline = {
    waiting: "Waiting for a worker",
    reading: "Reading the page",
    retrying: "Trying again shortly",
    failed: "This page could not be read",
  }[current];

  return (
    <section className="workbench reading" aria-labelledby="doc-title">
      <header className="workbench-head">
        <div className="workbench-title">
          <Link to="/?show=all" className="back">
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <path d="M12 4l-6 6 6 6" />
            </svg>
            Queue
          </Link>
          <h1 id="doc-title">{document.reference}</h1>
          <StatusPill status={document.status} />
        </div>
      </header>
      <div className="reading-grid">
        <figure className={`reading-page${current === "failed" ? "" : " is-scanning"}`}>
          <img
            src={url(document.page.image_url)}
            alt={`Page 1 of ${document.reference}`}
            width={document.page.width}
            height={document.page.height}
          />
          {current !== "failed" && <span className="scanline" aria-hidden="true" />}
        </figure>
        <div className="reading-side">
          <div className="reading-status" role="status" aria-live="polite">
            <h2>{headline}</h2>
            {current === "waiting" && (
              <p className="muted">
                Queued. A worker picks it up within seconds when one is running (
                <code>python -m fieldwise.jobs</code>).
              </p>
            )}
            {current === "reading" && (
              <p className="muted">This usually takes a few seconds per page.</p>
            )}
            {current === "retrying" && job && (
              <p className="muted">
                {failureReason(job.last_error)} Attempt {job.attempts} of {job.max_attempts} failed;
                the next one starts {untilNext(job.next_attempt_at, now) ?? "soon"}.
              </p>
            )}
            {current === "failed" && (
              <p>
                {failureReason(job?.last_error)}
                {job && ` It was tried ${job.attempts} ${job.attempts === 1 ? "time" : "times"}.`}
              </p>
            )}
          </div>
          <ol className="steps">
            {STEPS.map((s, i) => {
              const state = stepState(i, current);
              return (
                <li key={s.key} className={`step step-${state}`}>
                  <span className="step-mark" aria-hidden="true" />
                  <span>
                    <strong>{s.title}</strong>
                    <span className="muted">{s.detail}</span>
                  </span>
                  <span className="visually-hidden">
                    {
                      { done: "done", active: "in progress", todo: "to do", failed: "failed" }[
                        state
                      ]
                    }
                  </span>
                </li>
              );
            })}
          </ol>
          {current === "failed" && (
            <Link className="button" to="/">
              Back to the queue
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}
