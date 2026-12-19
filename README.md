# Fieldwise

Document extraction that knows which fields it is unsure about.

> **Status: early development.** The API foundation and its quality gates are in place. Extraction, confidence calibration and the review workbench are not built yet, so there are no results to report. Numbers will appear on this page only when `evals/` can reproduce them.

## Why this exists

Teams that process invoices, bills of lading and packing lists can get a language model to extract most fields correctly with little effort. The trouble is "most". Nobody can post an invoice whose total is right 95% of the time, so in practice a person rechecks every document and the automation saves little.

The useful question is not "how accurate is extraction on average?" but "which fields can be trusted without a human?" Fieldwise is being built to answer that: every extracted field gets a calibrated probability of being correct, confident fields go straight through, and only doubtful ones reach a reviewer.

The design is in [docs/DESIGN.md](docs/DESIGN.md).

## What is here today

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
- [ ] Dataset scripts and a baseline extractor with schema-enforced output; first results table
- [ ] Evidence grounding, validators, agreement between runs, calibrated confidence
- [ ] Review workbench, queue, webhooks
- [ ] Model leaderboard, cost cascade, public demo

## License

[MIT](LICENSE)
