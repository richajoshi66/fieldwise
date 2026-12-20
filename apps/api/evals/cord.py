"""The CORD receipt dataset (Park et al., 2019), as published on Hugging Face.

Source:  https://huggingface.co/datasets/naver-clova-ix/cord-v2
Licence: CC BY 4.0

The parquet file is downloaded once into ``.cache/`` (git-ignored). Images are
re-encoded as JPEG with the long side capped, which cuts request size about
tenfold without losing legibility at receipt resolutions.
"""

import io
import json
import urllib.request
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from evals import degrade

DATASET = "naver-clova-ix/cord-v2"
PARQUET_URL = (
    "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/"
    "refs%2Fconvert%2Fparquet/default/{split}/0000.parquet"
)
MAX_SIDE = 1600
JPEG_QUALITY = 90

# Where each extraction field lives in CORD's ground truth.
TRUTH_PATHS: Mapping[str, tuple[str, str]] = {
    "subtotal_price": ("sub_total", "subtotal_price"),
    "discount_price": ("sub_total", "discount_price"),
    "service_price": ("sub_total", "service_price"),
    "tax_price": ("sub_total", "tax_price"),
    "total_price": ("total", "total_price"),
    "cash_price": ("total", "cashprice"),
    "change_price": ("total", "changeprice"),
    "credit_card_price": ("total", "creditcardprice"),
}


@dataclass(frozen=True)
class TruthItem:
    name: str
    quantity: str | None
    price: str | None


@dataclass(frozen=True)
class Truth:
    """Ground truth for one receipt. A field printed twice has two values."""

    amounts: Mapping[str, tuple[str, ...]]
    items: tuple[TruthItem, ...]


@dataclass(frozen=True)
class Sample:
    id: str
    image_jpeg: bytes
    truth: Truth


def _strings(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, list):
        return tuple(str(v) for v in value if v is not None)
    return (str(value),)


def parse_truth(gt_parse: Mapping[str, Any]) -> Truth:
    amounts: dict[str, tuple[str, ...]] = {}
    for field, (section, key) in TRUTH_PATHS.items():
        block = gt_parse.get(section)
        amounts[field] = _strings(block.get(key)) if isinstance(block, dict) else ()

    menu = gt_parse.get("menu", [])
    rows = menu if isinstance(menu, list) else [menu]
    items = tuple(
        TruthItem(
            name=str(row.get("nm", "")),
            quantity=(_strings(row.get("cnt")) or (None,))[0],
            price=(_strings(row.get("price")) or (None,))[0],
        )
        for row in rows
        if isinstance(row, dict)
    )
    return Truth(amounts, items)


def prepare_image(raw: bytes) -> bytes:
    """Re-encode as JPEG with the long side at most ``MAX_SIDE`` pixels."""
    with Image.open(io.BytesIO(raw)) as image:
        rgb = image.convert("RGB")
        rgb.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        return out.getvalue()


def download(split: str, cache_dir: Path) -> Path:
    """Fetch the split's parquet file once; later calls reuse the cached copy."""
    target = cache_dir / f"{split}.parquet"
    if target.exists():
        return target
    cache_dir.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    url = PARQUET_URL.format(split=split)
    with urllib.request.urlopen(url, timeout=300) as response, partial.open("wb") as out:  # noqa: S310
        while chunk := response.read(1 << 20):
            out.write(chunk)
    partial.replace(target)
    return target


def benchmark_name(variant: str | None = None) -> str:
    """``cord`` for the clean images, ``cord-mild`` for a degraded variant."""
    return "cord" if variant is None else f"cord-{variant}"


def dataset_key(split: str, variant: str | None = None) -> str:
    """Names the directories for recordings, OCR and results: ``cord-test``, ``cord-test-mild``."""
    return f"cord-{split}" if variant is None else f"cord-{split}-{variant}"


def load(
    split: str, cache_dir: Path, limit: int | None = None, variant: str | None = None
) -> Iterator[Sample]:
    """Samples of a split; with ``variant``, images degraded by that profile (``evals.degrade``)."""
    import pyarrow.parquet as pq  # heavy; imported only when a dataset is read

    profile = None if variant is None else degrade.PROFILES[variant]
    table = pq.read_table(download(split, cache_dir))
    count = table.num_rows if limit is None else min(limit, table.num_rows)
    for index in range(count):
        row = table.slice(index, 1).to_pylist()[0]
        truth = parse_truth(json.loads(row["ground_truth"])["gt_parse"])
        image = prepare_image(row["image"]["bytes"])
        if profile is not None:
            image = degrade.degrade(image, profile)
        yield Sample(f"cord-{split}-{index:03d}", image, truth)
