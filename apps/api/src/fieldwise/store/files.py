"""Where page images live. Locally a folder; in deployment an object store behind
the same two methods (its adapter belongs in ``fieldwise.integrations``)."""

import re
from pathlib import Path
from typing import Protocol

_KEY = re.compile(r"^[a-z0-9][a-z0-9/_.-]*$")


class FileStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes | None: ...

    def delete(self, key: str) -> None: ...


class InvalidKeyError(ValueError):
    """A key that could escape the store's root, or is otherwise malformed."""


def _check(key: str) -> str:
    if not _KEY.match(key) or ".." in key or "//" in key:
        raise InvalidKeyError(f"invalid storage key: {key!r}")
    return key


class LocalFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def put(self, key: str, data: bytes) -> None:
        path = self.root / _check(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes | None:
        path = self.root / _check(key)
        return path.read_bytes() if path.is_file() else None

    def delete(self, key: str) -> None:
        (self.root / _check(key)).unlink(missing_ok=True)
