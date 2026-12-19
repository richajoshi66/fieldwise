# Evaluation

How extraction quality is measured, and how to reproduce every published number. Current results are in [RESULTS.md](RESULTS.md).

## Reproduce

From `apps/api`:

```bash
uv sync
uv run python -m evals.run --model extract.fast      # replays committed recordings
uv run python -m evals.run --model extract.strong
```

Replay needs no API key. The first run downloads the CORD test split (about 234 MB) into `.cache/`.

To call a model for anything not yet recorded, set `FIELDWISE_GEMINI_API_KEY` in `apps/api/.env` and add `--mode record`. `--rpm` caps request starts a minute; `--limit` runs the first N receipts only.

## Dataset

[CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), test split, 100 photographed Indonesian shop receipts with human-labelled fields. Licence CC BY 4.0. Park et al., "CORD: A Consolidated Receipt Dataset for Post-OCR Parsing", 2019.

Images are re-encoded as JPEG with the long side at most 1600 pixels before they are sent.

## What is measured

Eight amount fields per receipt: subtotal, discount, service charge, tax, total, cash tendered, change, and card payment. Most receipts print only some of them: total on 95 of 100, discount on 6.

Each field on each receipt gets one outcome:

| Outcome | Meaning |
|---|---|
| correct | Printed, and extracted with the right value |
| wrong | Printed, but extracted with a different value |
| missed | Printed, but not extracted |
| invented | Not printed, but a value was extracted |
| correctly absent | Not printed, and not extracted |

Values are compared after normalisation (`fieldwise.pipeline.normalize`), so `60.000`, `60,000` and `Rp 60.000,-` are equal. Where the ground truth lists a field twice, matching either value counts.

| Metric | Definition |
|---|---|
| All amounts right | Share of receipts on which none of the eight fields is wrong, missed or invented. The strictest number, and the closest to "no human needed" |
| Field accuracy | Share of all receipt-field pairs that are correct or correctly absent |
| Invented values | Count of values extracted that are not printed. The failure that is hardest to catch by eye |
| Item price F1 | Line items matched on normalised price, as a multiset, micro-averaged |
| Latency, tokens | From the original recording |

## Known limits

- **Item names are not scored.** CORD's labels transcribe noisy prints; matching names needs a tolerance rule that has not been chosen yet.
- **Ground truth has errors of its own.** Where a model and the label disagree, the label is not always right. Disagreements will be reviewed by hand before conclusions are drawn from them.
- **One dataset, one language, one document type.** Invoices and freight documents come next.
- **No confidence yet.** This baseline answers every field. Deciding which answers to trust is the next milestone.
