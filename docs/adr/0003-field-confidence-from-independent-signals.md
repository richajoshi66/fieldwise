# 3. Field confidence from independent signals, calibrated on held-out data

Date: 2026-12-20
Status: accepted

## Context

The point of Fieldwise is to say which extracted fields can be trusted without a person checking them. That needs a number per field that means what it says: of the fields scored 0.99, about 99 in 100 should be right. It also needs a threshold chosen in advance, so the share of fields accepted automatically, and the error rate among them, can be measured honestly.

The baseline (ADR 2) gets about 98% of CORD amount fields right. A manual review of its mistakes found no misread digits. The errors were about which field a printed amount belongs to, plus gaps in the dataset's labels. So a useful confidence signal has to catch assignment errors, not only reading errors.

Several choices had reasonable alternatives.

## Decision

1. **The model's own confidence is not a signal.** Asking a language model how sure it is gives a number that is poorly calibrated and costs a call. The signals are things code can check:
   - **agreement**: a second reading of the same receipt, sampled at temperature 1 (`extract.fast.sample`), gives the same normalised value;
   - **grounding**: the value appears in independent OCR of the page;
   - **validators**: arithmetic between fields holds (items sum to the subtotal, subtotal plus adjustments gives the total, cash minus total gives the change).

2. **Grounding uses a separate OCR engine, not the dataset's word boxes.** CORD ships word boxes only for the words its annotators labelled. Grounding against them would quietly consult the answer key: an amount the annotators missed would look unprinted. RapidOCR (Apache-2.0, PP-OCR models on ONNX Runtime) reads the same JPEG the model saw. Its output is committed, so CI and replays do not need the engine.

3. **A logistic regression, without isotonic recalibration.** The blueprint planned logistic regression followed by isotonic calibration. With 800 validation fields and only 6 errors, isotonic regression would fit noise. Five binary features and an intercept is a model small enough to read and to trust at this sample size. The fitted coefficients are a versioned JSON file in the package; serving applies them with plain arithmetic, so the API does not depend on scikit-learn.

4. **Fit on validation, report on test, thresholds chosen in advance.** The model and the accept thresholds are fitted on CORD's validation split only, then applied unchanged to the test split. Results report coverage and accepted accuracy with 95% Wilson intervals, because the error counts are small.

5. **Agreement comes from the same model, sampled.** A second, different model would be a more independent reading. On the free API tier the stronger model's daily quota is too small for 200 receipts, so the second reading is the same model at temperature 1. This is a self-consistency check: it catches unstable answers, not answers the model gets wrong the same way every time.

## Consequences

- Confidence covers the eight amount fields. Line items are scored by price F1 and get no per-item confidence yet.
- Self-consistency cannot catch systematic errors, such as treating a printed "Sub Total" as the total every time. Validators and, later, a second model are the defence there.
- The OCR engine adds an optional dependency group (`ocr`). The confidence model adds scikit-learn to the `evals` group only.
- When a second model becomes affordable, it replaces the sampled reading as the agreement signal; the features and the evaluation do not change.

## Outcome on CORD (2026-12-20)

The machinery works end to end, but CORD cannot show whether the confidence is useful. Almost every remaining error on both splits is a labelling convention or gap, where the value is printed on the page and the checks confirm it. The three real model errors on validation are assignment errors (e-wallet payments filed as card, a voucher read as cash), and the signals flagged only one. No threshold chosen on validation met its target on test. The numbers and the reasoning are in [the evaluation README](../../apps/api/evals/README.md#first-result-nothing-to-catch). This decision stands; what changes is the benchmark, which needs documents with real, verifiable extraction errors.

## Outcome on degraded CORD (2026-12-20)

On the same receipts degraded to poor-photo quality (`evals/degrade.py`), the model makes real misreadings and the signals separate them: disagreeing readings are right 7% of the time, values missing from the OCR 54%, values found in it 97.5%. At a threshold chosen on validation, 21% of test fields go to review and 80 of 99 errors are caught. Thresholds are slightly optimistic on test because the degraded test split is harder than validation. A signal for fields the model left empty is the clearest gap.
