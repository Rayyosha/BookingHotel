"""Where a read goes (P12): the primary or the read replica.

Every write goes to the primary. A read that may be a little out of date (a search that missed
the cache, the reservation page) can go to the replica, which takes that load off the primary.
"""
from __future__ import annotations

import time
from contextlib import AbstractContextManager
from typing import Callable, Protocol, TypeVar

from hotel_booking.reservations import BookingService

T = TypeVar("T")
UnitOfWork = Callable[[], AbstractContextManager[BookingService]]

PRIMARY = "primary"
REPLICA = "replica"
WINDOW_MS = 5000  # how long after a write this client's reads stay on the primary (the cookie's max-age)


class Reads(Protocol):
    def read(self, wrote_at: str | None, question: Callable[[BookingService], T]) -> tuple[T, str]:
        """Answers question on one of the databases; also says which one (for Hotel-Read-From).
        wrote_at is the hotel-wrote-at cookie: when this client last wrote, in ms, or None."""
        ...


class PrimaryOnly:
    """Every read on the primary: the app before P12, and the tests that have no replica."""

    def __init__(self, primary: UnitOfWork) -> None:
        self._primary = primary

    def read(self, wrote_at: str | None, question: Callable[[BookingService], T]) -> tuple[T, str]:
        with self._primary() as service:
            return question(service), PRIMARY


class ReplicaOnly:
    """P12 Step 3: every read on the replica. Fast for the primary, wrong for a guest who has just
    booked: while the replica is behind, her own booking is 404."""

    def __init__(self, replica: UnitOfWork) -> None:
        self._replica = replica

    def read(self, wrote_at: str | None, question: Callable[[BookingService], T]) -> tuple[T, str]:
        with self._replica() as service:
            return question(service), REPLICA


class ReadYourWrites:
    """P12 Step 4: a client that wrote in the last 5 s reads from the primary, so a guest always
    sees her own booking; everyone else reads from the replica. If the replica cannot answer
    (stopped, unreachable), the read falls back to the primary: reads never need the replica."""

    def __init__(self, primary: UnitOfWork, replica: UnitOfWork,
                 replica_down: Callable[[Exception], bool],
                 now_ms: Callable[[], float] = lambda: time.time() * 1000,
                 window_ms: int = WINDOW_MS) -> None:
        self._primary = primary
        self._replica = replica
        self._replica_down = replica_down
        self._now_ms = now_ms
        self._window_ms = window_ms

    def wrote_recently(self, wrote_at: str | None) -> bool:
        if not wrote_at or not wrote_at.isdigit():
            return False
        return 0 <= self._now_ms() - int(wrote_at) < self._window_ms

    def read(self, wrote_at: str | None, question: Callable[[BookingService], T]) -> tuple[T, str]:
        if not self.wrote_recently(wrote_at):
            try:
                with self._replica() as service:
                    return question(service), REPLICA
            except Exception as error:
                if not self._replica_down(error):
                    raise
        with self._primary() as service:
            return question(service), PRIMARY


def route_reads(primary: UnitOfWork, replica: UnitOfWork,
                replica_down: Callable[[Exception], bool] = lambda error: False,
                now_ms: Callable[[], float] = lambda: time.time() * 1000) -> Reads:
    """The reads the app uses: main.py and the tests both build them here."""
    return ReadYourWrites(primary, replica, replica_down, now_ms)
