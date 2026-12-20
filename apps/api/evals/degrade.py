"""Degraded copies of the evaluation images, so the extractor makes real mistakes.

On clean CORD photos the model misreads nothing, so confidence has no reading
errors to find (see the evaluation README). A degraded copy keeps the same
receipt and the same labels, but at the quality of a poor phone photo or a
fax: lower resolution, greyscale, a little blur and heavy JPEG compression.

Every step is deterministic, so a profile always produces the same bytes and
the recorded model replies stay valid.
"""

import io
from dataclasses import dataclass

from PIL import Image, ImageFilter


@dataclass(frozen=True)
class Profile:
    scale: float  # fraction of the prepared image's width and height
    blur_radius: float  # Gaussian blur, in pixels of the scaled image
    jpeg_quality: int

    def __post_init__(self) -> None:
        if not (0 < self.scale <= 1 and self.blur_radius >= 0 and 1 <= self.jpeg_quality <= 95):
            raise ValueError(f"invalid degradation profile: {self}")


PROFILES: dict[str, Profile] = {
    "mild": Profile(scale=0.5, blur_radius=0.8, jpeg_quality=20),
}


def degrade(image_jpeg: bytes, profile: Profile) -> bytes:
    with Image.open(io.BytesIO(image_jpeg)) as image:
        grey = image.convert("L")
    width, height = grey.size
    size = (max(1, round(width * profile.scale)), max(1, round(height * profile.scale)))
    small = grey.resize(size, Image.Resampling.BILINEAR)
    if profile.blur_radius:
        small = small.filter(ImageFilter.GaussianBlur(profile.blur_radius))
    out = io.BytesIO()
    small.save(out, format="JPEG", quality=profile.jpeg_quality)
    return out.getvalue()
