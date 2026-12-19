# canary-module: fieldwise.pipeline.render
# canary-rule: http-only-in-adapters
from urllib import request


def fetch(url: str) -> bytes:
    return request.urlopen(url).read()
