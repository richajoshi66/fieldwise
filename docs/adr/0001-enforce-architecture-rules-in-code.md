# 1. Enforce architecture rules in code, and prove the checks with canaries

Date: 2026-12-19
Status: accepted

## Context

This service will grow from one endpoint into several features, a document pipeline, model adapters and background jobs. A few structural rules keep that manageable:

- configuration is read in one place;
- features talk to each other only through a declared public API;
- outbound HTTP happens only in adapters;
- the core layer does not depend on feature code.

Rules like these usually live in a document and erode quietly. That risk is higher when AI coding assistants write much of the code, because an assistant follows the patterns it sees and has no memory of a convention agreed last month.

## Options

1. **Convention and review.** No tooling. Cheap, and it fails silently.
2. **`import-linter`.** A maintained tool with layer and independence contracts. It covers the layering and isolation rules well. It does not cover reading the environment, limiting imports to a package's `__all__`, or dynamic imports, and it analyses an installed package, which makes it awkward to test a rule against a snippet of bad code.
3. **A small checker of our own** built on `ast`, about 250 lines, with a function that checks one module's source.

## Decision

Option 3. `apps/api/scripts/check_architecture.py` implements the rules and runs in CI.

Each rule also has a **canary**: a file of deliberately bad code under `tests/guardrails/canaries/` whose header names the rule that must reject it. A test feeds every canary to the checker and fails if the rule does not fire. A second test fails if any rule has no canary.

## Consequences

- A rule cannot be weakened or removed without a test going red. Disabling the HTTP rule locally fails two canaries.
- The checker is ours to maintain. It is small, typed and tested; if the rules grow complicated, moving the import contracts to `import-linter` remains possible.
- The check is syntactic. It does not see imports built from strings, which is why dynamic imports are themselves forbidden.
- New packages such as `pipeline`, `ai` and `jobs` are already named in the rules, so the constraints apply from their first commit.
