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
- **One public dataset.** Real receipts come from CORD only; freight invoices are synthetic (see below).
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

The confidence model, fitted on degraded validation, ranks errors well: AURC 0.032 against 0.124 for accepting everything and 0.051 for agreement alone ([chart](results/risk-coverage-cord-mild.svg)). At thresholds chosen on validation:

| Target | Fields sent to review | Errors caught | Accuracy of accepted fields (95% CI) |
|---|---|---|---|
| 95% | 52 (6.5%) | 52 of 99 | 93.7% (91.7% to 95.2%) |
| 98% | 169 (21.1%) | 80 of 99 | 97.0% (95.4% to 98.1%) |
| 99% | 264 (33.0%) | 87 of 99 | 97.8% (96.1% to 98.7%) |

Reviewing a fifth of the fields catches four in five errors. The 95% and 98% targets were added after the 99% and 99.5% targets proved unreachable in the first version, to show the trade-off; their thresholds are still chosen on validation only.

### Missed fields: the label idea failed, an unreadable page did not

The first version gave every "no value, both readings agree" field the same confidence (434 test fields, 14 wrong). The plan was a signal for whether the OCR shows a field's label, such as `TOTAL` or `KEMBALI`, when the model returned nothing. It was designed and measured on **degraded validation only**:

| Candidate, on the 427 empty validation fields (8 wrong) | Fired on | Wrong among them |
|---|---|---|
| The field's label appears in the OCR | 3 | 0 |
| An OCR amount that no extracted value accounts for | 190 | 1 |
| The OCR read no amount anywhere on the page | 66 | 5 |

The label signal caught none of the misses: on a degraded receipt, the OCR loses the label along with the value. What the misses share is a page the OCR could not read. So the signal added is **`absent_on_unreadable_page`**: the model returned nothing, and independent OCR found no amount on the page either, so "not printed" cannot be checked. On test it holds up: empty fields on such pages are right 88.8% of the time (98 fields, 11 wrong), against 97.4% elsewhere (345 fields, 9 wrong). It moved AURC from 0.0339 to 0.0319 and calibration error from 0.028 to 0.025. It does not move the operating points much, because the remaining misses sit on readable pages.

### Per-field calibration: not chosen, and the test split disagrees

Fields differ: tax and change go wrong more often than total. The calibration step now also fits a model with one offset per field, and keeps it only if 5-fold cross-validation on validation (whole receipts held out together) gives a lower log loss. It did not, narrowly: 0.1554 pooled against 0.1560 per field on degraded CORD, and 0.0475 against 0.0492 on clean. So the pooled model ships.

On test, the per-field model would have ranked better (AURC 0.025 against 0.032) with the same calibration error. That result is reported, not acted on: the rule was fixed before test was looked at, and changing it after would tune on test. With 100 validation receipts, eight fields and few errors per field, the per-field offsets are estimated from a handful of errors each, and more validation data is the honest fix. The per-field breakdown at the highest reachable target is in [RESULTS.md](RESULTS.md).

Two limits remain, both visible in the numbers:

- **The targets fall short on test.** Degraded test receipts are harder than degraded validation ones (87.6% against 93.1% field accuracy), and a threshold fitted on easier data is optimistic: 93.7% at the 95% target, 97.0% at 98%, 97.8% at 99%.
- **Label noise sets a ceiling.** Of the five errors among fields that were extracted, found in the OCR and agreed on, four are labelling problems already found in the clean review, which is why 99% is out of reach on CORD whatever the signals.
## Synthetic freight invoices

A pack of commercial invoices for ocean shipments, generated by [`evals/freight/`](freight/): 50 validation documents (seeds 0 to 49) and 50 test documents (seeds 10000 to 10049). Ground truth is exact by construction. Everything is invented: company names are combinations of common words, addresses are made up, and container owner codes are random letters. Ports, HS codes, Incoterms and currencies are public reference data. The schema and generator were written for this project from those public conventions.

Each invoice has thirteen header fields of five kinds:

| Kind | Fields | Compared as |
|---|---|---|
| Identifiers | invoice no., bill of lading no., container no. | Letters and digits |
| Date | invoice date | A calendar date |
| Places | port of loading and of discharge | Words, with or without the country |
| Codes | Incoterm, currency | The code |
| Amounts | subtotal, freight, insurance, total, gross weight | The value |

Line items are scored by amount F1. The page also prints a look-alike for many fields: a booking number beside the B/L number, a seal number beside the container, net weight beside gross weight, and a sales-order reference. Freight and insurance appear only when the Incoterm puts them on the seller; otherwise the invoice prints "collect" or "by buyer".

Three layouts word and place the fields differently. Amounts are printed in English or continental style, and dates in five unambiguous styles. Each page is then "scanned" at one of three strengths: slight rotation, speckle, lower resolution, blur and JPEG compression. The 100 images are committed with a manifest of their hashes and ground truth ([`freight/manifest/`](freight/manifest/)). Recorded replies are keyed on exact image bytes, and font rendering can differ between Pillow builds, so the evaluation reads the committed images and checks them.

```bash
uv run python -m evals.freight.run --split validation --model extract.fast
uv run python -m evals.freight.calibrate
uv run --group ocr python -m evals.ocr --dataset freight --split test
```

The validators for this document type are in `fieldwise.pipeline.validators.freight`:

| Validator | Checks that |
|---|---|
| ISO 6346 check digit | The container number's check digit is valid |
| Items sum | The goods lines add up to the subtotal |
| Total | The total is the subtotal plus some of freight and insurance |
| Incoterm and charges | The charges agree with the delivery term |
| Currency | The currency is a known code |
| Date | The date is a real calendar date |

### First result, validation only

| Scan strength | Invoices | Field accuracy | Every field right |
|---|---|---|---|
| light | 13 | 100% | 13 of 13 |
| medium | 20 | 100% | 20 of 20 |
| heavy | 17 | 90.0% | 3 of 17 |

All 22 wrong fields on validation are on heavily scanned pages, and they are genuine visual confusions: `AQC869127085` for `AQCB69127085`, `OHUU3084403` for `QHUU3084403`, `1,085.05` for `1,085.65`. Identifiers suffer most: B/L numbers were wrong on 7 of 50 invoices and container numbers on 6. The ISO 6346 check digit fails on 5 of the 6 wrong container numbers. The sixth had two digits misread and still carried a valid check digit, which a single check digit cannot rule out.

Synthetic invoices are easier than real ones, so their results are reported separately from CORD and never combined.

### Test split: the ranking works, the targets fall short

Recorded on 2026-12-21 (both readings, 100 calls) and calibrated with `evals.freight.calibrate`: fitted on validation, reported on test. Full tables: [RESULTS.md](RESULTS.md#field-confidence-fieldwise-freight-synth-printed-and-scanned-at-three-strengths).

| Scan strength | Invoices | Field accuracy | Every field right |
|---|---|---|---|
| light | 14 | 100% | 14 of 14 |
| medium | 20 | 100% | 20 of 20 |
| heavy | 16 | 82.2% | 2 of 16 |

**Ranking.** The calibrated confidence orders fields far better than chance: AURC 0.0065 against 0.0569 for accepting everything and 0.0414 for agreement alone. Values found in the OCR are right 99.0% of the time; values not found, 69.5%. Fields where the two readings disagree are right 31%; fields whose validator failed, 0 of 7.

**Targets.** At the 99.5% target, 92.3% of fields are accepted and 98.8% of those are right (95% CI 97.6% to 99.4%): reviewing 7.7% of fields catches 30 of the 37 errors. Every target falls short on test, and at 98% the interval (95.0% to 97.8%) excludes the target. The test pages are harder than the validation pages: heavy scans are 82.2% right on test against 90.0% on validation, so test has 37 wrong fields to validation's 22. A threshold set where errors are rarer lets more through where they are common. Fifty validation invoices are too few to set a threshold that holds under that shift; the fix is more validation data or a margin below the target, not a different model, and neither has been done yet.

