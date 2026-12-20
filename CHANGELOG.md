# Changelog

Notable changes to Fieldwise. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Added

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
