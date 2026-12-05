from __future__ import annotations

import threading
from datetime import date
from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from hotel_booking.reservations.booking import OverlapRejected
from hotel_booking.reservations.domain import DateRange, Guest, Reservation, ReservationStatus
from hotel_booking.rooms import Room


class InMemoryReservationStore:
    """Keeps reservations in a list. PostgresReservationStore below has the same methods."""

    def __init__(self) -> None:
        self._reservations: list[Reservation] = []
        # P09: checking and saving happen under one lock, so two threads cannot both pass the
        # check before either has saved. It works only inside one process (see ADR-003).
        self._lock = threading.Lock()

    def next_id(self) -> str:
        with self._lock:
            return f"R{101 + len(self._reservations)}"

    def add(self, reservation: Reservation) -> None:
        with self._lock:
            if any(r.blocks(reservation.room, reservation.stay) for r in self._reservations):
                raise OverlapRejected(f"{reservation.room.number} is already booked for a night of this stay")
            self._reservations.append(reservation)

    def get(self, reservation_id: str) -> Optional[Reservation]:
        for reservation in self._reservations:
            if reservation.id == reservation_id:
                return reservation
        return None

    def all(self) -> list[Reservation]:
        return list(self._reservations)

    def count(self) -> int:
        return len(self._reservations)


class ReservationsTables(DeclarativeBase):
    """The tables the Reservations module owns."""


class ReservationRow(ReservationsTables):
    """One row of the reservations table in db/init.sql."""
    __tablename__ = "reservations"
    id: Mapped[str] = mapped_column(primary_key=True)
    guest_name: Mapped[str]
    guest_email: Mapped[str]
    room: Mapped[str]
    check_in: Mapped[date]
    check_out: Mapped[date]
    status: Mapped[str]


class PostgresReservationStore:
    """Keeps reservations in PostgreSQL. One store per request (a unit of work): it remembers the
    reservations it hands out, and save_changes writes their changed status and commits."""

    def __init__(self, session: Session, rooms: list[Room]) -> None:
        self._session = session
        self._rooms = {room.number: room for room in rooms}
        self._loaded: list[tuple[ReservationRow, Reservation]] = []

    def _to_domain(self, row: ReservationRow) -> Reservation:
        status = ReservationStatus.CANCELLED if row.status == "Cancelled" else ReservationStatus.CONFIRMED
        reservation = Reservation(row.id, Guest(row.guest_name, row.guest_email), self._rooms[row.room],
                                  DateRange(row.check_in, row.check_out), status)
        self._loaded.append((row, reservation))
        return reservation

    def next_id(self) -> str:
        # P09 Step 1: the id comes from a sequence. Counting the rows and adding one is itself a race:
        # two requests that count before either has saved would both be given the same id.
        number = self._session.scalar(text("SELECT nextval('reservation_ids')"))
        return f"R{number}"

    def add(self, reservation: Reservation) -> None:
        self._session.add(ReservationRow(
            id=reservation.id, guest_name=reservation.guest.name, guest_email=reservation.guest.email,
            room=reservation.room.number, check_in=reservation.stay.check_in,
            check_out=reservation.stay.check_out, status=reservation.status.value))
        try:
            self._session.flush()  # INSERT now: PostgreSQL checks the exclusion constraint here
        except IntegrityError as error:
            # Only the overlap rule becomes OverlapRejected (Unavailable, 409). Anything else,
            # such as 23505 for a duplicate id, is a real fault and must not be hidden.
            if not is_overlap(error):
                raise
            self._session.rollback()
            self._loaded.clear()  # the rows read in the failed transaction are gone with it
            raise OverlapRejected(f"{reservation.room.number} is already booked for a night of this stay") from error

    def get(self, reservation_id: str) -> Optional[Reservation]:
        row = self._session.get(ReservationRow, reservation_id)
        return None if row is None else self._to_domain(row)

    def all(self) -> list[Reservation]:
        return [self._to_domain(row) for row in self._session.scalars(select(ReservationRow))]

    def count(self) -> int:
        return self._session.scalar(select(func.count()).select_from(ReservationRow))

    def save_changes(self) -> None:
        """End of the request: copy each loaded reservation's status to its row and commit."""
        for row, reservation in self._loaded:
            row.status = reservation.status.value
        self._session.commit()

def is_overlap(error: IntegrityError) -> bool:
    """True only for SQLSTATE 23P01 (exclusion_violation) on the constraint reservations_no_overlap."""
    orig = error.orig
    diag = getattr(orig, "diag", None)
    return (getattr(orig, "sqlstate", None) == "23P01"
            and getattr(diag, "constraint_name", None) == "reservations_no_overlap")
