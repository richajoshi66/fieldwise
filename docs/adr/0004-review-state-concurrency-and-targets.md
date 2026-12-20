# 4. Review state in PostgreSQL, optimistic concurrency, and accuracy targets

Date: 2026-12-20
Status: accepted

## Context

Field confidence (ADR 3) only pays off when it decides who looks at what. That needs a place where every field's state is stored, a way for people to confirm or correct fields, and a control that turns "how accurate must automated fields be?" into a threshold. Several choices had reasonable alternatives.

## Decision

1. **PostgreSQL through SQLAlchemy 2 (async), with Alembic migrations.** Review state is relational: documents have fields, fields have reviews. Check constraints keep states and probabilities valid in the database itself, and a partial index on `fields(confidence) WHERE status = 'needs_review'` serves the review queue. The migrations are the source of the schema; a test compares them with the table classes so the two cannot drift. Tests run against real PostgreSQL (a service container in CI), not SQLite, because the queries use `JSONB`, arrays, partial indexes and `percentile_cont`.

2. **Four field states, two of them final.** A field is `auto_accepted` when its confidence reaches the policy threshold, otherwise `needs_review`. A person turns it into `confirmed` or `corrected`. Final states are never touched by a policy change; only unreviewed fields are re-decided. A document `needs_review` while any field does, otherwise it is `completed`. These rules are pure functions with unit tests (`store/workflow.py`).

3. **Optimistic concurrency, not locks.** Each field has a version. A review must send `If-Match` with the version it was based on; the write is one conditional `UPDATE ... WHERE version = :expected`, so the check and the write cannot be separated. A stale version gets `412` with the field as it is now, and the workbench shows the other reviewer's value with "Keep theirs" or "Apply mine". A missing version gets `428`. Pessimistic locks were rejected: reviewers open documents and walk away, and a lock would need expiry, a lock table and a way to break it.

4. **A target, not a threshold, is what people set.** An operations lead chooses an accuracy target. The threshold is the lowest one whose accepted validation fields reach it, the same rule the evaluation uses (`pipeline/policy.py`). Each confidence model ships its operating curve (`calibration/<version>.curve.json`) for the validation split, where the threshold is chosen, and for the test split, where it is checked. The API and the workbench show both, so the promise and the measurement sit side by side. A target no threshold reaches is refused with the highest reachable one.

5. **Every review is kept.** `reviews` records the action, the value before and after, and the seconds spent. Metrics read from it (review counts, median time), and corrections are the raw material for the learning loop in the design.

6. **The demo data comes from evaluation replays.** `evals/seed_demo.py` stores documents from the recorded CORD test run, scored by a model fitted on validation, and keeps the dataset's answer key per field. The automation metrics can then say how many auto-accepted fields were actually right: 612 of 631 (97.0%) at the 98% target on degraded receipts, the same figure the evaluation reports for that threshold on test.

## Consequences

- Changing the target re-decides every unreviewed field in one statement per document type. That is instant at demo scale; at larger scale it would move to a background job.
- Page images live behind a small `FileStore` interface (a folder locally) with validated keys, so an object store can replace it without touching the API.
- The browser tests use recorded API responses and an in-memory copy of the review rules (`apps/web/e2e/mock-api.ts`). They test the workbench, not the server; the server's behaviour is covered by the database tests. The fixtures must be re-recorded when the API contract changes.
- The answer-key comparison only exists for documents taken from evaluation sets. Uploaded documents will have none.
