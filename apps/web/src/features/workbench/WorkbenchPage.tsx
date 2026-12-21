import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { isInFlight, ReviewConflict, useDocument, useDocuments, useReview } from "../../api/hooks";
import type { DocumentDetail, Field } from "../../api/schemas";
import { useUi } from "../../app/ui";
import { Failure, Loading } from "../../components/States";
import { StatusPill } from "../../components/StatusPill";
import { count, percent, sentence, shown } from "../../lib/format";
import { clamp, firstFocus, isTyping, nextOpen } from "../../lib/review";
import { FieldRow, type Conflict } from "./FieldRow";
import { PageViewer } from "./PageViewer";
import { ReadingState } from "./ReadingState";

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([k]) => k !== key));
}

function Checks({ document }: { document: DocumentDetail }) {
  if (!document.checks.length) return null;
  return (
    <section className="panel" aria-labelledby="checks-title">
      <h2 id="checks-title">Checks</h2>
      <ul className="checks">
        {document.checks.map((c) => (
          <li key={c.name} className={`check check-${c.status}`}>
            <svg viewBox="0 0 12 12" aria-hidden="true">
              {c.status === "pass" && <path d="M2 6.5l2.5 2.5L10 3.5" />}
              {c.status === "fail" && <path d="M3 3l6 6M9 3l-6 6" />}
              {c.status === "skip" && <path d="M3 6h6" />}
            </svg>
            <span>
              <strong>{sentence(c.name)}</strong>
              <span className="muted">
                {c.status === "skip"
                  ? "not enough fields to check"
                  : c.status === "pass"
                    ? "passes"
                    : "fails"}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Items({ document }: { document: DocumentDetail }) {
  if (!document.items.length) return null;
  const columns = Object.keys(document.items[0] ?? {});
  return (
    <details className="panel items">
      <summary>
        <h2>Line items</h2>
        <span className="muted">{count(document.items.length, "line")}</span>
      </summary>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} scope="col">
                  {sentence(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {document.items.map((item, i) => (
              <tr key={i}>
                {columns.map((c) => {
                  const cell = item[c];
                  return (
                    <td key={c}>
                      {cell === null || cell === undefined
                        ? "—"
                        : typeof cell === "string" || typeof cell === "number"
                          ? cell
                          : JSON.stringify(cell)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Done({ next, reviewed }: { next: string | undefined; reviewed: number }) {
  return (
    <div className="done" role="status">
      <svg viewBox="0 0 48 48" aria-hidden="true" className="done-mark">
        <circle cx="24" cy="24" r="21" />
        <path d="M14 24.5l7 7L34.5 17" />
      </svg>
      <div>
        <h2>Document complete</h2>
        <p className="muted">
          {reviewed ? `${count(reviewed, "field")} reviewed. ` : ""}Every field is accepted or
          corrected.
        </p>
      </div>
      {next && (
        <Link className="button button-primary" to={`/documents/${next}`}>
          Next document <kbd>]</kbd>
        </Link>
      )}
    </div>
  );
}

export function WorkbenchPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const ui = useUi();
  const document = useDocument(id);
  const queue = useDocuments("needs_review");
  const review = useReview();

  const [activeIndex, setActiveIndex] = useState(0);
  const [editing, setEditing] = useState(false);
  const [zoom, setZoom] = useState(true);
  const [allBoxes, setAllBoxes] = useState(false);
  const [conflicts, setConflicts] = useState<Record<string, Conflict>>({});
  const [reviewedHere, setReviewedHere] = useState(0);
  const since = useRef(0);
  const initialised = useRef<string | null>(null);

  const fields = useMemo(() => document.data?.fields ?? [], [document.data]);
  const active: Field | undefined = fields[activeIndex];

  // Start each document on its first doubtful field.
  useEffect(() => {
    if (document.data && initialised.current !== id) {
      initialised.current = id;
      setActiveIndex(firstFocus(document.data.fields));
      setEditing(false);
      setConflicts({});
      setReviewedHere(0);
    }
  }, [document.data, id]);

  useEffect(() => {
    since.current = performance.now();
  }, [activeIndex, id]);

  const queueIds = useMemo(() => queue.data?.items.map((d) => d.id) ?? [], [queue.data]);
  const position = queueIds.indexOf(id);
  const nextDocument = queueIds.find((d, i) => d !== id && (position === -1 || i > position));
  const previousDocument = position > 0 ? queueIds[position - 1] : undefined;

  const submit = useCallback(
    (field: Field, action: "confirm" | "correct", value?: string | null) => {
      if (!document.data) return;
      const secondsSpent = Math.round((performance.now() - since.current) / 100) / 10;
      review.mutate(
        {
          documentId: id,
          field,
          action,
          secondsSpent,
          ...(action === "correct" ? { value: value ?? null } : {}),
        },
        {
          onSuccess: (result) => {
            setEditing(false);
            setReviewedHere((n) => n + 1);
            setConflicts((all) => without(all, field.name));
            const verb = result.field.status === "corrected" ? "Corrected" : "Confirmed";
            ui.announce(`${verb} ${field.label}: ${shown(result.field.value)}.`);
            const updated = fields.map((f) => (f.name === field.name ? result.field : f));
            const index = fields.findIndex((f) => f.name === field.name);
            const next = nextOpen(updated, index);
            if (next !== null) setActiveIndex(next);
          },
          onError: (error) => {
            setEditing(false);
            if (error instanceof ReviewConflict) {
              setConflicts((all) => ({
                ...all,
                [field.name]: {
                  current: error.current,
                  attempted: { action, ...(action === "correct" ? { value: value ?? null } : {}) },
                },
              }));
              ui.announce(`${field.label} was changed by someone else. Your change was not saved.`);
            } else {
              ui.announce(error instanceof Error ? error.message : "The review was not saved.");
            }
          },
        },
      );
    },
    [document.data, fields, id, review, ui],
  );

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isTyping(event) || ui.paletteOpen || ui.helpOpen || !fields.length) return;
      const key = event.key;
      const act = (fn: () => void) => {
        event.preventDefault();
        fn();
      };
      if (key === "j" || key === "ArrowDown") {
        act(() => {
          setActiveIndex((i) => clamp(i + 1, fields.length));
        });
      } else if (key === "k" || key === "ArrowUp") {
        act(() => {
          setActiveIndex((i) => clamp(i - 1, fields.length));
        });
      } else if (key === "n") {
        act(() => {
          const next = nextOpen(fields, activeIndex);
          if (next !== null) setActiveIndex(next);
        });
      } else if ((key === "Enter" || key === "a") && active && !conflicts[active.name]) {
        if (event.target instanceof HTMLButtonElement || event.target instanceof HTMLAnchorElement)
          return;
        act(() => {
          submit(active, "confirm");
        });
      } else if (key === "e" && active) {
        act(() => {
          setEditing(true);
        });
      } else if (key === "z") {
        act(() => {
          setZoom((z) => !z);
        });
      } else if (key === "b") {
        act(() => {
          setAllBoxes((b) => !b);
        });
      } else if (key === "r") {
        act(ui.toggleRevealKey);
      } else if (key === "]" && nextDocument) {
        act(() => void navigate(`/documents/${nextDocument}`));
      } else if (key === "[" && previousDocument) {
        act(() => void navigate(`/documents/${previousDocument}`));
      } else if (key === "Escape" && editing) {
        act(() => {
          setEditing(false);
        });
      }
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, [
    active,
    activeIndex,
    conflicts,
    editing,
    fields,
    navigate,
    nextDocument,
    previousDocument,
    submit,
    ui,
  ]);

  if (document.isPending) return <Loading label="Opening document" />;
  if (document.isError)
    return (
      <section className="page">
        <Failure error={document.error} retry={() => void document.refetch()} />
      </section>
    );

  const detail = document.data;
  if (isInFlight(detail.status) || detail.status === "failed") {
    return <ReadingState document={detail} />;
  }
  const open = detail.fields.filter((f) => f.status === "needs_review").length;

  return (
    <section className="workbench" aria-labelledby="doc-title">
      <header className="workbench-head">
        <div className="workbench-title">
          <Link to="/" className="back">
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <path d="M12 4l-6 6 6 6" />
            </svg>
            Queue
          </Link>
          <h1 id="doc-title">{detail.reference}</h1>
          <StatusPill status={detail.status} />
        </div>
        <div className="workbench-meta">
          <span>
            {open ? (
              <>
                <strong>{open}</strong> of {detail.fields_total} fields need you
              </>
            ) : (
              "Nothing left to review"
            )}
          </span>
          <span className="muted">
            threshold {detail.threshold === null ? "—" : percent(detail.threshold, 2)}
          </span>
          <button
            type="button"
            className="tool"
            aria-pressed={ui.revealKey}
            onClick={ui.toggleRevealKey}
            title="Show the dataset's answer key (R)"
          >
            Answer key <kbd>R</kbd>
          </button>
          <nav className="doc-nav" aria-label="Documents">
            <button
              type="button"
              className="icon-button"
              disabled={!previousDocument}
              aria-label="Previous document"
              title="Previous document ([)"
              onClick={() => previousDocument && void navigate(`/documents/${previousDocument}`)}
            >
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <path d="M12 4l-6 6 6 6" />
              </svg>
            </button>
            <button
              type="button"
              className="icon-button"
              disabled={!nextDocument}
              aria-label="Next document"
              title="Next document (])"
              onClick={() => nextDocument && void navigate(`/documents/${nextDocument}`)}
            >
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <path d="M8 4l6 6-6 6" />
              </svg>
            </button>
          </nav>
        </div>
      </header>
      <div className="workbench-grid">
        <PageViewer
          key={detail.id}
          document={detail}
          active={active}
          zoom={zoom}
          allBoxes={allBoxes}
          onSelect={(name) => {
            setActiveIndex(fields.findIndex((f) => f.name === name));
          }}
          onToggleZoom={() => {
            setZoom((z) => !z);
          }}
          onToggleBoxes={() => {
            setAllBoxes((b) => !b);
          }}
        />
        <div className="workbench-side">
          {open === 0 && <Done next={nextDocument} reviewed={reviewedHere} />}
          <section aria-label="Fields" className="field-list">
            {fields.map((field, index) => (
              <FieldRow
                key={field.name}
                field={field}
                active={index === activeIndex}
                editing={editing && index === activeIndex}
                busy={review.isPending}
                threshold={detail.threshold}
                revealKey={ui.revealKey}
                conflict={conflicts[field.name]}
                onActivate={() => {
                  if (index !== activeIndex) setEditing(false);
                  setActiveIndex(index);
                }}
                onConfirm={() => {
                  submit(field, "confirm");
                }}
                onEdit={() => {
                  setEditing(true);
                }}
                onCancelEdit={() => {
                  setEditing(false);
                }}
                onCorrect={(value) => {
                  submit(field, "correct", value);
                }}
                onKeepTheirs={() => {
                  setConflicts((all) => without(all, field.name));
                }}
                onApplyMine={() => {
                  const conflict = conflicts[field.name];
                  if (!conflict) return;
                  submit(conflict.current, conflict.attempted.action, conflict.attempted.value);
                }}
              />
            ))}
          </section>
          <Checks document={detail} />
          <Items document={detail} />
          <p className="hint">
            <kbd>J</kbd> <kbd>K</kbd> field · <kbd>Enter</kbd> accept · <kbd>E</kbd> correct ·{" "}
            <kbd>N</kbd> next doubtful · <kbd>[</kbd> <kbd>]</kbd> document · <kbd>?</kbd> all keys
          </p>
        </div>
      </div>
    </section>
  );
}
