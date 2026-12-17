from __future__ import annotations

from typing import Protocol

from fx.types import FxSnapshot


class FxProvider(Protocol):
    name: str

    def fetch(self, base: str = "USD") -> FxSnapshot:
        ...
