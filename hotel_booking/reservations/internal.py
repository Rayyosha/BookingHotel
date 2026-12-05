from __future__ import annotations

import threading
from datetime import date
from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from hotel_booking.reservations.booking import ClaimedKey, OverlapRejected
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

    def blocking(self, room: Room, stay: DateRange) -> list[Reservation]:
        with self._lock:
            return [r for r in self._reservations if r.blocks(room, stay)]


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
    access_token_hash: Mapped[Optional[str]]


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
                                  DateRange(row.check_in, row.check_out), status, row.access_token_hash)
        self._loaded.append((row, reservation))
        return reservation

    def next_id(self) -> str:
        # P09 Step 1: the id comes from a sequence. Counting the rows and adding one is itself a race:
        # two requests that count before either has saved would both be given the same id.
        number = self._session.scalar(text("SELECT nextval('reservation_ids')"))
        return f"R{number}"

    def add(self, reservation: Reservation) -> None:
        row = ReservationRow(
            id=reservation.id, guest_name=reservation.guest.name, guest_email=reservation.guest.email,
            room=reservation.room.number, check_in=reservation.stay.check_in,
            check_out=reservation.stay.check_out, status=reservation.status.value,
            access_token_hash=reservation.access_token_hash)
        try:
            # INSERT now, inside a savepoint: PostgreSQL checks the exclusion constraint here, and a
            # refusal undoes only this INSERT, not the rest of the request (such as its P11 key).
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError as error:
            # Only the overlap rule becomes OverlapRejected (Unavailable, 409). Anything else,
            # such as 23505 for a duplicate id, is a real fault and must not be hidden.
            if not is_overlap(error):
                raise
            raise OverlapRejected(f"{reservation.room.number} is already booked for a night of this stay") from error

    def get(self, reservation_id: str) -> Optional[Reservation]:
        row = self._session.get(ReservationRow, reservation_id)
        return None if row is None else self._to_domain(row)

    def all(self) -> list[Reservation]:
        return [self._to_domain(row) for row in self._session.scalars(select(ReservationRow))]

    def count(self) -> int:
        return self._session.scalar(select(func.count()).select_from(ReservationRow))

    def blocking(self, room: Room, stay: DateRange) -> list[Reservation]:
        # Half-open nights [check_in, check_out): they share a night when each starts before the
        # other ends. The GiST index behind reservations_no_overlap answers this without a full scan.
        nights = func.daterange(ReservationRow.check_in, ReservationRow.check_out, "[)")
        query = select(ReservationRow).where(
            ReservationRow.room == room.number, ReservationRow.status == "Confirmed",
            nights.op("&&")(func.daterange(stay.check_in, stay.check_out, "[)")))
        return [self._to_domain(row) for row in self._session.scalars(query)]

    def save_changes(self) -> None:
        """End of the request: copy each loaded reservation's status to its row and commit."""
        for row, reservation in self._loaded:
            row.status = reservation.status.value
        self._session.commit()

class InMemoryIdempotencyKeys:
    """P11: the keys in a dictionary. A second claim of a key that is still being booked waits,
    like PostgreSQL makes the second INSERT of the same primary key wait for the first transaction."""

    def __init__(self) -> None:
        self._keys: dict[str, ClaimedKey] = {}
        self._changed = threading.Condition()

    def claim(self, key: str, request_hash: str) -> Optional[ClaimedKey]:
        with self._changed:
            while key in self._keys and self._keys[key].reservation_id is None:
                self._changed.wait()  # the first request with this key has not finished yet
            if key in self._keys:
                return self._keys[key]
            self._keys[key] = ClaimedKey(request_hash, None)
            return None

    def complete(self, key: str, reservation_id: str, access_token: str) -> None:
        with self._changed:
            self._keys[key] = ClaimedKey(self._keys[key].request_hash, reservation_id, access_token)
            self._changed.notify_all()

    def release(self, key: str) -> None:
        with self._changed:
            self._keys.pop(key, None)
            self._changed.notify_all()


class PostgresIdempotencyKeys:
    """P11: the idempotency_keys table, in the request's own session (the same transaction as the booking)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def claim(self, key: str, request_hash: str) -> Optional[ClaimedKey]:
        # Keys are kept for 24 hours. Every claim removes all keys older than that (the index on
        # created_at keeps this cheap), so the table does not grow forever, and an old key may
        # start a new booking.
        self._session.execute(text("DELETE FROM idempotency_keys WHERE created_at < now() - interval '24 hours'"))
        try:
            # The primary key decides who is first. If another transaction holds this key, the
            # INSERT waits until it ends, then fails here with 23505 (or succeeds, if it released it).
            with self._session.begin_nested():
                self._session.execute(text("INSERT INTO idempotency_keys (key, request_hash) "
                                           "VALUES (:key, :hash)"), {"key": key, "hash": request_hash})
            return None
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) != "23505":
                raise
        row = self._session.execute(text("SELECT request_hash, reservation_id, access_token FROM idempotency_keys "
                                         "WHERE key = :key"), {"key": key}).one()
        return ClaimedKey(row.request_hash, row.reservation_id, row.access_token)

    def complete(self, key: str, reservation_id: str, access_token: str) -> None:
        self._session.execute(text("UPDATE idempotency_keys SET reservation_id = :id, access_token = :token "
                                   "WHERE key = :key"), {"id": reservation_id, "token": access_token, "key": key})

    def release(self, key: str) -> None:
        self._session.execute(text("DELETE FROM idempotency_keys WHERE key = :key"), {"key": key})


def is_overlap(error: IntegrityError) -> bool:
    """True only for SQLSTATE 23P01 (exclusion_violation) on the constraint reservations_no_overlap."""
    orig = error.orig
    diag = getattr(orig, "diag", None)
    return (getattr(orig, "sqlstate", None) == "23P01"
            and getattr(diag, "constraint_name", None) == "reservations_no_overlap")
