# CORD fixtures

Three receipts from the test split of the CORD dataset, used by the replay smoke test.

- Source: [naver-clova-ix/cord-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), from Park et al., "CORD: A Consolidated Receipt Dataset for Post-OCR Parsing" (2019).
- Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Changes: images re-encoded as JPEG with the long side capped at 1600 pixels; `ground_truth.json` holds each receipt's `gt_parse` unchanged.
- `cassettes/` holds the recorded replies of the `extract.fast` model to these exact images.
