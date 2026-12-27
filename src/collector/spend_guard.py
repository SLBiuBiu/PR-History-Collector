from __future__ import annotations

import math


class SpendLimitExceeded(Exception):
    def __init__(self, spent_usd: float):
        self.spent_usd = spent_usd
        super().__init__(f"Embedding spend ${spent_usd:.2f} exceeded limit")


class SpendGuardNotSeeded(RuntimeError):
    """The guard was not seeded from the stored pending-token backlog, so the spend check would under-count."""


class SpendGuard:
    def __init__(self, limit_usd: float, rate_per_1k: float = 0.00011, initial_tokens: int = 0):
        # A nan or inf limit (or one <= 0) would make check() never halt, or halt on the first token.
        if not math.isfinite(limit_usd) or limit_usd <= 0:
            raise ValueError(f"spend limit must be a finite number greater than 0, got {limit_usd!r}")
        self.limit_usd = limit_usd
        self.rate_per_1k = rate_per_1k
        self._tokens = initial_tokens

    @property
    def tokens(self) -> int:
        return self._tokens

    @property
    def spent_usd(self) -> float:
        return self._tokens / 1000.0 * self.rate_per_1k

    def check(self) -> None:
        if self.spent_usd > self.limit_usd:
            raise SpendLimitExceeded(self.spent_usd)

    def add_tokens(self, n: int) -> None:
        self._tokens += n
        self.check()
