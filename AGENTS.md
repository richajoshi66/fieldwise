# Working in this repository

Rules for anyone changing this code, human or AI assistant. Every rule names the check that enforces it. A rule without a check is only a wish: add the check first, then the rule.

## Layout

```text
apps/api/
├── src/fieldwise/
│   ├── core/        # settings, errors, correlation ids, logs, admin token. Depends on no feature code
│   ├── ai/          # model gateway, catalogue, provider adapters
│   ├── pipeline/    # extraction, OCR, assessment, confidence, policy: pure where it can be
│   ├── store/       # tables, workflow rules, the webhook outbox, file storage
│   ├── jobs/        # the processing queue and the worker
│   ├── integrations/  # outbound clients that are not model providers (webhooks)
│   ├── features/    # vertical slices; each exposes a public API through __all__
│   └── main.py      # application factory
├── scripts/         # check_architecture.py
└── tests/
    ├── unit/  api/
    └── guardrails/  # the architecture rules and their canaries
apps/web/
├── src/
│   ├── api/         # the only code that calls the network; zod schemas for every response
│   ├── features/    # queue, workbench, automation, models, upload, command; each exposes an index.ts
│   └── lib/         # pure logic with unit tests (policy rule, review order, formatting)
└── e2e/             # Playwright journeys and axe checks against recorded API responses
docs/                # DESIGN.md and decision records (adr/)
```

## Rules

| # | Rule | Enforced by |
|---|---|---|
| 1 | Only `fieldwise.core.settings` reads the environment or defines settings classes | `check_architecture.py`: `env-only-in-settings` |
| 2 | A feature is imported only through its package root, and only names in its `__all__` | `feature-isolation`, `feature-public-api` |
| 3 | Outbound HTTP clients are imported only under `fieldwise.ai.adapters` and `fieldwise.integrations` | `http-only-in-adapters` |
| 4 | `fieldwise.core` imports nothing from `features`, `pipeline`, `ai` or `jobs` | `layering` |
| 5 | Imports are absolute and static | `no-relative-imports`, `no-dynamic-imports`, ruff `TID252` |
| 6 | Every architecture rule has a canary that must keep failing | `tests/guardrails/test_architecture_rules.py` |
| 7 | Every failure leaves the API in the standard envelope with a correlation id, and never leaks internals | `tests/api/test_error_envelope.py` |
| 8 | Code is lint-clean, formatted and passes strict type checks | ruff and mypy in CI |
| 9 | Branch coverage stays at or above 90% | `--cov-fail-under=90` in `pyproject.toml` |
| 10 | No secrets in the repository | gitleaks in pre-commit and CI |

## Commands

Run from `apps/api`:

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run python scripts/check_architecture.py
uv run pytest
```

Run from `apps/web`:

```bash
npm ci
npm run lint && npm run format:check && npm run typecheck
npm test
npm run e2e
```

The web lint also restricts `fetch` to `src/api/client.ts` and feature imports to a feature's index. Those two rules have no canary yet, so they are not in the table above.

## Conventions

- **Decide in code, speak with the model.** Anything with a right answer (a total, a check digit, a threshold, a state transition) is a pure function with unit tests. Models extract and draft; they do not decide.
- **Never log document contents, extracted values or prompts.** Log identifiers and outcomes.
- **Changing a rule** means changing the checker, its canary and the table above in the same pull request.
- **Rejecting a reasonable alternative** means writing a short decision record in `docs/adr/`.
- **The README claims only** what CI enforces or `evals/` reproduces.
- Test names state the behaviour they protect.
