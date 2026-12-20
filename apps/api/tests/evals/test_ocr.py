from pathlib import Path

from evals.ocr import lines_to_json, load_lines
from fieldwise.pipeline.page import Box, OcrLine


def test_ocr_lines_round_trip_through_the_committed_format(tmp_path: Path) -> None:
    lines = [
        OcrLine("TOTAL 60.000", 0.98765, Box(0.1, 0.2, 0.9, 0.25)),
        OcrLine("Kembalian", 1.0, Box(0.0, 0.3, 0.4, 0.35)),
    ]
    (tmp_path / "cord-test-000.json").write_text(lines_to_json(lines, "rapidocr x"), "utf-8")

    loaded = load_lines(tmp_path, "cord-test-000")

    assert [line.text for line in loaded] == ["TOTAL 60.000", "Kembalian"]
    assert loaded[0].score == 0.9877
    assert loaded[1].box == Box(0.0, 0.3, 0.4, 0.35)
