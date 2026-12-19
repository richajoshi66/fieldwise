"""Turn a Pydantic model into a self-contained JSON Schema for a model provider.

Pydantic emits ``$defs`` and ``$ref`` for nested models. Provider support for
references varies, so they are inlined, and the cosmetic ``title`` keys that
only cost tokens are dropped. Field ``description`` text is kept: it is part of
the instructions the model sees.
"""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

_DROP = frozenset({"title", "$defs"})


def response_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The JSON Schema of ``model``, with every reference inlined."""
    schema = model.model_json_schema()
    definitions: Mapping[str, Any] = schema.get("$defs", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                return inline(definitions[ref.removeprefix("#/$defs/")])
            return {key: inline(value) for key, value in node.items() if key not in _DROP}
        if isinstance(node, list):
            return [inline(item) for item in node]
        return node

    result: dict[str, Any] = inline(schema)
    return result
