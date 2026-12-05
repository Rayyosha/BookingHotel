"""Retrying a request safely (P11): exponential backoff, full jitter and a deadline.

The client side of POST /reservations. A retry is only safe because the request carries the same
Idempotency-Key every time: the server books at most once and gives the first answer back.

    with_backoff(lambda: book(body, key), deadline_ms=10_000)

Waits: the ceiling starts at 100 ms and doubles, 200, 400, 800 ... up to 3200 ms. Each wait is a
random time from 0 to the ceiling (full jitter), so many clients that failed together do not all
come back at the same moment. It stops when the next wait would end after the deadline: the
deadline, not a count of attempts, is what the caller can promise its own user.
"""
from __future__ import annotations

import random
import time
from typing import Callable, TypeVar

T = TypeVar("T")

FIRST_CEILING_MS = 100
MAX_CEILING_MS = 3200


class RetryableError(Exception):
    """The operation may succeed if tried again: a timeout, a lost connection, a 503."""


def with_backoff(operation: Callable[[], T], deadline_ms: float, *,
                 is_retryable: Callable[[Exception], bool] = lambda error: isinstance(error, RetryableError),
                 wait: Callable[[float, float], float] = random.uniform,
                 sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], float] = time.monotonic) -> T:
    """Runs operation until it returns. A retryable error waits and tries again; any other error,
    or a retryable one whose next wait would pass the deadline, is raised to the caller.
    wait, sleep and now are injected so a test can run without waiting."""
    started = now()
    ceiling = FIRST_CEILING_MS
    while True:
        try:
            return operation()
        except Exception as error:
            if not is_retryable(error):
                raise
            pause_ms = wait(0, ceiling)                       # full jitter
            elapsed_ms = (now() - started) * 1000
            if elapsed_ms + pause_ms > deadline_ms:
                raise                                         # the deadline, not a count, stops it
            sleep(pause_ms / 1000)
            ceiling = min(ceiling * 2, MAX_CEILING_MS)
