# Evaluation

How extraction quality is measured, and how to reproduce every published number. Current results are in [RESULTS.md](RESULTS.md).

## Reproduce

From `apps/api`:

```bash
uv sync
uv run python -m evals.run --model extract.fast                       # replays committed recordings
uv run python -m evals.run --model extract.fast.sample
uv run python -m evals.run --model extract.fast --split validation
uv run python -m evals.calibrate                                      # field confidence, see below
```

Replay needs no API key. The first run downloads the CORD splits (about 234 MB each) into `.cache/`.

To call a model for anything not yet recorded, set `FIELDWISE_GEMINI_API_KEY` in `apps/api/.env` and add `--mode record`. `--rpm` caps request starts a minute; `--limit` runs the first N receipts only.

## Dataset

[CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), validation and test splits, 100 photographed Indonesian shop receipts with human-labelled fields. Licence CC BY 4.0. Park et al., "CORD: A Consolidated Receipt Dataset for Post-OCR Parsing", 2019.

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
- **The stronger model is only partly recorded.** `extract.strong` hit the free API tier's daily quota after 14 receipts, so it has no published result yet.

## Field confidence

Every amount field gets a probability that it is right, from signals the code can check rather than from the model's opinion of itself. Design and alternatives: [decision record 3](../../docs/adr/0003-field-confidence-from-independent-signals.md).

| Signal | How it is computed |
|---|---|
| Agreement | A second reading of the receipt by the same model, sampled at temperature 1 with a fixed seed (`extract.fast.sample`), gives the same normalised value |
| Grounding | The value appears in independent OCR of the same image (RapidOCR, committed in [`ocr/`](ocr/)). CORD's own word boxes are not used: they cover only labelled words, so using them would consult the answer key |
| Validators | Items sum to the subtotal or total; subtotal plus some of discount, service and tax gives the total; cash minus total gives the change. Amounts match up to printing rounding: 0.2% or one unit (`fieldwise.pipeline.validators.arithmetic`) |

A logistic regression over those signals is fitted on the **validation** split and saved as [`receipt_v1-cord.json`](../src/fieldwise/pipeline/calibration/receipt_v1-cord.json). Thresholds for 99% and 99.5% accuracy are chosen on validation too, then applied unchanged to the **test** split, where every reported number comes from.

| Metric | Definition |
|---|---|
| Risk-coverage curve | Error rate among accepted fields against the share accepted, as the threshold falls ([chart](results/risk-coverage-cord.svg)) |
| AURC | Area under that curve. Lower means errors are ranked as less confident |
| Expected calibration error | Gap between stated confidence and observed accuracy, over ten equal-width bins |
| Straight-through rate | Share of receipts on which all eight fields clear the threshold |

To redo the OCR (an optional dependency group, not needed for replay): `uv run --group ocr python -m evals.ocr --split test`.

### First result: nothing to catch

On CORD test the signals rank fields a little better than accepting everything (AURC 0.0112 against 0.0163), but neither target holds. The 99.5% threshold accepted 57.6% of fields at 98.9% accuracy (95% interval 97.5% to 99.5%); the 99% threshold accepted every field at 98.4%.

The error list explains most of it. All 13 wrong test fields come from the ten receipts [reviewed by hand](reviews/cord-test-extract-fast.md): the model copied a value that is printed, and the label files it differently or leaves it out. The value is on the page, so grounding confirms it; in all but one case the two readings agree too. On validation, 6 of 800 fields are wrong ([review](reviews/cord-validation-extract-fast.md)): one label error, two ambiguous lines, and three real assignment errors (two e-wallet payments put in the card field, a promotion voucher read as cash). The signals flagged only one of those three. Neither split has a single misread digit, and 6 errors is too few to fit anything but a weak model.

Two observations do hold. Grounding failures come from OCR, not from invented values: the 27 extracted values not found in the OCR were all right. And the first validator version failed on rounding and tax-inclusive prices; those were fixed using the validation split only, and no remaining validator failure on test marks a wrong field.

So CORD at this model's accuracy cannot test whether confidence works. That needs documents where the extractor makes real, verifiable mistakes.

### Degraded receipts: the signals work

The same receipts and the same labels, with every image degraded to the quality of a poor phone photo: half the resolution, greyscale, a 0.8-pixel blur and JPEG quality 20 (`evals/degrade.py`, profile `mild`, deterministic). The level was chosen on 20 validation receipts only, between `mild` (90% of fields right) and a harsher profile (72%, mostly unreadable, dropped). OCR reads the same degraded image, so grounding gets harder too.

```bash
uv run python -m evals.run --model extract.fast --variant mild
uv run python -m evals.calibrate --variant mild
```

Field accuracy falls to 93.1% on validation and 87.6% on test, and the errors are now real misreadings: `18.182` for `18,181`, `5.000` for `8,000`. On the 800 test fields (99 wrong):

| Fields where | Fields | Accuracy |
|---|---|---|
| the two readings disagree | 72 | 6.9% |
| the value is not found in the OCR | 159 | 53.5% |
| the value is found in the OCR | 198 | 97.5% |
| a validator failed | 16 | 25.0% |

The confidence model, fitted on degraded validation, ranks errors well: AURC 0.034 against 0.124 for accepting everything and 0.051 for agreement alone ([chart](results/risk-coverage-cord-mild.svg)). At thresholds chosen on validation:

| Target | Fields sent to review | Errors caught | Accuracy of accepted fields (95% CI) |
|---|---|---|---|
| 95% | 62 (7.8%) | 61 of 99 | 94.9% (93.0% to 96.2%) |
| 98% | 169 (21.1%) | 80 of 99 | 97.0% (95.4% to 98.1%) |

Reviewing a fifth of the fields catches four in five errors. The 95% and 98% targets were added after the 99% and 99.5% targets proved unreachable here, to show the trade-off; their thresholds are still chosen on validation only.

Three limits, all visible in the numbers:

- **Both targets fall slightly short on test.** Degraded test receipts are harder than degraded validation ones (87.6% against 93.1% field accuracy), and a threshold fitted on easier data is optimistic. More validation data, and calibration per field, are the remedies.
- **"Not printed" answers are hard to judge.** The biggest group, no value with both readings agreeing (434 fields, 14 wrong), shares one confidence, so a threshold takes all of it or none. A signal for that case is missing: whether the OCR shows the field's label, such as `TOTAL` or `KEMBALI`, when the model returned nothing.
- **Label noise sets a ceiling.** Of the five errors among fields that were extracted, found in the OCR and agreed on, four are labelling problems already found in the clean review, which is why 99% is out of reach on CORD whatever the signals.
