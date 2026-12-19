import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals.cassette import CassetteModel, MissingRecordingError, request_key
from fieldwise.ai.port import (
    ImagePart,
    ModelSpec,
    StructuredRequest,
    StructuredResponse,
    Usage,
)

SPEC = ModelSpec("extract.fast", "fake", "fake-1")
REQUEST = StructuredRequest(
    "Transcribe.", (ImagePart(b"jpeg-1", "image/jpeg"), "Extract."), {"type": "object"}, "v1"
)


def saved_recordings(directory: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))]


class CountingModel:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, spec: ModelSpec, _request: StructuredRequest) -> StructuredResponse:
        self.calls += 1
        return StructuredResponse('{"ok": true}', Usage(100, 10, 5), f"{spec.model}-v", 1234.56)


async def test_record_calls_once_then_reuses_the_recording(tmp_path: Path) -> None:
    inner = CountingModel()
    cassette = CassetteModel(tmp_path, "record", inner)

    first = await cassette.generate(SPEC, REQUEST)
    second = await cassette.generate(SPEC, REQUEST)

    assert inner.calls == 1
    assert second == replace(first, latency_ms=1234.6)
    [saved] = saved_recordings(tmp_path)
    assert saved["usage"] == {"input_tokens": 100, "output_tokens": 10, "thinking_tokens": 5}
    assert saved["provider_model"] == "fake-1-v"
    assert "jpeg-1" not in json.dumps(saved)


async def test_replay_needs_no_model_and_reads_recordings(tmp_path: Path) -> None:
    await CassetteModel(tmp_path, "record", CountingModel()).generate(SPEC, REQUEST)

    replayed = await CassetteModel(tmp_path, "replay").generate(SPEC, REQUEST)

    assert replayed.text == '{"ok": true}'


async def test_replay_without_a_recording_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MissingRecordingError, match=r"extract\.fast"):
        await CassetteModel(tmp_path, "replay").generate(SPEC, REQUEST)


async def test_live_mode_always_calls_and_saves_nothing(tmp_path: Path) -> None:
    inner = CountingModel()
    cassette = CassetteModel(tmp_path, "live", inner)

    await cassette.generate(SPEC, REQUEST)
    await cassette.generate(SPEC, REQUEST)

    assert inner.calls == 2
    assert saved_recordings(tmp_path) == []


def test_recording_modes_need_a_real_model(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="record"):
        CassetteModel(tmp_path, "record")


@pytest.mark.parametrize(
    "change",
    [
        lambda s, r: (replace(s, model="fake-2"), r),
        lambda s, r: (replace(s, options={"thinking_level": "low"}), r),
        lambda s, r: (s, replace(r, instructions="Different.")),
        lambda s, r: (s, replace(r, prompt_version="v2")),
        lambda s, r: (s, replace(r, json_schema={"type": "array"})),
        lambda s, r: (s, replace(r, parts=(ImagePart(b"jpeg-2", "image/jpeg"), "Extract."))),
    ],
)
def test_anything_that_shapes_the_reply_changes_the_key(change) -> None:  # type: ignore[no-untyped-def]
    spec, request = change(SPEC, REQUEST)

    assert request_key(spec, request) != request_key(SPEC, REQUEST)


def test_the_key_does_not_depend_on_the_logical_name() -> None:
    assert request_key(replace(SPEC, logical_name="alias"), REQUEST) == request_key(SPEC, REQUEST)
