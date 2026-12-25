# Fieldwise

Document extraction that knows which fields it is unsure about.

> **Status: early development.** Upload a receipt or commercial invoice and it is read, scored field by field, and either accepted or queued for review; webhooks tell other systems when. Field confidence ranks errors well on degraded receipts and synthetic invoices, but its accuracy targets fall short on test: see below. Model comparison is built and run on the free-tier model only. Runs locally and in containers; free hosting on Neon and Render is configured ([guide](docs/deploy.md)) but not live yet.

![The review workbench: the page with the doubtful field spotlit, settled fields condensed, and the evidence behind the doubtful ones](docs/images/workbench.png)

![The accuracy target: moving the pointer previews how many waiting fields would be automated, with the accuracy promised on validation and measured on test](docs/images/automation.png)

## A tour

| | |
|---|---|
| ![The review queue: straight-through rate, fields automated, fields waiting, and accuracy of automated fields against the answer key; documents ordered by their least confident field](docs/images/queue.png) | ![The upload dialog with a commercial invoice chosen and previewed](docs/images/upload.png) |
| **Queue.** Least confident document first; each bar shows fields accepted automatically against fields waiting. | **Upload.** Press `U`, pick the type, drop a page. It is checked in the browser before it is sent. |
| ![An uploaded invoice stored and queued, with the four steps it goes through: stored, read twice, checked, scored](docs/images/reading.png) | ![The workbench in dark mode](docs/images/workbench-dark.png) |
| **Reading.** The page as stored, and the steps the worker takes; the view opens for review when they finish. | **Dark mode** is designed, not inverted, and every screen passes axe WCAG 2.2 AA checks in both. |
| ![The Models page in dark mode: accuracy intervals per model and dataset, with runs not recorded yet](docs/images/models-dark.png) | <img src="docs/images/phone.png" alt="The workbench at phone width" width="260"> |
| **Models.** Accuracy with its interval and cost per 1,000 pages; runs not recorded yet say so. | **400 px wide.** The same review flow on a phone. |

## Baseline result

Receipt photos from the public [CORD](https://huggingface.co/datasets/naver-clova-ix/cord-v2) test set (100 receipts, eight amount fields each), one schema-constrained call per receipt, no confidence filtering yet:

| Model | Receipts with every amount right | Field accuracy | Values invented | Item price F1 |
|---|---|---|---|---|
| gemini-3.5-flash-lite | 90 / 100 | 98.4% | 8 | 96.1% |

Reproduce with `uv run python -m evals.run --model extract.fast` from `apps/api`. It replays the committed model replies, so it needs no API key. Method and definitions: [apps/api/evals/README.md](apps/api/evals/README.md).

Reading all ten imperfect receipts by eye found **no misread value**. Two were labelling gaps in the dataset, and eight were disagreements about which field a printed amount belongs to (["Sub Total" printed with no total line](apps/api/evals/reviews/cord-test-extract-fast.md), a per-item discount, a printed zero). That is the kind of error the confidence work has to catch, and it is why "which fields can I trust?" is the question this project is built around.

## Field confidence: first result

Each amount field gets a probability of being right from three signals the code can check: a second sampled reading by the model, grounding of the value in independent OCR, and arithmetic between fields. A small logistic regression is fitted on CORD's validation split; thresholds are chosen there and applied unchanged to test.

**On clean receipts there is nothing to catch.** The model made no misreadings; almost every remaining error is a labelling convention, where the printed value is on the page and page-based checks confirm it.

**On degraded copies of the same receipts the signals work.** With images at the quality of a poor phone photo, field accuracy falls to 87.6% and the errors become real misreadings. At a threshold chosen on validation, sending 21% of fields to review catches 80 of the 99 wrong ones; the accepted fields are 97.0% right against a 98% target. Fields where the two readings disagree are right 7% of the time; values not found in the OCR, 54%. A field left empty on a page the OCR could not read at all is right 89% of the time, against 97% elsewhere, so that is now a signal too.

![Risk-coverage curve on degraded CORD test](apps/api/evals/results/risk-coverage-cord-mild.svg)

The gaps are documented, not hidden. Targets fall slightly short on test. A per-field model was tried and not kept, because cross-validation on validation did not prefer it, even though it ranked better on test. And CORD's label noise makes 99% unreachable. Details: [evaluation README](apps/api/evals/README.md#field-confidence), [decision record 3](docs/adr/0003-field-confidence-from-independent-signals.md).

## Synthetic freight invoices

A generator for commercial invoices of ocean shipments, with exact ground truth. Each invoice prints thirteen header fields beside look-alikes (booking vs B/L number, seal vs container number, net vs gross weight). Each comes in three layouts and is scanned at three strengths. The model is perfect on light and medium scans; on heavy scans it misreads identifiers (`AQC869127085` for `AQCB69127085`), and the ISO 6346 check digit flags most wrong container numbers.

On the 50 test invoices (94.3% of fields right), confidence ranks errors far better than chance (AURC 0.0065 against 0.0569 for accepting everything). At the 99.5% target, reviewing 7.7% of fields catches 30 of the 37 errors and the accepted fields are 98.8% right. Every target falls short on test, though: the test pages are harder than the 50 validation pages the thresholds were set on. See the [evaluation README](apps/api/evals/README.md#test-split-the-ranking-works-the-targets-fall-short).

## Models compared, with the bill attached

![Field accuracy per model with its 95% interval, and the runs not recorded yet with the command that records them](docs/images/models.png)

`evals/leaderboard.py` turns every recorded run into field accuracy with a 95% Wilson interval, invented values, latency, and cost per 1,000 pages from published prices (kept in `config/models.toml` with their source and date). The workbench shows it on the Models page. Only `extract.fast` (gemini-3.5-flash-lite) has been run, because recording the stronger model needs more quota than the free tier gives; its rows say "not run yet" with the command that records them. A cheap-then-strong cascade (`evals/cascade.py`) is written and tested on synthetic pages and runs as soon as those recordings exist. See [decision record 5](docs/adr/0005-jobs-webhooks-and-model-comparison.md).

## Why this exists

Teams that process invoices, bills of lading and packing lists can get a language model to extract most fields correctly with little effort. The trouble is "most". Nobody can post an invoice whose total is right 95% of the time, so in practice a person rechecks every document and the automation saves little.

The useful question is not "how accurate is extraction on average?" but "which fields can be trusted without a human?" Fieldwise is being built to answer that: every extracted field gets a calibrated probability of being correct, confident fields go straight through, and only doubtful ones reach a reviewer.

The design is in [docs/DESIGN.md](docs/DESIGN.md).

## What is here today

- A provider-neutral model layer: logical model names mapped by configuration, a Gemini adapter with schema-constrained output and bounded retries.
- Receipt and commercial-invoice extraction validated against Pydantic schemas, with amounts, codes, dates and names normalised in code and property-tested. Invoice validators include the ISO 6346 container check digit and the Incoterms rule for which charges the seller pays.
- An evaluation harness that records model replies and replays them, so results reproduce without a key. See [decision record 2](docs/adr/0002-transcribe-as-printed-record-and-replay.md).
- Field confidence from checkable signals: grounding in independent OCR, arithmetic validators with a written rounding rule, agreement between two readings, and a logistic regression served from a versioned JSON file without an ML library at runtime. Risk-coverage, calibration error and straight-through rate are measured on held-out data.
- A review workbench (`apps/web`, React 19): a queue ordered by the least confident field, the page with the selected field's box spotlit and zoomed, a confidence gauge with the threshold marked, the evidence behind each score, and keyboard review (`J`/`K`, `Enter` to accept, `E` to correct, `[`/`]` between documents, `Ctrl K` to jump). An accuracy-target slider shows, before anything is saved, how many waiting fields each target would automate, and both the promised (validation) and measured (test) accuracy on the risk-coverage curve.
- Uploads: `POST /v1/documents` stores a page and queues it; a worker claims jobs from PostgreSQL with `SKIP LOCKED` and a lease, runs OCR, two readings and the confidence model, and retries rate limits with backoff. The workbench shows the page being read, then opens it for review. See [decision record 5](docs/adr/0005-jobs-webhooks-and-model-comparison.md).
- Webhooks: `document.processed`, `document.completed` and `document.failed` written to an outbox in the same transaction as the change, delivered signed (HMAC-SHA256 with a timestamp) with retries; `https`-only, public-address URLs in deployed environments.
- Container images for the API, worker and workbench, a `docker-compose.yml`, and a [deployment guide](docs/deploy.md). CI builds the images and starts the stack; every passing commit on `main` is scanned and published privately to GitHub Container Registry with an SBOM and build provenance.
- A FastAPI service over PostgreSQL: documents, fields and an audit trail of reviews; optimistic concurrency so two reviewers cannot overwrite each other (`If-Match`, `412` with the field as it is now); per-type accuracy targets that re-decide every unreviewed field; automation metrics, including how auto-accepted fields compare with the dataset's answer key. See [decision record 4](docs/adr/0004-review-state-concurrency-and-targets.md).
- One error envelope for every failure, a correlation id on every request and log line, and structured JSON logs.
- Architecture rules enforced by a checker, with canary tests that prove each rule still catches a violation. See [AGENTS.md](AGENTS.md) and [the decision record](docs/adr/0001-enforce-architecture-rules-in-code.md).
- A pull-request workflow that runs lint, formatting, strict type checks, the architecture rules, the tests with a 90% branch-coverage floor, a dependency audit and a secret scan.

## Run it

Requires [uv](https://docs.astral.sh/uv/) with Python 3.13, PostgreSQL 16 or later (the server binaries; no service needs to be running), and Node 24.

```bash
# 1. A local database cluster under apps/api/.data (port 54329)
cd apps/api
uv sync
uv run python scripts/dev_db.py start          # --pg-bin <dir> if PostgreSQL is not in the default place
export FIELDWISE_DATABASE_URL=postgresql+asyncpg://fieldwise@127.0.0.1:54329/fieldwise

# 2. Schema, then 100 receipts replayed from the recorded CORD test run (no API key needed;
#    the dataset is downloaded once into .cache)
uv run alembic upgrade head
uv run python -m evals.seed_demo

# 3. The API on :8000. With a Gemini key in apps/api/.env, add the worker so uploads are read:
#    FIELDWISE_WORKER_ENABLED=true uv run --group ocr uvicorn ...
uv run uvicorn fieldwise.main:create_app --factory --reload

# 4. The workbench on :5173, in another terminal
cd apps/web
npm ci
npm run dev
```

Or everything in containers: `docker compose up --build`, then <http://localhost:8080>. See [docs/deploy.md](docs/deploy.md).

Every seeded document comes from a test split, so its confidence comes from a model fitted on different data, and the dataset's answer key is kept: press `R` in the workbench to see it.

## Checks

CI runs exactly these.

| Check | `apps/api` | `apps/web` |
|---|---|---|
| Lint | `uv run ruff check .` | `npm run lint` |
| Format | `uv run ruff format --check .` | `npm run format:check` |
| Types | `uv run mypy` | `npm run typecheck` |
| Architecture rules | `uv run python scripts/check_architecture.py` | in `npm run lint` |
| Tests | `uv run pytest` (90% branch floor; database tests need `FIELDWISE_TEST_DATABASE_URL`) | `npm test` |
| Journeys and accessibility | | `npm run e2e` (Playwright, axe WCAG 2.2 AA, light and dark, 1440 and 400 px) |
| Dependency audit | `pip-audit` | `npm audit` |
| Container images | `docker compose build`, then the stack is started and reached through nginx | |

## Roadmap

- [x] API foundation, architecture rules, CI
- [x] Baseline extractor with schema-enforced output; first results table
- [x] Evidence grounding, validators, agreement between runs, a first confidence model and its metrics
- [x] A benchmark with real extraction errors (degraded receipts), where the confidence signals can be shown to work
- [x] A signal for unreadable pages, per-field calibration chosen by cross-validation, and a synthetic freight-invoice generator with exact ground truth
- [x] Freight test split recorded, and field confidence measured on it
- [x] Database, review API with optimistic concurrency, accuracy targets, review workbench
- [x] Upload and processing jobs, webhooks
- [x] Model leaderboard and cost cascade, as code; run on the free-tier model
- [ ] The stronger model recorded, so the leaderboard and cascade have a second row
- [ ] Freight thresholds that hold on test (more validation invoices, or a margin)
- [ ] Public demo

## License

[MIT](LICENSE)
