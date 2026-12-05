"""Hotel booking: the one place that starts the app.

  python main.py             the HTTP API on http://localhost:5080 (HOTEL_PORT changes the port)
  python main.py --demo      the P06 demo, on a list in memory (no Docker needed)
  python main.py --race      the race, on a list in memory: since P09 only one guest gets R7

P10: confirmations go through a bounded queue. HOTEL_EMAIL_SECONDS makes every email that slow,
HOTEL_QUEUE_CAPACITY bounds the queue (default 10), HOTEL_WORKERS sets the senders (default 1).
Ctrl+C drains the queue before the app exits, for at most HOTEL_DRAIN_SECONDS (default 30);
kill -9 does not drain at all (see docs/queue-trace.md).

HOTEL_TODAY=2026-11-01 lets the API accept the course's November 2026 examples (bookings must
start today or later). Every booking answers with an accessToken: GET and DELETE need it.

HOTEL_SLOW_STEP makes every booking wait that many seconds between checking and saving, which is
what makes the race in tools/race_http.py happen on every run instead of now and then.
"""
from __future__ import annotations

import os
import sys
from urllib.parse import quote_plus
import threading
import time
from contextlib import contextmanager
from datetime import date

import logging

import uvicorn
from redis import Redis
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from hotel_booking.api import CountingReservationStore, Stats, create_app
from hotel_booking.api_cache import AvailabilityCache, RedisKeyValueStore
from hotel_booking.api_reads import route_reads
from hotel_booking.notifications.internal import EmailSender, QueuedNotificationSender
from hotel_booking.reservations import BookingService, DateRange, Guest
from hotel_booking.reservations.internal import (
    InMemoryReservationStore, PostgresIdempotencyKeys, PostgresReservationStore,
)
from hotel_booking.rooms import Room
from hotel_booking.rooms.internal import InMemoryRoomCatalog, PostgresRoomCatalog

maya = Guest("Maya", "maya@example.com")
omar = Guest("Omar", "omar@example.com")
nora = Guest("Nora", "nora@example.com")
r7 = Room("R7", "Standard")
r8 = Room("R8", "Deluxe")

# The wiring: the only app code that names the internal classes of the modules.
catalog = InMemoryRoomCatalog([r7, r8])


# The course's examples are in November 2026; the demo and the race run on that day.
EXAMPLE_TODAY = date(2026, 11, 1)


def nov(check_in_day, check_out_day):
    return DateRange(date(2026, 11, check_in_day), date(2026, 11, check_out_day))


def database_url(host_variable: str, port_variable: str, default_port: str) -> str:
    """Where a PostgreSQL server is. The defaults are the laptop's docker-compose.yml; elsewhere set
    HOTEL_DB_HOST / HOTEL_REPLICA_HOST, the ports, HOTEL_DB_NAME, HOTEL_DB_USER and HOTEL_DB_PASSWORD."""
    user = quote_plus(os.getenv("HOTEL_DB_USER", "hotel"))
    password = quote_plus(os.getenv("HOTEL_DB_PASSWORD", "hotel"))  # "hotel" is for the laptop only
    host = os.getenv(host_variable, "localhost")
    port = os.getenv(port_variable, default_port)
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{os.getenv('HOTEL_DB_NAME', 'hotel')}"


def replica_down(error: Exception) -> bool:
    """The replica is stopped or unreachable: read from the primary instead (P12 fallback)."""
    return isinstance(error, OperationalError) or (isinstance(error, DBAPIError) and error.connection_invalidated)


def run_demo():
    email = EmailSender()
    service = BookingService(catalog.all(), InMemoryReservationStore(), email, today=lambda: EXAMPLE_TODAY)

    def free_rooms():
        return ", ".join(room.number for room in service.find_free_rooms(nov(12, 14)))

    # The nine lines that every refactoring must keep (P04).
    print(f"Free rooms 12-14 Nov: {free_rooms()}")
    maya_booking = service.reserve(maya, r7, nov(12, 14))
    print(f"Maya books R7 12-14 Nov: {maya_booking}")
    print(f"Omar books R7 13-15 Nov: {service.reserve(omar, r7, nov(13, 15))}")
    print(f"Nora books R7 14-16 Nov: {service.reserve(nora, r7, nov(14, 16))}")
    print(f"Omar books R8 15-15 Nov: {service.reserve(omar, r8, nov(15, 15))}")
    print(f"Free rooms 12-14 Nov: {free_rooms()}")
    print(f"Maya cancels R101: {service.cancel('R101', maya_booking.access_token)}")
    print(f"Free rooms 12-14 Nov: {free_rooms()}")
    print(f"Confirmation emails sent: {len(email.sent)}")


def run_race():
    store = InMemoryReservationStore()
    # Each request now spends half a second between checking and saving.
    service = BookingService(catalog.all(), store, EmailSender(), slow_step_seconds=0.5,
                             today=lambda: EXAMPLE_TODAY)
    stay = nov(12, 14)
    results = {}

    maya_request = threading.Thread(target=lambda: results.update(Maya=service.reserve(maya, r7, stay)))
    omar_request = threading.Thread(target=lambda: results.update(Omar=service.reserve(omar, r7, stay)))
    maya_request.start()
    time.sleep(0.1)  # Omar clicks a moment after Maya
    omar_request.start()
    maya_request.join()
    omar_request.join()

    print(f"Maya: {results['Maya']}")
    print(f"Omar: {results['Omar']}")
    confirmed = sum(1 for r in store.all() if r.blocks(r7, stay))
    print(f"Confirmed reservations for R7 on 12-14 Nov: {confirmed}")
    print("Double booking! Both requests checked before either one saved."
          if confirmed > 1 else "Only one guest has R7.")


def run_api():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    # The wiring for the web app: PostgreSQL (port 15432 on this laptop) and Redis (port 6379)
    # from docker-compose.yml.
    engine = create_engine(database_url("HOTEL_DB_HOST", "HOTEL_DB_PORT", "15432"))
    # P12: the read replica (docker-compose.yml publishes it on 15433). pool_pre_ping notices a
    # connection that died while the replica was stopped; connect_timeout keeps a dead replica short.
    replica_engine = create_engine(
        database_url("HOTEL_REPLICA_HOST", "HOTEL_REPLICA_PORT", "15433"),
        pool_pre_ping=True, connect_args={"connect_timeout": 2})
    rooms = PostgresRoomCatalog(engine).all()
    # P10: the request only puts the confirmation in a bounded queue; workers send it later.
    email = QueuedNotificationSender(EmailSender(float(os.getenv("HOTEL_EMAIL_SECONDS", "0"))),
                                     capacity=int(os.getenv("HOTEL_QUEUE_CAPACITY", "10")),
                                     workers=int(os.getenv("HOTEL_WORKERS", "1")))
    stats = Stats()
    redis = Redis(host=os.getenv("HOTEL_REDIS_HOST", "localhost"), port=int(os.getenv("HOTEL_REDIS_PORT", "6379")),
                  decode_responses=True)
    redis.ping()  # stop here if Redis is not running
    cache = AvailabilityCache(RedisKeyValueStore(redis))
    # P09 Step 1: widens the gap between the check and the save, so the race happens on every run.
    slow_step = float(os.getenv("HOTEL_SLOW_STEP", "0"))
    # Bookings must start today or later. HOTEL_TODAY=2026-11-01 replays the course's November examples.
    fixed_today = os.getenv("HOTEL_TODAY")
    today = (lambda: date.fromisoformat(fixed_today)) if fixed_today else date.today

    @contextmanager
    def unit_of_work():
        # One request: a fresh store over its own session, counted for GET /stats; save what changed at the end.
        with Session(engine) as session:
            store = PostgresReservationStore(session, rooms)
            # P11: the key store shares the session, so the key and the booking commit together.
            yield BookingService(rooms, CountingReservationStore(store, stats), email,
                                 slow_step_seconds=slow_step, keys=PostgresIdempotencyKeys(session), today=today)
            store.save_changes()

    @contextmanager
    def replica_unit_of_work():
        # A read on the replica: nothing to save, the session only reads.
        with Session(replica_engine) as session:
            yield BookingService(rooms, CountingReservationStore(PostgresReservationStore(session, rooms), stats), email)

    reads = route_reads(unit_of_work, replica_unit_of_work, replica_down)

    # P09 Step 4 starts a second instance with HOTEL_PORT=5081, against the same database.
    try:
        uvicorn.run(create_app(rooms, unit_of_work, stats, cache, email.counts, reads),
                    host="localhost", port=int(os.getenv("HOTEL_PORT", "5080")))
    finally:
        # Shutdown hook (P10): uvicorn has stopped taking requests; send what is still queued.
        waiting = email.counts().queued
        print(f"Shutting down: draining {waiting} queued confirmation(s)...", flush=True)
        counts = email.drain(timeout_seconds=float(os.getenv("HOTEL_DRAIN_SECONDS", "30")))
        print(f"Drained: accepted {counts.accepted}, completed {counts.completed}, "
              f"rejected {counts.rejected}, queued {counts.queued}", flush=True)
        if counts.accepted > counts.completed:
            print(f"Not sent: {counts.accepted - counts.completed} confirmation(s) (HOTEL_DRAIN_SECONDS ran out)",
                  flush=True)


if __name__ == "__main__":
    if "--race" in sys.argv:
        run_race()
    elif "--demo" in sys.argv:
        run_demo()
    else:
        run_api()
