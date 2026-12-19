"""Logical model names, mapped to concrete provider models by a TOML file.

Code asks for ``extract.fast``; the catalogue decides that this currently means a
particular provider and model. Changing models is a configuration change.

    [models."extract.fast"]
    provider = "gemini"
    model = "gemini-3.5-flash-lite"

    [models."extract.fast".options]
    thinking_level = "minimal"
"""

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fieldwise.ai.port import ConfigurationError, ModelSpec


class ModelCatalog:
    def __init__(self, specs: Mapping[str, ModelSpec]) -> None:
        self._specs = dict(specs)

    @classmethod
    def from_toml(cls, text: str) -> "ModelCatalog":
        data: dict[str, Any] = tomllib.loads(text)
        specs: dict[str, ModelSpec] = {}
        for name, entry in data.get("models", {}).items():
            try:
                provider, model = str(entry["provider"]), str(entry["model"])
            except KeyError as missing:
                raise ConfigurationError(f"model {name!r} is missing {missing}") from None
            options = {key: str(value) for key, value in entry.get("options", {}).items()}
            specs[name] = ModelSpec(name, provider, model, options)
        return cls(specs)

    @classmethod
    def from_file(cls, path: Path) -> "ModelCatalog":
        return cls.from_toml(path.read_text(encoding="utf-8"))

    def resolve(self, logical_name: str) -> ModelSpec:
        try:
            return self._specs[logical_name]
        except KeyError:
            known = ", ".join(sorted(self._specs)) or "none"
            raise ConfigurationError(
                f"unknown model {logical_name!r}; known models: {known}"
            ) from None

    def names(self) -> list[str]:
        return sorted(self._specs)
