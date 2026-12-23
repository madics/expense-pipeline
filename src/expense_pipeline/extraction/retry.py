"""Rate limiting and retries for temporary API errors."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable

from ..errors import ExtractionError, FatalError

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
BASE_DELAY = 2.0
MAX_DELAY = 60.0
# A longer wait than this is not a short-term limit, so the run stops and resumes later.
MAX_RETRY_AFTER = 120.0


class TransientError(Exception):
    """A temporary failure that is worth retrying."""

    def __init__(self, kind: str, retry_after: float | None = None) -> None:
        super().__init__(kind)
        self.retry_after = retry_after


class RateLimiter:
    """Spaces requests evenly so that no minute exceeds the allowed number."""

    def __init__(
        self,
        requests_per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 60.0 / requests_per_minute
        self._clock = clock
        self._sleep = sleep
        self._next_slot = clock()

    def wait(self) -> None:
        delay = self._next_slot - self._clock()
        if delay > 0:
            self._sleep(delay)
        self._next_slot = max(self._next_slot, self._clock()) + self._interval


def call_with_retry[T](
    request: Callable[[], T],
    limiter: RateLimiter,
    claim_id: str,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Run the request, retrying temporary failures. Every attempt uses the rate limit."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        limiter.wait()
        try:
            return request()
        except TransientError as error:
            logger.warning("Claim %s, attempt %d/%d: %s", claim_id, attempt, MAX_ATTEMPTS, error)
            if attempt == MAX_ATTEMPTS:
                raise ExtractionError(
                    f"the AI service was unavailable after {MAX_ATTEMPTS} attempts"
                ) from error
            sleep(_delay(attempt, error.retry_after))
    raise AssertionError("unreachable")


def _delay(attempt: int, retry_after: float | None) -> float:
    if retry_after is not None and retry_after > MAX_RETRY_AFTER:
        raise FatalError(
            f"The AI service asks to wait {retry_after:.0f} seconds. "
            "Run the pipeline again later; it continues from the cache."
        )
    backoff = min(BASE_DELAY * 2 ** (attempt - 1), MAX_DELAY)
    return max(backoff * random.uniform(0.5, 1.0), retry_after or 0.0)
