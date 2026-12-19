"""One entry point for model calls: resolve the logical name, pick the adapter, call it.

Every model call in the codebase goes through ``ModelGateway.generate``. That is
the single place to add the cost ledger, budget checks and tracing.
"""

from collections.abc import Mapping

from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.port import (
    ConfigurationError,
    StructuredModel,
    StructuredRequest,
    StructuredResponse,
)


class ModelGateway:
    def __init__(self, catalog: ModelCatalog, adapters: Mapping[str, StructuredModel]) -> None:
        self._catalog = catalog
        self._adapters = dict(adapters)

    async def generate(self, logical_name: str, request: StructuredRequest) -> StructuredResponse:
        spec = self._catalog.resolve(logical_name)
        adapter = self._adapters.get(spec.provider)
        if adapter is None:
            raise ConfigurationError(
                f"no adapter for provider {spec.provider!r} (model {logical_name!r})"
            )
        return await adapter.generate(spec, request)
