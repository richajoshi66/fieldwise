# Changelog

Notable changes to Fieldwise. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Added

- Model layer: logical model names in `config/models.toml`, a gateway, and a Gemini adapter with schema-constrained JSON and bounded, hint-aware retries.
- Receipt extraction validated against a Pydantic schema; amount normalisation with property tests.
- Evaluation harness for the CORD receipt dataset with record-and-replay of model replies, a replay smoke test in CI, and a first baseline with a manual review of every imperfect receipt.
- API foundation: application factory, `GET /health`, typed settings read in one module.
- One error envelope for every failure, a correlation id on every request, structured JSON logs.
- Architecture rules checked from source, with a canary for every rule.
- Pull-request workflow: lint, format, strict types, architecture rules, tests with a 90% branch-coverage floor, dependency audit, secret scan.
