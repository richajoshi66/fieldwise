# Changelog

Notable changes to Fieldwise. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Added

- API foundation: application factory, `GET /health`, typed settings read in one module.
- One error envelope for every failure, a correlation id on every request, structured JSON logs.
- Architecture rules checked from source, with a canary for every rule.
- Pull-request workflow: lint, format, strict types, architecture rules, tests with a 90% branch-coverage floor, dependency audit, secret scan.
