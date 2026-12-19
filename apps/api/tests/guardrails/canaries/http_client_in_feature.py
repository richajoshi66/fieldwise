# canary-module: fieldwise.features.documents.service
# canary-rule: http-only-in-adapters
import httpx


def fetch(url: str) -> bytes:
    return httpx.get(url).content
