from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Optional

from hotel_booking.rooms import Room


def new_access_token() -> str:
    """The secret a guest gets once, in the 201 answer, to open or cancel her reservation."""
    return secrets.token_urlsafe(24)


def hash_token(token: str) -> str:
    """Only this hash is stored: a copy of the database does not open anyone's reservation."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Guest:
    name: str
    email: str


@dataclass(frozen=True)
class DateRange:
    check_in: date
    check_out: date

    def is_valid(self) -> bool:
        return self.check_out > self.check_in

    def overlaps(self, other: DateRange) -> bool:
        return self.check_in < other.check_out and other.check_in < self.check_out


class ReservationStatus(Enum):
    CONFIRMED = "Confirmed"
    CANCELLED = "Cancelled"


@dataclass
class Reservation:
    id: str
    guest: Guest
    room: Room
    stay: DateRange
    status: ReservationStatus
    access_token_hash: Optional[str] = None  # None: made before tokens existed; nobody can open it

    def opens_with(self, token: Optional[str]) -> bool:
        """True only for the token this reservation was booked with (compared in constant time)."""
        if not token or self.access_token_hash is None:
            return False
        return hmac.compare_digest(self.access_token_hash, hash_token(token))

    def blocks(self, room: Room, stay: DateRange) -> bool:
        return (
            self.status == ReservationStatus.CONFIRMED
            and self.room == room
            and self.stay.overlaps(stay)
        )