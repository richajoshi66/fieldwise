import { useEffect, useRef, useState } from "react";
import type { Field } from "../../api/schemas";
import { StatusPill } from "../../components/StatusPill";
import { shown } from "../../lib/format";
import { ConfidenceGauge } from "./ConfidenceGauge";

export interface Conflict {
  current: Field;
  attempted: { action: "confirm" | "correct"; value?: string | null };
}

interface Props {
  field: Field;
  active: boolean;
  editing: boolean;
  busy: boolean;
  threshold: number | null;
  revealKey: boolean;
  conflict: Conflict | undefined;
  onActivate: () => void;
  onConfirm: () => void;
  onEdit: () => void;
  onCancelEdit: () => void;
  onCorrect: (value: string | null) => void;
  onKeepTheirs: () => void;
  onApplyMine: () => void;
}

function Signal({ ok, yes, no }: { ok: boolean | null; yes: string; no: string }) {
  if (ok === null) return null;
  return (
    <li className={`signal ${ok ? "is-ok" : "is-doubt"}`}>
      <svg viewBox="0 0 12 12" aria-hidden="true">
        {ok ? <path d="M2 6.5l2.5 2.5L10 3.5" /> : <path d="M3 3l6 6M9 3l-6 6" />}
      </svg>
      {ok ? yes : no}
    </li>
  );
}

function Editor({
  field,
  onCancel,
  onSave,
}: {
  field: Field;
  onCancel: () => void;
  onSave: (value: string | null) => void;
}) {
  const [value, setValue] = useState(field.value ?? "");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);
  return (
    <form
      className="editor"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(value.trim() === "" ? null : value.trim());
      }}
    >
      <label className="visually-hidden" htmlFor={`edit-${field.name}`}>
        Correct value for {field.label}
      </label>
      <input
        id={`edit-${field.name}`}
        ref={input}
        value={value}
        autoComplete="off"
        spellCheck={false}
        onChange={(e) => {
          setValue(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            onCancel();
          }
        }}
      />
      <button type="submit" className="button button-primary">
        Save <kbd>Enter</kbd>
      </button>
      <button
        type="button"
        className="button"
        onClick={() => {
          onSave(null);
        }}
      >
        Not printed
      </button>
      <button type="button" className="button button-ghost" onClick={onCancel}>
        Cancel <kbd>Esc</kbd>
      </button>
    </form>
  );
}

export function FieldRow(props: Props) {
  const { field, active, editing, threshold, conflict } = props;
  const row = useRef<HTMLElement>(null);
  const s = field.signals;

  useEffect(() => {
    if (active && !editing) {
      row.current?.focus({ preventScroll: true });
      row.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [active, editing]);

  const open = field.status === "needs_review";
  // Settled fields stay out of the way until selected; doubtful ones always show their evidence.
  const compact = !active && !open && !conflict;
  return (
    <article
      ref={row}
      className={`field-row status-${field.status}${active ? " is-active" : ""}${
        compact ? " is-compact" : ""
      }`}
      tabIndex={active ? 0 : -1}
      aria-current={active ? "true" : undefined}
      aria-labelledby={`label-${field.name}`}
      onClick={props.onActivate}
      onFocus={() => {
        if (!active) props.onActivate();
      }}
    >
      <header className="field-head">
        <h3 id={`label-${field.name}`}>{field.label}</h3>
        <StatusPill status={field.status} />
      </header>
      {editing ? (
        <Editor field={field} onCancel={props.onCancelEdit} onSave={props.onCorrect} />
      ) : (
        <p className={`field-value${field.value === null ? " is-absent" : ""}`}>
          {shown(field.value)}
          {field.status === "corrected" && field.extracted_value !== field.value && (
            <span className="was">was {shown(field.extracted_value)}</span>
          )}
        </p>
      )}
      <ConfidenceGauge confidence={field.confidence} threshold={threshold} />
      <ul className="signals" aria-label="Evidence" hidden={compact}>
        <Signal ok={s.agrees} yes="Read the same twice" no="Two readings disagree" />
        <Signal
          ok={s.present ? s.grounded : null}
          yes="Found on the page"
          no="Not found on the page"
        />
        <Signal
          ok={s.validator === "none" ? null : s.validator === "pass"}
          yes="Arithmetic adds up"
          no="Arithmetic does not add up"
        />
        {!s.page_readable && <Signal ok={false} yes="" no="Page hard to read" />}
      </ul>
      {props.revealKey && field.answer_key !== null && (
        <p className={`answer-key ${field.matches_answer_key ? "is-right" : "is-wrong"}`}>
          <span className="muted">Answer key</span>{" "}
          <strong>{field.answer_key.length ? field.answer_key.join(" or ") : "Not printed"}</strong>{" "}
          {field.matches_answer_key ? "· matches" : "· does not match"}
        </p>
      )}
      {conflict && (
        <div className="conflict" role="alert">
          <p>
            <strong>Someone else got here first.</strong> They left it as “
            {shown(conflict.current.value)}” ({conflict.current.status.replace("_", " ")}). Your
            change was not saved.
          </p>
          <div className="conflict-actions">
            <button type="button" className="button" onClick={props.onKeepTheirs}>
              Keep theirs
            </button>
            <button type="button" className="button button-primary" onClick={props.onApplyMine}>
              Apply mine
            </button>
          </div>
        </div>
      )}
      {active && !editing && !conflict && (
        <div className="field-actions">
          <button
            type="button"
            className={`button${open ? " button-primary" : ""}`}
            disabled={props.busy}
            onClick={(e) => {
              e.stopPropagation();
              props.onConfirm();
            }}
          >
            {open ? "Accept" : "Confirm"} <kbd>Enter</kbd>
          </button>
          <button
            type="button"
            className="button"
            disabled={props.busy}
            onClick={(e) => {
              e.stopPropagation();
              props.onEdit();
            }}
          >
            Correct <kbd>E</kbd>
          </button>
        </div>
      )}
    </article>
  );
}
