# Changelog

Notable changes to Fieldwise. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Added

- Private container images on GitHub Container Registry (`publish.yml`), published for every commit on `main` that passes CI. Each is scanned with Trivy (critical vulnerabilities with a fix block the push) and pushed with an SBOM and build provenance. `docker compose pull` runs the published images.

- Free hosting on Neon and Render: a Render Blueprint (`render.yaml`) for the API with its in-process worker and the workbench as a static site, and step-by-step instructions in `docs/deploy.md`.
- Page images can live in PostgreSQL (`FIELDWISE_FILE_STORE=database`, table `page_images`, migration 0003) for hosts without a persistent disk. The file store is now async.
- Database URLs are accepted as providers print them (`postgres://`, `sslmode`, `channel_binding`) and rewritten for asyncpg.
- Uploads (`POST /v1/documents`): size and type checks, a decompression-bomb guard, pages re-encoded like the evaluation images, duplicate files answered with the first document.
- Processing jobs in PostgreSQL (`fieldwise.jobs`): claimed with `FOR UPDATE SKIP LOCKED` and a lease, exponential backoff that respects the provider's retry hint, five attempts, permanent failures recognised. The worker runs OCR, two readings, assessment and the committed confidence model. Run it with `python -m fieldwise.jobs` or inside the API.
- Webhooks: subscriptions (`/v1/webhooks`), an outbox written in the same transaction as the change, HMAC-SHA256 signatures with a timestamp, retries with backoff, delivery history, and URL checks against server-side request forgery.
- An optional admin token for uploads and webhooks.
- `GET /v1/document-types` and `GET /v1/leaderboard`.
- Model comparison (`evals/leaderboard.py`): field accuracy with Wilson intervals, cost per 1,000 pages from published prices with source and date, and `not_run` rows with the command that records them. Cascade analysis (`evals/cascade.py`), tested on synthetic pages.
- Freight test split recorded with both readings; freight confidence model and operating curve fitted; 50 freight test invoices in the demo seed.
- Workbench: an upload dialog (drop zone, type choice, checks before sending), a "reading the page" view that polls until the fields arrive, a failure view that says why, queue rows for pages being read, and a Models page with accuracy intervals, costs and the runs still to record.
- Container images for the API and worker and for the workbench (nginx), `docker-compose.yml`, a deployment guide, and a CI job that builds the images and starts the stack.

- Review workbench (`apps/web`): React 19, TanStack Query and zod-validated responses. Queue with per-document automation bars; document view with the page, the selected field spotlit and zoomed, confidence against the threshold, the evidence behind each score, checks and line items; keyboard review with conflict handling; an accuracy-target slider with a live preview of the work it automates and the validation and test risk-coverage curves; a command palette and a shortcuts sheet. Light and dark, reduced motion respected, usable at 400 px. Playwright journeys and axe WCAG 2.2 AA checks run in CI.
- PostgreSQL storage (SQLAlchemy 2, Alembic) for documents, fields, reviews and policies, with a local cluster script and a seed script that replays the CORD test run.
- Review API: documents and their page images, the review queue, confirm or correct with optimistic concurrency (`If-Match`, `412`, `428`), accuracy-target policies with their operating curves, and automation metrics checked against the answer key.
- Operating curves (`calibration/<version>.curve.json`) written by the calibration for validation and test.
- Synthetic freight-invoice pack (`evals/freight/`): a seeded generator, three layouts, three scan strengths, look-alike references, and 100 committed images pinned by a manifest. Commercial-invoice schema, prompt `freight_invoice_v1`, ISO 6346 check digits, invoice validators (sums, charges, Incoterms, currency, date), and grounding of codes, dates and names. Validation recorded; the test split waits for API quota.
- Confidence signal `absent_on_unreadable_page`: an empty field on a page where independent OCR read no amount. Chosen on degraded validation after a label-keyword signal caught none of the misses.
- Per-field calibration: a model with one offset per field, kept only when grouped cross-validation on validation prefers it. Reports now show the comparison and a per-field breakdown at the highest reachable target.
- Degraded variant of CORD (`--variant mild`: half resolution, greyscale, blur, JPEG quality 20) so the extractor makes real misreadings; recordings, OCR, results and a risk-coverage chart for it. Confidence on this variant catches 80 of 99 test errors by reviewing 21% of fields.
- 95% and 98% accuracy targets alongside 99% and 99.5%.
- Field confidence: grounding of amounts in independent OCR (RapidOCR, outputs committed), receipt arithmetic validators with a rounding tolerance, a sampled second reading for agreement, and a logistic-regression confidence model fitted on CORD validation and stored as versioned JSON.
- Confidence metrics on CORD test: risk-coverage curve and chart, AURC, expected calibration error, Brier score, straight-through rate at thresholds chosen on validation, with Wilson intervals.
- Gemini adapter accepts `temperature` and `seed` options and rejects unknown ones.
- Model layer: logical model names in `config/models.toml`, a gateway, and a Gemini adapter with schema-constrained JSON and bounded, hint-aware retries.
- Receipt extraction validated against a Pydantic schema; amount normalisation with property tests.
- Evaluation harness for the CORD receipt dataset with record-and-replay of model replies, a replay smoke test in CI, and a first baseline with a manual review of every imperfect receipt.
- API foundation: application factory, `GET /health`, typed settings read in one module.
- One error envelope for every failure, a correlation id on every request, structured JSON logs.
- Architecture rules checked from source, with a canary for every rule.
- Pull-request workflow: lint, format, strict types, architecture rules, tests with a 90% branch-coverage floor, dependency audit, secret scan.

### Changed

- Images apply OS security updates at build time; the API image no longer ships the base image's pip.
- Evaluation OCR and the service share one engine module (`fieldwise.pipeline.ocr`).
- The demo seeder and the service take confidence-model names from one catalogue (`fieldwise.pipeline.document_types`).
- Documents with no fields yet appear in the queue.

- The evaluations and the service compute field evidence with the same code (`pipeline/assess.py`).
- Confidence models store named weights, so a model can carry per-field offsets; the CORD models were refitted.
