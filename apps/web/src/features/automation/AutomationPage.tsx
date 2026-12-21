import { useState } from "react";
import { ApiError } from "../../api/client";
import { useMetrics, usePolicies, useSetTarget } from "../../api/hooks";
import type { Metrics, Policy } from "../../api/schemas";
import { useUi } from "../../app/ui";
import { Failure, Loading } from "../../components/States";
import { count, percent, seconds, sentence } from "../../lib/format";
import { acceptedCount, pointAt, thresholdFor } from "../../lib/policy";
import { RiskCoverageChart } from "./RiskCoverageChart";
import { TargetScale } from "./TargetScale";

function Instrument({ policy }: { policy: Policy }) {
  const ui = useUi();
  const setTarget = useSetTarget();
  const [target, setTargetValue] = useState(policy.target_accuracy);
  const [applied, setApplied] = useState<string | null>(null);

  // When the applied target changes (here or elsewhere), the pointer follows it.
  const [appliedTarget, setAppliedTarget] = useState(policy.target_accuracy);
  if (appliedTarget !== policy.target_accuracy) {
    setAppliedTarget(policy.target_accuracy);
    setTargetValue(policy.target_accuracy);
  }

  const reachable = policy.highest_reachable_target;
  const lowestOnCurve = Math.min(...policy.validation_curve.map((p) => p.accuracy));
  const min = Math.max(0.5, Math.floor(Math.min(lowestOnCurve, target) * 100) / 100);
  const threshold = thresholdFor(policy.validation_curve, target);
  const promised = threshold === null ? null : pointAt(policy.validation_curve, threshold);
  const measured = threshold === null ? null : pointAt(policy.test_curve, threshold);
  const open = policy.open_field_confidences;
  const accepted = threshold === null ? 0 : acceptedCount(open, threshold);
  const changed = Math.abs(target - policy.target_accuracy) > 1e-9;
  const nowAccepted = acceptedCount(open, policy.threshold);

  function apply() {
    setTarget.mutate(
      { documentType: policy.document_type, target },
      {
        onSuccess: (p) => {
          const auto = acceptedCount(p.open_field_confidences, p.threshold);
          const message = `Applied ${percent(p.target_accuracy)}. ${count(auto, "open field")} accepted automatically, ${p.open_field_confidences.length - auto} sent to review.`;
          setApplied(message);
          ui.announce(message);
        },
      },
    );
  }

  return (
    <section className="instrument" aria-labelledby={`policy-${policy.document_type}`}>
      <header className="instrument-head">
        <h2 id={`policy-${policy.document_type}`}>{sentence(policy.document_type)}s</h2>
        <span className="muted">confidence model {policy.confidence_model}</span>
      </header>
      <div className="readouts" aria-live="polite">
        <div className="readout readout-target">
          <span className="readout-label">Target accuracy</span>
          <span className="readout-value">{percent(target)}</span>
          <span className="readout-note">
            {changed ? `applied: ${percent(policy.target_accuracy)}` : "applied"}
          </span>
        </div>
        <div className="readout">
          <span className="readout-label">Threshold</span>
          <span className="readout-value">{threshold === null ? "—" : percent(threshold, 2)}</span>
          <span className="readout-note">lowest that meets the target on validation</span>
        </div>
        <div className="readout">
          <span className="readout-label">Open fields automated</span>
          <span className="readout-value">
            {accepted}
            <span className="readout-of"> / {open.length}</span>
          </span>
          <span className="readout-note">
            {changed
              ? `${accepted - nowAccepted >= 0 ? "+" : ""}${accepted - nowAccepted} against now`
              : `${open.length - accepted} sent to review`}
          </span>
        </div>
        <div className="readout">
          <span className="readout-label">Promised → measured</span>
          <span className="readout-value">
            {promised ? percent(promised.accuracy) : "—"}
            <span className="readout-arrow"> → </span>
            {measured ? percent(measured.accuracy) : "—"}
          </span>
          <span className="readout-note">
            {measured ? `on held-out test, ${percent(measured.coverage, 0)} accepted` : ""}
          </span>
        </div>
      </div>
      <TargetScale
        min={min}
        max={1}
        reachable={reachable}
        value={target}
        applied={policy.target_accuracy}
        onChange={(value) => {
          setApplied(null);
          setTargetValue(value);
        }}
      />
      {target >= reachable - 1e-9 && (
        <p className="scale-wall">
          {percent(reachable)} is the highest target any threshold reaches on validation.
        </p>
      )}
      <div className="instrument-actions">
        <button
          type="button"
          className="button button-primary"
          disabled={!changed || setTarget.isPending}
          onClick={apply}
        >
          {setTarget.isPending ? "Applying…" : `Apply ${percent(target)} target`}
        </button>
        <button
          type="button"
          className="button button-ghost"
          disabled={!changed}
          onClick={() => {
            setTargetValue(policy.target_accuracy);
          }}
        >
          Reset
        </button>
        {applied && <p className="applied">{applied}</p>}
        {setTarget.error && (
          <p className="error-text" role="alert">
            {setTarget.error instanceof ApiError ? setTarget.error.message : "Not applied."}
          </p>
        )}
      </div>
      <RiskCoverageChart
        validation={policy.validation_curve}
        test={policy.test_curve}
        target={target}
        threshold={threshold}
      />
    </section>
  );
}

function Outcomes({ metrics }: { metrics: Metrics }) {
  const fields =
    metrics.fields.auto_accepted +
    metrics.fields.needs_review +
    metrics.fields.confirmed +
    metrics.fields.corrected;
  const key = metrics.answer_key;
  return (
    <dl className="kpis">
      <div className="kpi kpi-lead">
        <dt>Straight-through documents</dt>
        <dd>
          <span className="kpi-value">{percent(metrics.straight_through_rate, 0)}</span>
          <span className="kpi-note">
            {metrics.straight_through} of {count(metrics.documents, "document")} without a person
          </span>
        </dd>
      </div>
      <div className="kpi">
        <dt>Fields</dt>
        <dd>
          <span className="kpi-value">{fields}</span>
          <span className="kpi-note">
            {metrics.fields.auto_accepted} automated, {metrics.fields.needs_review} waiting,{" "}
            {metrics.fields.confirmed + metrics.fields.corrected} reviewed
          </span>
        </dd>
      </div>
      <div className="kpi">
        <dt>Reviews</dt>
        <dd>
          <span className="kpi-value">{metrics.reviews}</span>
          <span className="kpi-note">
            {metrics.median_review_seconds === null
              ? "none yet"
              : `median ${seconds(metrics.median_review_seconds)} each`}
          </span>
        </dd>
      </div>
      {key.auto_accepted_accuracy !== null && (
        <div className="kpi">
          <dt>Automated and right</dt>
          <dd>
            <span className="kpi-value">{percent(key.auto_accepted_accuracy)}</span>
            <span className="kpi-note">
              {key.auto_accepted_right} of {key.auto_accepted_checked} match the answer key
            </span>
          </dd>
        </div>
      )}
    </dl>
  );
}

export function AutomationPage() {
  const policies = usePolicies();
  const metrics = useMetrics();
  return (
    <section className="page" aria-labelledby="automation-title">
      <header className="page-head">
        <div>
          <h1 id="automation-title">Automation target</h1>
          <p className="lead">
            Choose how accurate automatically accepted fields must be. The threshold is chosen on
            validation data; the test curve shows what that threshold achieved on documents the
            model never saw.
          </p>
        </div>
      </header>
      {policies.isPending && <Loading label="Loading policies" />}
      {policies.isError && <Failure error={policies.error} retry={() => void policies.refetch()} />}
      {policies.data?.length === 0 && (
        <div className="empty-state">
          <h2>No policies yet</h2>
          <p>Seeding the demo data creates one per document type.</p>
        </div>
      )}
      {policies.data?.map((p) => (
        <Instrument key={p.document_type} policy={p} />
      ))}
      {metrics.data && metrics.data.length > 0 && (
        <section aria-labelledby="outcomes-title" className="outcomes">
          <h2 id="outcomes-title">What happened to the work</h2>
          {metrics.data.map((m) => (
            <Outcomes key={m.document_type} metrics={m} />
          ))}
        </section>
      )}
    </section>
  );
}
