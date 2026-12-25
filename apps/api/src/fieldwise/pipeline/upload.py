"""Turn an uploaded image into the page the pipeline reads.

Uploads are re-encoded exactly as the evaluation images were (``evals/cord.py``):
RGB JPEG, quality 90, the long side at most 1600 pixels. The confidence model
was fitted on pages prepared this way, so production pages should match them.
Camera photos are turned upright from their EXIF orientation first.
"""

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1600
JPEG_QUALITY = 90
ACCEPTED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
# Refuse images that would decode to more pixels than this (decompression bombs).
MAX_PIXELS = 40_000_000


class UnsupportedImageError(ValueError):
    """The upload is not a JPEG, PNG or WebP image we can read."""


@dataclass(frozen=True)
class PreparedPage:
    jpeg: bytes
    width: int
    height: int


def prepare_page(data: bytes) -> PreparedPage:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # Only these decoders are tried: other formats (TIFF, GIF, ...) are never
            # parsed at all, which keeps their decoders' flaws out of reach.
            with Image.open(io.BytesIO(data), formats=sorted(ACCEPTED_FORMATS)) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise UnsupportedImageError("image is too large to decode")
                upright = ImageOps.exif_transpose(image)
                rgb = upright.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombWarning, OSError) as error:
        raise UnsupportedImageError("not a JPEG, PNG or WebP image we can read") from error
    rgb.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    rgb.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return PreparedPage(out.getvalue(), rgb.width, rgb.height)
