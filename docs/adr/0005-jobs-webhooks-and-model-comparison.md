# 5. Uploads through a PostgreSQL job queue, webhooks through an outbox, and a comparison that is ready before it is run

Date: 2026-12-21
Status: accepted

## Context

Until now every document in the database came from an evaluation replay. A product has to take a page someone uploads, read it with the model (seconds per page, and the model may refuse for quota), and tell other systems when it is done. A buyer also asks which model to use and what it costs, and the free API tier cannot pay for the runs that would answer that.

## Decision

1. **An upload is stored and queued; a worker reads it.** `POST /v1/documents` checks the file (8 MB, JPEG, PNG or WebP, decompression-bomb guard), re-encodes it exactly as the evaluation pages were (RGB JPEG, quality 90, long side 1600 px, upright from EXIF), stores it, and answers `202` with the document's URL. The same bytes again answer `200` with the first document (SHA-256). Reading happens in a worker, never in the request, because a model call can take seconds and be rate-limited for minutes.

2. **The queue is a PostgreSQL table, claimed with `FOR UPDATE SKIP LOCKED`.** Concurrent workers skip rows another worker holds, so each job runs once without a broker. A claim is a lease: the job becomes `running` and `run_after` moves ten minutes ahead, so a crashed worker's job is taken again when the lease runs out. The model call runs between two short transactions, so no row is locked while it is in flight. Failures back off exponentially (30 s doubling, capped at an hour, at least as long as the provider's `Retry-After`) for up to five attempts; configuration problems (no API key, no confidence model, missing image) fail at once. Redis with Celery or RQ was rejected: it is a second stateful service to run, back up and monitor, and its acknowledgements are separate from the database transaction that records the result. At this volume PostgreSQL does both.

3. **The worker runs the same pipeline as the evaluations.** RapidOCR, two readings (`extract.fast` and the sampled `extract.fast.sample`), assessment, the committed confidence model for the type, and the threshold for the policy's target. Uploads are therefore scored by the numbers the evaluation publishes. Without the optional OCR group the worker can run with no OCR: nothing is grounded, confidence drops, and more fields go to review rather than through.

4. **Webhooks are written to an outbox in the same transaction as the change.** `document.processed`, `document.completed` (from the worker, a review, or a target change that completes documents) and `document.failed` become rows in `webhook_deliveries` that commit or roll back with the change. A subscriber never hears of a change that did not happen, and a failed send never loses an event. The worker sends them with `Fieldwise-Signature: t=<unix>,v1=<HMAC-SHA256 of "t.body">`, retries with backoff for up to eight attempts over about a day, and does not follow redirects. Sending from the request handler was rejected: a slow receiver would slow reviews, and a crash between commit and send would drop the event.

5. **Webhook URLs are checked against server-side request forgery.** Deployed environments accept only `https` URLs whose host resolves to public addresses (no loopback, private, link-local or metadata ranges). DNS can change after the check; the remaining risk is written in `features/webhooks/urls.py` with the mitigation for a deployment that needs more (an egress proxy).

6. **One shared token guards what costs money or reaches out.** When `FIELDWISE_ADMIN_TOKEN` is set, uploads and webhook management need it. Reading and reviewing do not. This is a guard for a single-tenant demo; user accounts are out of scope.

7. **The model comparison is code, run on what the free tier allows.** `evals/leaderboard.py` turns every recorded result into field accuracy with a 95% Wilson interval, documents fully right, invented values, latency, and cost per 1,000 pages from published prices kept in `config/models.toml` with their source and date. Every configured model gets a row for every test dataset; a model not run yet gets a `not_run` row with the command that records it. `evals/cascade.py` computes what escalating only low-confidence pages to `extract.strong` would cost and gain; it is tested on synthetic pages and waits for the strong model's recordings. Running the paid comparison now was rejected because the owner of this project cannot pay for it; publishing guessed numbers was rejected because nothing in the README may be unmeasured.

## Consequences

- One real upload was read end to end on 2026-12-21: a medium-scan freight invoice from the validation split, all 13 fields accepted and all 13 right. One sample is a smoke test, not a result; results come from the evaluation splits.
- The freight confidence model was fitted once the test split was recorded. It ranks fields well, but its thresholds miss their targets on test, because the test pages are harder (see the evaluation README). Uploaded invoices use it with that caveat.
- Page images are stored on local disk. A host without a persistent disk loses them on restart; the `FileStore` interface is where an object store goes.
- A worker inside the API process (`FIELDWISE_WORKER_ENABLED=true`) suits a single small instance. With several instances, run `python -m fieldwise.jobs` separately; the queue is safe either way.
- `extract.strong` and the cascade have no published numbers until someone records them. The leaderboard says so on the page.
