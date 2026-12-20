# Design

This describes what Fieldwise is being built to do. Most of it is not implemented yet; the README says what exists today.

## Problem

Extraction with a language model is easy to get mostly right. A business needs to know which fields are right. Without that, a person rechecks everything.

The measure that decides whether document automation pays for itself is the **straight-through rate at a fixed accuracy**: the share of documents that need no human touch while auto-accepted fields stay above a target such as 99.5% correct. Average accuracy hides exactly the errors that matter.

## Approach

```mermaid
flowchart TB
    U["Upload or API call"] --> ING["Ingest<br/>hash, dedupe, store original"]
    ING --> REN["Render pages,<br/>read text layer, OCR scans"]
    REN --> EX["Extract with schema-enforced output<br/>(value, quote, page)"]
    EX --> GR["Ground each quote<br/>to a region of the page"]
    GR --> VAL["Validators<br/>sums, dates, check digits"]
    VAL --> CONF["Calibrated confidence<br/>per field"]
    CONF -->|"above threshold"| AUTO["Auto-accept"]
    CONF -->|"below threshold"| ESC["Escalate the field<br/>to a stronger model"]
    ESC -->|"now confident"| AUTO
    ESC -->|"still uncertain"| REV["Review queue"]
    REV --> DONE["Completed document"]
    AUTO --> DONE
    REV -.->|"corrections"| DS[("Evaluation set")]
```

Four ideas carry the design:

1. **Evidence as a correctness check.** Every value comes with a quoted span and a page. The quote is located in the page text to get a bounding box. A value whose evidence cannot be found on the page is treated as suspect.
2. **Confidence from independent signals.** Agreement between independent extractions, grounding success, deterministic validators and OCR quality feed a small calibrated classifier that outputs the probability a field is correct. A model's own statement of confidence is not used. The signals implemented so far, and the first result, are in [decision record 3](adr/0003-field-confidence-from-independent-signals.md).
3. **Deterministic validators.** Line items must sum to the total. Dates must be plausible. Container numbers (ISO 6346) and IBANs carry check digits. These are exact, cheap, and catch what language models miss.
4. **Selective prediction.** Thresholds are chosen per field on held-out data to meet an accuracy target, and the trade-off is reported as a risk-coverage curve.

A fast model handles every document. Only uncertain fields are escalated to a stronger one, and the saving is measured.

## Planned data model

| Table | Holds |
|---|---|
| `schemas` | Versioned JSON Schema per document type, with per-field accuracy targets |
| `documents` | One row per file; its SHA-256 is the idempotency key |
| `pages` | Rendered image key and OCR words with boxes |
| `extraction_runs` | Model, prompt version, tokens, cost, latency |
| `fields` | Value, normalised value, confidence, status, provenance, and a version for optimistic concurrency |
| `field_signals` | The inputs to the confidence model |
| `reviews` | Before, after and time spent |
| `llm_calls` | The cost ledger |

## Planned API

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/documents` | Upload a file; returns `202` with an id |
| GET | `/v1/documents/{id}` | Status and fields with confidence and provenance |
| PATCH | `/v1/documents/{id}/fields/{name}` | Accept or correct a field; requires `If-Match` |
| GET | `/v1/review-queue` | Fields that need a person |
| PUT | `/v1/schemas/{id}/targets` | Set accuracy targets; thresholds are recomputed |
| GET | `/v1/metrics/automation` | Straight-through rate and cost per document |

## Evaluation plan

Public datasets with ground truth (receipts, invoices, long documents), loaded by scripts and never committed, plus a generator for synthetic freight documents whose ground truth is exact by construction.

| Metric | Meaning |
|---|---|
| Field accuracy | Normalised exact match, per field |
| Risk-coverage curve | Error rate of auto-accepted fields against the share auto-accepted |
| Straight-through rate at 99.5% | Documents with every field auto-accepted at that accuracy |
| Expected calibration error | Whether a stated 0.9 means 90% |
| Cost and latency per document | From the ledger |

Comparisons will include a baseline without a language model, several hosted models, an open model, and the cascade. Results will be committed under `evals/results/` with the command that reproduces them.

## Known limits

- Calibration needs a few hundred labelled fields per document type.
- Synthetic documents are easier than real ones; their results will be reported separately.
- Handwriting is out of scope.
