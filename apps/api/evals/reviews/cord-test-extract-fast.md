# Manual review: extract.fast on CORD test

Every receipt the model did not get fully right against the official labels was opened and read by eye. Reviewed 2026-12-19 by the project author. The published score is unchanged by this review; it records where the model and the labels disagree, and why.

Run: `evals/results/cord-test/extract.fast.json` (gemini-3.5-flash-lite, prompt `receipt_v1`). Official score: 90 of 100 receipts with every amount right.

## Summary

**No value was misread.** In all ten receipts the disagreement is about whether a printed amount belongs to a field, not about what the amount is.

| Verdict | Receipts | Meaning |
|---|---|---|
| Label missing | 2 | The value is clearly printed and the label omits it. The model is right |
| Label convention | 2 | The label applies a convention the printed text does not show |
| Ambiguous | 6 | A reasonable reader could go either way |
| Model error | 0 | |

## Receipts

| Receipt | Field | Label | Model | What is printed | Verdict |
|---|---|---|---|---|---|
| cord-test-037 | total | none | 20.000 | `TOTAL 20.000` | Label missing |
| cord-test-095 | change | none | 201 | `KEMBALI 201` (change) | Label missing |
| cord-test-018 | subtotal, total | total 156000 | subtotal 156000 | Only `Sub Total 156000`; no total line | Label convention: the only sum is labelled as the total |
| cord-test-071 | subtotal, total | total 198000 | subtotal 198000 | Only `Sub Total 198000`; no total line | Label convention, as above |
| cord-test-031 | discount | none | -85,500 | `Disc -100%(ITM06) -85,500` under an item | Ambiguous: the label records it as an item discount |
| cord-test-033 | discount | none | -67,000 | `Disc -100%(ITM06) -67,000` under an item | Ambiguous, as above |
| cord-test-036 | subtotal | 40,000 | none | An unlabelled `40,000` beside `ITEMS:1`, then `Total 40,000` | Ambiguous: the model did not name an unlabelled line |
| cord-test-089 | subtotal | 40,000 | none | Same layout as 036 | Ambiguous, as above |
| cord-test-027 | cash, card | cash 61,600 | card 61,600 | `CHARGES 61,600`, no other payment line | Ambiguous: "charges" usually means card |
| cord-test-099 | service | none | 0 | `BIAYA TAMBAHAN 0` (additional charge) | Ambiguous: a printed zero |

## What this changes

- The headline stays on the official labels. Adjusting the scoring after seeing the results would flatter it.
- Two rules are worth deciding before the next prompt version, and then holding fixed: whether a printed zero counts as a value, and whether an item-level discount counts as the receipt's discount.
- For the confidence work that comes next, these are exactly the fields a reviewer should see. Field-role ambiguity, not misreading, is the error to detect.
