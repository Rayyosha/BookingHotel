"""Integration tests on the real PostgreSQL primary and replica from docker-compose.yml.

The course tests run on lists in memory; these check what only PostgreSQL does: the exclusion
constraint, the savepoint around an INSERT, the idempotency keys under concurrency, tokens stored
as hashes, and reads from the replica with a fallback.

They never touch the app's data: each run creates a database `hotel_test` from db/init.sql on
the primary (the replica copies it by itself) and drops it at the end. Without Docker they are
skipped.

  docker compose up -d
  python -m unittest discover -s extra_tests
"""
from __future__ import annotations

import os
import re
import threading
import time
import unittest
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from hotel_booking.api_reads import route_reads
from hotel_booking.notifications.internal import EmailSender
from hotel_booking.reservations import (
    BookingService, DateRange, Guest, OverlapRejected, Reservation, ReservationStatus,
)
from hotel_booking.reservations.internal import PostgresIdempotencyKeys, PostgresReservationStore
from hotel_booking.rooms.internal import PostgresRoomCatalog
from main import replica_down

PRIMARY_PORT = os.getenv("HOTEL_DB_PORT", "15432")
REPLICA_PORT = os.getenv("HOTEL_REPLICA_PORT", "15433")
TEST_DB = "hotel_test"
TODAY = date(2026, 11, 1)
MAYA = Guest("Maya", "maya@example.com")
OMAR = Guest("Omar", "omar@example.com")
INIT_SQL = Path(__file__).resolve().parent.parent / "db" / "init.sql"


def url(port: str, database: str) -> str:
    return f"postgresql+psycopg://hotel:hotel@localhost:{port}/{database}"


def init_statements() -> list[str]:
    """db/init.sql as single statements, without the replication slot (the real database has it)."""
    sql = re.sub(r"--[^\n]*", "", INIT_SQL.read_text(encoding="utf-8"))
    return [s.strip() for s in sql.split(";") if s.strip() and "pg_create_physical_replication_slot" not in s]


admin = primary = replica = None
rooms = []


def setUpModule() -> None:
    global admin, primary, replica, rooms
    admin = create_engine(url(PRIMARY_PORT, "hotel"), isolation_level="AUTOCOMMIT",
                          connect_args={"connect_timeout": 2})
    try:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
            connection.execute(text(f"CREATE DATABASE {TEST_DB}"))
    except Exception as error:  # no Docker, no database: nothing to test against
        admin.dispose()
        raise unittest.SkipTest(f"PostgreSQL is not running on port {PRIMARY_PORT}: {error.__class__.__name__}")
    primary = create_engine(url(PRIMARY_PORT, TEST_DB))
    with primary.begin() as connection:
        for statement in init_statements():
            connection.execute(text(statement))
    replica = create_engine(url(REPLICA_PORT, TEST_DB), pool_pre_ping=True, connect_args={"connect_timeout": 2})
    rooms = PostgresRoomCatalog(primary).all()


def tearDownModule() -> None:
    for engine in (primary, replica):
        if engine is not None:
            engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
    admin.dispose()


def room(number: str):
    return next(r for r in rooms if r.number == number)


def nov(check_in_day: int, check_out_day: int) -> DateRange:
    return DateRange(date(2026, 11, check_in_day), date(2026, 11, check_out_day))


@contextmanager
def unit_of_work(slow_step: float = 0):
    """The same wiring as main.py: one session, the key store in it, commit at the end."""
    with Session(primary) as session:
        store = PostgresReservationStore(session, rooms)
        yield BookingService(rooms, store, EmailSender(), slow_step_seconds=slow_step,
                             keys=PostgresIdempotencyKeys(session), today=lambda: TODAY)
        store.save_changes()


def rows(sql: str) -> list:
    with primary.connect() as connection:
        return list(connection.execute(text(sql)))


def at_the_same_moment(*jobs):
    """Runs the jobs on threads, each a little after the one before; returns their answers in order."""
    answers = [None] * len(jobs)
    threads = [threading.Thread(target=lambda i=i, job=job: answers.__setitem__(i, job())) for i, job in enumerate(jobs)]
    for thread in threads:
        thread.start()
        time.sleep(0.1)
    for thread in threads:
        thread.join()
    return answers


class PostgresTests(unittest.TestCase):
    def setUp(self) -> None:
        with primary.begin() as connection:
            connection.execute(text("TRUNCATE reservations, idempotency_keys"))

    def test_the_constraint_refuses_an_overlap_the_pre_check_never_saw(self):
        with Session(primary) as session:
            store = PostgresReservationStore(session, rooms)
            store.add(Reservation("R1", MAYA, room("R7"), nov(12, 14), ReservationStatus.CONFIRMED))
            with self.assertRaises(OverlapRejected):
                store.add(Reservation("R2", OMAR, room("R7"), nov(13, 15), ReservationStatus.CONFIRMED))
            # Only the savepoint was undone: the same transaction goes on and commits.
            store.add(Reservation("R3", OMAR, room("R7"), nov(14, 16), ReservationStatus.CONFIRMED))
            store.save_changes()
        self.assertEqual(["R1", "R3"], [r.id for r in rows("SELECT id FROM reservations ORDER BY id")])

    def test_a_duplicate_id_is_not_hidden_as_unavailable(self):
        with Session(primary) as session:
            store = PostgresReservationStore(session, rooms)
            store.add(Reservation("R1", MAYA, room("R7"), nov(12, 14), ReservationStatus.CONFIRMED))
            with self.assertRaises(IntegrityError) as caught:
                store.add(Reservation("R1", OMAR, room("R8"), nov(20, 22), ReservationStatus.CONFIRMED))
            self.assertEqual("23505", caught.exception.orig.sqlstate)

    def test_two_bookings_at_the_same_moment_give_the_room_one_reservation(self):
        def book(guest):
            with unit_of_work(slow_step=0.3) as service:  # both pass the pre-check during the slow step
                return str(service.reserve(guest, room("R7"), nov(12, 14)))

        answers = at_the_same_moment(lambda: book(MAYA), lambda: book(OMAR))
        self.assertEqual("Unavailable", answers[1])
        self.assertTrue(answers[0].startswith("Accepted"))
        self.assertEqual(1, len(rows("SELECT id FROM reservations WHERE status = 'Confirmed'")))

    def test_a_retry_with_the_same_key_gets_the_same_booking_and_token(self):
        def book(key, guest=MAYA, number="R7"):
            with unit_of_work() as service:
                return service.reserve_once(key, f"hash-{guest.name}-{number}", guest, room(number), nov(12, 14))

        first, retry = book("k1"), book("k1")
        self.assertEqual((first.reservation_id, first.access_token), (retry.reservation_id, retry.access_token))
        self.assertEqual("IdempotencyKeyReused", book("k1", OMAR, "R8").reason)
        self.assertEqual("Unavailable", book("k2", OMAR).reason)  # R7 is Maya's: refused ...
        self.assertEqual(["k1"], [r.key for r in rows("SELECT key FROM idempotency_keys")])  # ... and k2 released
        self.assertEqual(1, len(rows("SELECT id FROM reservations")))

    def test_keys_older_than_24_hours_are_removed_by_any_claim(self):
        with primary.begin() as connection:
            connection.execute(text("INSERT INTO idempotency_keys (key, request_hash, created_at) VALUES "
                                    "('old-1', 'h', now() - interval '25 hours'), ('old-2', 'h', now() - interval '30 days'), "
                                    "('fresh', 'h', now() - interval '23 hours')"))
        with unit_of_work() as service:
            service.reserve_once("new", "hash-new", MAYA, room("R8"), nov(20, 22))
        self.assertEqual(["fresh", "new"], [r.key for r in rows("SELECT key FROM idempotency_keys ORDER BY key")])

    def test_two_copies_of_one_request_at_the_same_moment_book_once(self):
        def book():
            with unit_of_work(slow_step=0.3) as service:
                return service.reserve_once("same-key", "same-hash", MAYA, room("R8"), nov(20, 22))

        first, second = at_the_same_moment(book, book)  # the second INSERT of the key waits for the first
        self.assertTrue(first.accepted and second.accepted)
        self.assertEqual(first.reservation_id, second.reservation_id)
        self.assertEqual(1, len(rows("SELECT id FROM reservations")))

    def test_only_the_token_opens_and_cancels_and_only_its_hash_is_stored(self):
        with unit_of_work() as service:
            booked = service.reserve(MAYA, room("R7"), nov(12, 14))
        stored = rows("SELECT access_token_hash FROM reservations")[0].access_token_hash
        self.assertEqual(64, len(stored))
        self.assertNotEqual(booked.access_token, stored)
        with unit_of_work() as service:
            self.assertIsNone(service.find(booked.reservation_id, "guessed"))
            self.assertFalse(service.cancel(booked.reservation_id, "guessed"))
        with unit_of_work() as service:
            self.assertEqual("Maya", service.find(booked.reservation_id, booked.access_token).guest.name)
            self.assertTrue(service.cancel(booked.reservation_id, booked.access_token))
        self.assertEqual("Cancelled", rows("SELECT status FROM reservations")[0].status)

    def test_reads_use_the_replica_and_fall_back_to_the_primary(self):
        with unit_of_work() as service:
            booked = service.reserve(MAYA, room("R7"), nov(12, 14))

        @contextmanager
        def on(engine):
            with Session(engine) as session:
                yield BookingService(rooms, PostgresReservationStore(session, rooms), EmailSender())

        def read(replica_engine):
            reads = route_reads(lambda: unit_of_work(), lambda: on(replica_engine), replica_down)
            return reads.read(None, lambda service: service.find(booked.reservation_id, booked.access_token))

        deadline = time.monotonic() + 5
        while (found := read(replica))[0] is None and time.monotonic() < deadline:
            time.sleep(0.05)  # asynchronous: the replica gets the booking a moment later
        self.assertEqual(("Maya", "replica"), (found[0].guest.name, found[1]))

        stopped = create_engine(url("1", TEST_DB), connect_args={"connect_timeout": 1})  # nothing listens on port 1
        try:
            found = read(stopped)
        finally:
            stopped.dispose()
        self.assertEqual(("Maya", "primary"), (found[0].guest.name, found[1]))


if __name__ == "__main__":
    unittest.main()
