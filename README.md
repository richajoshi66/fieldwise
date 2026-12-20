# Fieldwise

Document extraction that knows which fields it is unsure about.

> **Status: early development.** A baseline extractor, its evaluation harness, and a first field-confidence model are in place. The confidence model is not yet shown to work: see below. The review workbench is not built yet.

## Baseline result

Receipt photos from the public [CORD](https://huggingface.co/datasets/naver-clova-ix/cord-v2) test set (100 receipts, eight amount fields each), one schema-constrained call per receipt, no confidence filtering yet:

| Model | Receipts with every amount right | Field accuracy | Values invented | Item price F1 |
|---|---|---|---|---|
| gemini-3.5-flash-lite | 90 / 100 | 98.4% | 8 | 96.1% |

Reproduce with `uv run python -m evals.run --model extract.fast` from `apps/api`. It replays the committed model replies, so it needs no API key. Method and definitions: [apps/api/evals/README.md](apps/api/evals/README.md).

Reading all ten imperfect receipts by eye found **no misread value**. Two were labelling gaps in the dataset, and eight were disagreements about which field a printed amount belongs to (["Sub Total" printed with no total line](apps/api/evals/reviews/cord-test-extract-fast.md), a per-item discount, a printed zero). That is the kind of error the confidence work has to catch, and it is why "which fields can I trust?" is the question this project is built around.

## Field confidence: first result

Each amount field gets a probability of being right from three signals the code can check: a second sampled reading by the model, grounding of the value in independent OCR, and arithmetic between fields. A small logistic regression is fitted on CORD's validation split; thresholds are chosen there and applied unchanged to test.

![Risk-coverage curve on CORD test](apps/api/evals/results/risk-coverage-cord.svg)

**The honest result is that CORD cannot test it.** The signals rank fields slightly better than accepting everything, but neither accuracy target held on test. The reason: almost every remaining error is a labelling convention, where the printed value is on the page and page-based checks confirm it. The few real mistakes are about which field a value belongs to (an e-wallet payment filed as card), and the model made no misreadings at all. The next benchmark uses degraded copies of the receipts and synthetic freight documents with exact ground truth. Details: [evaluation README](apps/api/evals/README.md#field-confidence), [decision record 3](docs/adr/0003-field-confidence-from-independent-signals.md).

## Why this exists

Teams that process invoices, bills of lading and packing lists can get a language model to extract most fields correctly with little effort. The trouble is "most". Nobody can post an invoice whose total is right 95% of the time, so in practice a person rechecks every document and the automation saves little.

The useful question is not "how accurate is extraction on average?" but "which fields can be trusted without a human?" Fieldwise is being built to answer that: every extracted field gets a calibrated probability of being correct, confident fields go straight through, and only doubtful ones reach a reviewer.

The design is in [docs/DESIGN.md](docs/DESIGN.md).

## What is here today

- A provider-neutral model layer: logical model names mapped by configuration, a Gemini adapter with schema-constrained output and bounded retries.
- Receipt extraction validated against a Pydantic schema, with amounts normalised in code and property-tested.
- An evaluation harness that records model replies and replays them, so results reproduce without a key. See [decision record 2](docs/adr/0002-transcribe-as-printed-record-and-replay.md).
- Field confidence from checkable signals: grounding in independent OCR, arithmetic validators with a written rounding rule, agreement between two readings, and a logistic regression served from a versioned JSON file without an ML library at runtime. Risk-coverage, calibration error and straight-through rate are measured on held-out data.
- A FastAPI service with one endpoint, `GET /health`.
- One error envelope for every failure, a correlation id on every request and log line, and structured JSON logs.
- Architecture rules enforced by a checker, with canary tests that prove each rule still catches a violation. See [AGENTS.md](AGENTS.md) and [the decision record](docs/adr/0001-enforce-architecture-rules-in-code.md).
- A pull-request workflow that runs lint, formatting, strict type checks, the architecture rules, the tests with a 90% branch-coverage floor, a dependency audit and a secret scan.

## Run it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.13.

```bash
cd apps/api
uv sync
uv run uvicorn fieldwise.main:create_app --factory --reload
# then: curl http://127.0.0.1:8000/health
```

## Checks

Run from `apps/api`. CI runs exactly these.

| Check | Command |
|---|---|
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format --check .` |
| Types | `uv run mypy` |
| Architecture rules | `uv run python scripts/check_architecture.py` |
| Tests and coverage floor | `uv run pytest` |

## Roadmap

- [x] API foundation, architecture rules, CI
- [x] Baseline extractor with schema-enforced output; first results table
- [x] Evidence grounding, validators, agreement between runs, a first confidence model and its metrics
- [ ] A benchmark with real extraction errors (degraded receipts, synthetic freight documents), where confidence can be shown to work
- [ ] Review workbench, queue, webhooks
- [ ] Model leaderboard, cost cascade, public demo

## License

[MIT](LICENSE)
