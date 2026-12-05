from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Confirmation:
    """Notifications' own message: it no longer needs the Reservation class."""
    reservation_id: str
    guest_email: str
    room_number: str
    check_in: date
    check_out: date


class NotificationSender(Protocol):
    def send_confirmation(self, confirmation: Confirmation) -> None: ...

class ConfirmationRejected(Exception):
    """The bounded queue is full (P10): this confirmation will not be sent. The booking stays (R6)."""


@dataclass(frozen=True)
class NotificationCounts:
    """What happened to the confirmations since the app started (P10, shown by GET /stats).

    accepted + rejected = every confirmation asked for; queued <= capacity;
    accepted - completed - queued = the ones a worker is sending right now (0 .. workers)."""
    accepted: int
    rejected: int
    completed: int
    queued: int
