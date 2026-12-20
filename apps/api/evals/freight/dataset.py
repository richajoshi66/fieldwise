"""The splits of the synthetic freight pack, and the manifest that pins them.

Validation is drawn from seeds 0 to 49 and test from seeds 10000 to 10049, by
the same generator. The images are committed (``evals/freight/images/``), and
the manifest (``evals/freight/manifest/``) records each document's seed,
layout, scan strength, ground truth and the SHA-256 of its image.

Loading regenerates each invoice from its seed and checks it against the
manifest, then checks the image's hash. Recorded model replies are keyed on the
exact image bytes, and font rendering can differ slightly between Pillow builds,
so the committed images, not a fresh render, are what the evaluation reads. A
missing image is rendered, and must still match its pinned hash.

From ``apps/api``, to write the manifest after changing the generator::

    uv run python -m evals.freight.dataset --write-manifest
"""

import argparse
import hashlib
import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.freight.generate import Invoice, format_amount, generate, truth
from evals.freight.render import render

DATASET = "fieldwise-freight-synth"
VERSION = 1
SPLITS = {"validation": 0, "test": 10_000}
DOCUMENTS = 50
FREIGHT_DIR = Path(__file__).resolve().parent
MANIFEST_DIR = FREIGHT_DIR / "manifest"
IMAGES_DIR = FREIGHT_DIR / "images"


class ImageMismatchError(RuntimeError):
    """A rebuilt image differs from the one the recorded replies were made for."""


@dataclass(frozen=True)
class FreightSample:
    id: str
    image_jpeg: bytes
    truth: Mapping[str, tuple[str, ...]]
    item_amounts: tuple[str, ...]
    layout: str
    noise: str


def dataset_key(split: str) -> str:
    return f"freight-{split}"


def document_id(split: str, index: int) -> str:
    return f"{dataset_key(split)}-{index:03d}"


def invoices(split: str, limit: int | None = None) -> Iterator[tuple[int, Invoice]]:
    count = DOCUMENTS if limit is None else min(limit, DOCUMENTS)
    for index in range(count):
        seed = SPLITS[split] + index
        yield seed, generate(seed, document_id(split, index))


def item_amounts(invoice: Invoice) -> tuple[str, ...]:
    whole = invoice.currency == "JPY"
    return tuple(format_amount(item.amount, "en", whole=whole) for item in invoice.items)


def manifest_entry(seed: int, invoice: Invoice, image: bytes) -> dict[str, Any]:
    return {
        "id": invoice.id,
        "seed": seed,
        "layout": invoice.layout,
        "noise": invoice.noise,
        "image_sha256": hashlib.sha256(image).hexdigest(),
        "truth": truth(invoice),
        "item_amounts": list(item_amounts(invoice)),
    }


def _image(seed: int, invoice: Invoice, images_dir: Path, *, fresh: bool = False) -> bytes:
    path = images_dir / f"{invoice.id}.jpg"
    if path.exists() and not fresh:
        return path.read_bytes()
    image = render(invoice, seed)
    images_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(image)
    return image


def read_manifest(split: str, manifest_dir: Path = MANIFEST_DIR) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((manifest_dir / f"{split}.json").read_text("utf-8"))
    return data


def load(
    split: str,
    limit: int | None = None,
    *,
    images_dir: Path = IMAGES_DIR,
    manifest_dir: Path = MANIFEST_DIR,
) -> Iterator[FreightSample]:
    """Samples of a split, checked against the manifest. A missing image is rendered."""
    pinned = {d["id"]: d for d in read_manifest(split, manifest_dir)["documents"]}
    for seed, invoice in invoices(split, limit):
        image = _image(seed, invoice, images_dir)
        entry = manifest_entry(seed, invoice, image)
        expected = pinned.get(invoice.id)
        if expected != entry:
            what = "image" if expected and expected["truth"] == entry["truth"] else "document"
            raise ImageMismatchError(
                f"{invoice.id}: the rebuilt {what} differs from the manifest. Rendering depends on "
                "the Pillow build; restore the committed image or rewrite the manifest."
            )
        yield FreightSample(
            invoice.id,
            image,
            {name: tuple(values) for name, values in entry["truth"].items()},
            tuple(entry["item_amounts"]),
            invoice.layout,
            invoice.noise,
        )


def write_manifest(
    splits: Sequence[str], *, images_dir: Path = IMAGES_DIR, manifest_dir: Path = MANIFEST_DIR
) -> None:
    manifest_dir.mkdir(parents=True, exist_ok=True)
    for split in splits:
        documents = [
            manifest_entry(seed, invoice, _image(seed, invoice, images_dir, fresh=True))
            for seed, invoice in invoices(split)
        ]
        record = {"dataset": DATASET, "version": VERSION, "split": split, "documents": documents}
        (manifest_dir / f"{split}.json").write_text(
            json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the synthetic freight pack")
    parser.add_argument("--write-manifest", action="store_true", help="pin the current renders")
    args = parser.parse_args(argv)
    if args.write_manifest:
        write_manifest(sorted(SPLITS))
    for split in sorted(SPLITS):
        print(split, sum(1 for _ in load(split)), "documents verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
