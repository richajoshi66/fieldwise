# 2. Transcribe values as printed; record model replies and replay them

Date: 2026-12-19
Status: accepted

## Context

The first baseline extracts amounts from receipt photos with a language model and scores them against the CORD dataset. Two choices shape everything built on it.

**What the model returns.** Receipts print the same amount many ways: `60.000`, `60,000`, `Rp 60.000,-`, `60,000.00`. The model could be asked for a number, or for the text as printed.

**How evaluation runs.** A full run is 100 model calls per model. Free tiers are rate-limited, model outputs vary between runs, and CI should not need an API key or the network.

## Decision

1. **The model transcribes; code normalises.** The schema asks for each value exactly as printed. `fieldwise.pipeline.normalize` converts it to a decimal under written rules, covered by property tests. If the model were asked for numbers, a wrong total could be a misread or a bad conversion, and nothing would tell the two apart. The printed text is also what the evidence-grounding step will search for on the page.

2. **Every model reply is recorded and replayed.** `evals/cassette.py` keys each reply on a hash of everything that shapes it: provider, model, options, instructions, schema, prompt version and the content of every part. Recording happens once. Re-scoring after a change to the scoring code is free, deterministic and needs no key. Changing the prompt or schema changes the key, so stale replies cannot be reused by mistake.

3. **CI replays three committed receipts end to end.** No network, no key, same answer every time.

## Consequences

- Recorded replies are committed, so the published numbers can be re-derived by anyone with the public dataset.
- Normalisation assumes two-digit or no minor units. A three-digit minor unit would be misread; the module documents this.
- Latency and token figures in a replayed result are those of the original recording, not of the replay.
- Results describe the model as it answered on the recording date. Re-recording is an explicit choice (`--mode record` with the old recordings removed), not something that happens silently.
