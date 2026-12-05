from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional, Protocol

from hotel_booking.notifications import Confirmation, NotificationSender
from hotel_booking.reservations.domain import (
    DateRange, Guest, Reservation, ReservationStatus,
)
from hotel_booking.rooms import Room


class ReservationStore(Protocol):
    """What BookingService needs from storage. Today a list in memory; from P07 a database."""

    def next_id(self) -> str: ...
    def add(self, reservation: Reservation) -> None: ...
    def get(self, reservation_id: str) -> Optional[Reservation]: ...
    def all(self) -> list[Reservation]: ...
    def count(self) -> int: ...


@dataclass(frozen=True)
class ClaimedKey:
    """An Idempotency-Key someone claimed earlier (P11): what they asked for and what they got."""
    request_hash: str
    reservation_id: Optional[str]


class IdempotencyKeys(Protocol):
    """P11: who used which Idempotency-Key. Must work in the same transaction as ReservationStore,
    so a booking and its key are saved together or not at all."""

    def claim(self, key: str, request_hash: str) -> Optional[ClaimedKey]:
        """None: the key is ours now. Otherwise the earlier claim, after its transaction has ended."""
        ...

    def complete(self, key: str, reservation_id: str) -> None: ...
    def release(self, key: str) -> None: ...


class OverlapRejected(Exception):
    """The store refused to save a Confirmed reservation that shares a night with another one
    for the same room (P09). In PostgreSQL the exclusion constraint reservations_no_overlap says
    so; the list in memory checks under a lock. BookingService turns it into Unavailable."""


@dataclass
class BookingResult:
    accepted: bool
    reservation_id: Optional[str] = None
    reason: str = ""
    notification_failed: bool = False

    def __str__(self) -> str:
        if self.accepted:
            return f"Accepted {self.reservation_id}"
        return self.reason


class BookingService:
    """Owns the booking rule. Uses only the public contracts of Rooms and Notifications."""

    def __init__(self, rooms: list[Room], store: ReservationStore,
                 sender: NotificationSender, slow_step_seconds: float = 0,
                 keys: Optional[IdempotencyKeys] = None) -> None:
        self._rooms = rooms
        self._store = store
        self._sender = sender
        self._keys = keys
        self._slow_step_seconds = slow_step_seconds

    def reserve(self, guest: Guest, room: Room, stay: DateRange) -> BookingResult:
        if not stay.is_valid():
            return BookingResult(False, reason="InvalidDates")

        # A convenience: most clashes are refused here, without trying to save. The promise is
        # kept by the store (P09): it refuses an overlapping save even when two requests both
        # passed this check at the same moment.
        if any(r.blocks(room, stay) for r in self._store.all()):
            return BookingResult(False, reason="Unavailable")

        time.sleep(self._slow_step_seconds)  # 0 normally; the race demo makes this step slow

        reservation = Reservation(
            self._store.next_id(), guest, room, stay, ReservationStatus.CONFIRMED
        )
        try:
            self._store.add(reservation)
        except OverlapRejected:
            return BookingResult(False, reason="Unavailable")

        # R6: xabar yuborilmasa ham bron saqlanib qoladi.
        notification_failed = False
        try:
            # Notifications gets its own message: the five fields it needs, not the Reservation.
            self._sender.send_confirmation(
                Confirmation(reservation.id, guest.email, room.number,
                             stay.check_in, stay.check_out))
        except Exception:
            notification_failed = True

        return BookingResult(True, reservation.id, notification_failed=notification_failed)

    def reserve_once(self, key: str, request_hash: str, guest: Guest, room: Room, stay: DateRange) -> BookingResult:
        """P11: reserve, but at most once per Idempotency-Key. A retry of a booking that was
        accepted gets the same reservation id back, without booking or emailing again.

        The caller's unit of work commits the key and the booking together, so either both are
        saved or neither is."""
        if self._keys is None:
            raise RuntimeError("this BookingService has no idempotency key store")
        earlier = self._keys.claim(key, request_hash)
        if earlier is not None:
            if earlier.request_hash != request_hash:
                # The same key for a different booking: a client bug, never a retry.
                return BookingResult(False, reason="IdempotencyKeyReused")
            return BookingResult(True, earlier.reservation_id)  # the first answer, again
        result = self.reserve(guest, room, stay)
        if result.accepted:
            self._keys.complete(key, result.reservation_id)
        else:
            self._keys.release(key)  # refused: the next attempt with this key may try again
        return result

    def cancel(self, reservation_id: str) -> bool:
        reservation = self._store.get(reservation_id)
        if reservation is None or reservation.status == ReservationStatus.CANCELLED:
            return False
        reservation.status = ReservationStatus.CANCELLED
        return True

    def find(self, reservation_id: str) -> Optional[Reservation]:
        """R5: a reservation by its id, Confirmed or Cancelled; None if there is none."""
        return self._store.get(reservation_id)

    def find_free_rooms(self, stay: DateRange) -> list[Room]:
        return [
            room for room in self._rooms
            if not any(r.blocks(room, stay) for r in self._store.all())
        ]