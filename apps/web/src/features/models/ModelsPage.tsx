import { useState } from "react";
import { useLeaderboard } from "../../api/hooks";
import type { LeaderboardRow } from "../../api/schemas";
import { Failure, Loading } from "../../components/States";
import { percent } from "../../lib/format";
import { modelOrder, money } from "../../lib/leaderboard";
import { IntervalChart } from "./IntervalChart";

function CopyCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="command">
      <code>{command}</code>
      <button
        type="button"
        className="icon-button copy-button"
        aria-label={copied ? "Copied" : "Copy the command"}
        onClick={() => {
          void navigator.clipboard.writeText(command).then(() => {
            setCopied(true);
          });
        }}
      >
        <svg viewBox="0 0 20 20" aria-hidden="true">
          {copied ? (
            <path d="M4 10.5l4 4 8-9" />
          ) : (
            <>
              <rect x="7" y="7" width="9" height="10" rx="2" />
              <path d="M4 13V5a2 2 0 0 1 2-2h7" />
            </>
          )}
        </svg>
      </button>
    </span>
  );
}

function Cells({ row }: { row: LeaderboardRow }) {
  if (row.status === "not_run" || row.field_accuracy === null) {
    return (
      <td colSpan={5} className="not-run">
        <span className="muted">Not run yet. </span>
        {row.run_command && <CopyCommand command={row.run_command} />}
      </td>
    );
  }
  return (
    <>
      <td>
        <strong>{percent(row.field_accuracy)}</strong>
        <span className="muted">
          {" "}
          {percent(row.field_accuracy_low ?? 0)}–{percent(row.field_accuracy_high ?? 0)}
        </span>
      </td>
      <td>{row.documents_all_right === null ? "—" : percent(row.documents_all_right, 0)}</td>
      <td>{row.invented_values}</td>
      <td>{row.latency_ms_p50 === null ? "—" : `${(row.latency_ms_p50 / 1000).toFixed(1)} s`}</td>
      <td>
        <strong>{money(row.pipeline_cost_per_1000_documents)}</strong>
        <span className="muted"> ({money(row.cost_per_1000_documents)} a reading)</span>
      </td>
    </>
  );
}

export function ModelsPage() {
  const board = useLeaderboard();
  if (board.isPending) return <Loading label="Loading the comparison" />;
  if (board.isError)
    return (
      <section className="page">
        <Failure error={board.error} retry={() => void board.refetch()} />
      </section>
    );
  const data = board.data;
  const models = modelOrder(data.datasets);
  const notRun = data.datasets.flatMap((d) => d.rows).filter((r) => r.status === "not_run").length;

  return (
    <section className="page models" aria-labelledby="models-title">
      <header className="page-head">
        <div>
          <h1 id="models-title">Models</h1>
          <p className="lead">
            Every candidate reads the same held-out test pages and is scored the same way. Accuracy
            comes with its 95% interval: if two bars overlap, the test set cannot tell the models
            apart.
          </p>
        </div>
      </header>
      {notRun > 0 && (
        <p className="callout">
          <strong>{notRun} runs are ready but not recorded.</strong> They need more requests than
          the free tier allows in a day. Each row below has the command that records it; this page
          fills in once it has run.
        </p>
      )}
      <IntervalChart board={data} models={models} />
      <section className="panel" aria-labelledby="models-table-title">
        <h2 id="models-table-title">The numbers</h2>
        <div className="table-scroll">
          <table className="models-table">
            <thead>
              <tr>
                <th scope="col">Model</th>
                <th scope="col">Field accuracy (95% CI)</th>
                <th scope="col">Pages all right</th>
                <th scope="col">Invented</th>
                <th scope="col">Median latency</th>
                <th scope="col">Cost per 1,000 pages</th>
              </tr>
            </thead>
            {data.datasets.map((d) => (
              <tbody key={d.key}>
                <tr className="group-row">
                  <th scope="rowgroup" colSpan={6}>
                    {d.label}
                  </th>
                </tr>
                {d.rows.map((r) => (
                  <tr key={r.model}>
                    <th scope="row">
                      {r.model}
                      <span className="muted"> {r.provider_model}</span>
                    </th>
                    <Cells row={r} />
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
        <p className="footnote">
          {data.note} Prices:{" "}
          {Object.entries(data.prices).map(([model, p], i) => (
            <span key={model}>
              {i > 0 && "; "}
              {model} ${p.input.toFixed(2)} in / ${p.output.toFixed(2)} out per million tokens (
              <a href={p.source} target="_blank" rel="noreferrer">
                source
              </a>
              , {p.as_of}){p.note ? `. ${p.note.replace(/\.$/, "")}` : ""}
            </span>
          ))}
          .
        </p>
      </section>
    </section>
  );
}
