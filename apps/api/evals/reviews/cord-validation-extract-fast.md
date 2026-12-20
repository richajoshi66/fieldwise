# Manual review: extract.fast on CORD validation

Date: 2026-12-20. Every wrong field on the validation split (6 of 800), checked against the receipt image. The score in `RESULTS.md` stays on the official labels; this file explains it.

| Receipt | Field | Model | Label | What the receipt shows | Verdict |
|---|---|---|---|---|---|
| 004 | subtotal | not given | 41,000 | An unlabelled `41,000` under `ITEMS :1`, then `Total 41,000` | Ambiguous: an unlabelled line |
| 012 | card payment | 72.000 | not given | `GoPay 72.000` | E-wallet filed as card. The schema has no e-wallet field |
| 029 | discount | not given | `Discount(0%)` | `Discount (0 %)` with no amount | Label error: the label holds the caption, not an amount. The model is right |
| 032 | card payment | 6.000 | not given | `Go-Pay static QR 6.000` | E-wallet filed as card, as in 012. The two readings disagreed |
| 038 | subtotal | 20,000 | not given | `TT ·20,000` above `TOTAL ·20,000` | Ambiguous: "TT" is not defined on the receipt |
| 090 | cash | 70000.00 | not given | `OFFLINE PROMO 70000.00` | Model error: a promotion voucher is not cash |

## Summary

- No misread digits, as on the test split.
- One clear model error (090), and two that the schema invites (012, 032: "amount paid by card" is the closest field to an e-wallet payment). These are assignment errors a confidence model should flag. Of the three, only 032 got a weak signal (the readings disagreed); 090 passed the change check (70,000 − 70,000 = 0).
- One label error (029) and two ambiguous lines (004, 038), which no check on the page can or should flag.

Follow-up: the schema needs a field for e-wallet and voucher payments, or an explicit "other payment" field, so the model is not forced to choose between card and cash.
