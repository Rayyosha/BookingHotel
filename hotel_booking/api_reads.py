"""Where a read goes (P12): the primary or the read replica.

Every write goes to the primary. A read that may be a little out of date (a search that missed
the cache, the reservation page) can go to the replica, which takes that load off the primary.
"""
from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Callable, Protocol, TypeVar

from hotel_booking.reservations import BookingService

T = TypeVar("T")
UnitOfWork = Callable[[], AbstractContextManager[BookingService]]

PRIMARY = "primary"
REPLICA = "replica"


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


def route_reads(primary: UnitOfWork, replica: UnitOfWork) -> Reads:
    """The reads the app uses: main.py and the tests both build them here."""
    return ReplicaOnly(replica)
