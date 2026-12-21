# End-to-end fixtures

Responses recorded from the API after seeding the demo database (`evals/seed_demo.py`), so the
browser tests run against real data without a database. `mock-api.ts` serves them and applies the
same review rules as the server (versions, `If-Match`, `412` with the current field).

- `documents.json`: the first six documents of the review queue.
- `document.json`, `document-2.json`: two of them in full, with their fields and checks.
- `policies.json`, `metrics.json`: the receipt policy with its operating curves, and the metrics.
- `document-types.json`, `leaderboard.json`: the catalogue and the model comparison.
- `page.jpg`: the page image of `document.json`.

The receipt comes from the test split of the CORD dataset:

- Source: [naver-clova-ix/cord-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), from
  Park et al., "CORD: A Consolidated Receipt Dataset for Post-OCR Parsing" (2019).
- Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Changes: the image was degraded by the evaluation's "mild" scan simulation (`evals/degrade.py`),
  and the answer keys in the JSON are the dataset's own `gt_parse` values.

To re-record after a contract change: seed the database, start the API, then fetch the same
endpoints into these files.
