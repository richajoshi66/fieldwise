"""Record model replies once; replay them for free, deterministic re-runs.

Modes
-----
replay  Only recorded replies. A missing recording is an error. No API key needed.
record  Use a recording when one exists, otherwise call the model and save the reply.
live    Always call the model; save nothing.

The key is a hash of everything that shapes the reply: provider, model, options,
instructions, schema, prompt version and the content of every part. Change any
of them and the old recording no longer applies.
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fieldwise.ai.port import (
    ImagePart,
    ModelError,
    ModelSpec,
    StructuredModel,
    StructuredRequest,
    StructuredResponse,
    Usage,
)

Mode = Literal["replay", "record", "live"]


class MissingRecordingError(ModelError):
    """Replay mode found no recording for a request."""


def request_key(spec: ModelSpec, request: StructuredRequest) -> str:
    parts = [
        {"image_sha256": hashlib.sha256(p.data).hexdigest(), "mime": p.mime_type}
        if isinstance(p, ImagePart)
        else {"text": p}
        for p in request.parts
    ]
    material = {
        "provider": spec.provider,
        "model": spec.model,
        "options": dict(sorted(spec.options.items())),
        "instructions": request.instructions,
        "schema": request.json_schema,
        "prompt_version": request.prompt_version,
        "parts": parts,
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class CassetteModel:
    """Wraps a real adapter (or none, for replay) with a directory of recordings."""

    def __init__(self, directory: Path, mode: Mode, inner: StructuredModel | None = None) -> None:
        if mode != "replay" and inner is None:
            raise ValueError(f"mode {mode!r} needs a real model to call")
        self._directory = directory
        self._mode = mode
        self._inner = inner

    def _path(self, key: str) -> Path:
        return self._directory / f"{key[:16]}.json"

    async def generate(self, spec: ModelSpec, request: StructuredRequest) -> StructuredResponse:
        key = request_key(spec, request)
        path = self._path(key)

        if self._mode != "live" and path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            return StructuredResponse(
                text=saved["text"],
                usage=Usage(**saved["usage"]),
                provider_model=saved["provider_model"],
                latency_ms=saved["latency_ms"],
                attempts=saved["attempts"],
            )
        if self._mode == "replay" or self._inner is None:
            raise MissingRecordingError(f"no recording for {spec.logical_name} at {path.name}")

        response = await self._inner.generate(spec, request)
        if self._mode == "record":
            self._directory.mkdir(parents=True, exist_ok=True)
            record = {
                "request_sha256": key,
                "logical_model": spec.logical_name,
                "provider_model": response.provider_model,
                "prompt_version": request.prompt_version,
                "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "latency_ms": round(response.latency_ms, 1),
                "attempts": response.attempts,
                "usage": {
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                    "thinking_tokens": response.usage.thinking_tokens,
                },
                "text": response.text,
            }
            path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", "utf-8")
        return response
