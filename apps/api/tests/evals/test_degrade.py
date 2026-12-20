import io
from pathlib import Path

import pytest
from PIL import Image

from evals import cord
from evals.degrade import PROFILES, Profile, degrade

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "cord" / "cord-test-000.jpg"


def test_degrading_shrinks_greys_and_compresses_the_image() -> None:
    original = FIXTURE.read_bytes()

    degraded = degrade(original, PROFILES["mild"])

    with Image.open(io.BytesIO(original)) as before, Image.open(io.BytesIO(degraded)) as after:
        assert after.mode == "L"
        assert after.size == (round(before.width * 0.5), round(before.height * 0.5))
    assert len(degraded) < len(original) / 4


def test_degrading_is_deterministic_so_recordings_stay_valid() -> None:
    original = FIXTURE.read_bytes()

    assert degrade(original, PROFILES["mild"]) == degrade(original, PROFILES["mild"])


def test_a_profile_without_blur_skips_the_blur_step() -> None:
    degraded = degrade(FIXTURE.read_bytes(), Profile(scale=1.0, blur_radius=0, jpeg_quality=50))

    with Image.open(io.BytesIO(degraded)) as image:
        assert image.mode == "L"


@pytest.mark.parametrize(
    "values", [(0.0, 1.0, 20), (1.5, 1.0, 20), (0.5, -1.0, 20), (0.5, 1.0, 0), (0.5, 1.0, 99)]
)
def test_invalid_profiles_are_refused(values: tuple[float, float, int]) -> None:
    with pytest.raises(ValueError, match="invalid degradation profile"):
        Profile(*values)


def test_each_variant_has_its_own_directories() -> None:
    assert cord.dataset_key("test") == "cord-test"
    assert cord.dataset_key("test", "mild") == "cord-test-mild"
    assert cord.benchmark_name() == "cord"
    assert cord.benchmark_name("mild") == "cord-mild"
