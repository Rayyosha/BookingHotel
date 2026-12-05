"""P12: reads from a replica that is behind, and read-your-writes."""
import time
import unittest
from contextlib import contextmanager

from fastapi.testclient import TestClient

from hotel_booking.api import CountingReservationStore, Stats, create_app
from hotel_booking.api_cache import AvailabilityCache
from hotel_booking.api_reads import route_reads
from hotel_booking.notifications.internal import EmailSender
from hotel_booking.reservations import BookingService, Reservation
from hotel_booking.reservations.internal import InMemoryIdempotencyKeys, InMemoryReservationStore
from hotel_booking.rooms import Room
from tests.test_api import MAYA, TODAY, InMemoryKeyValueStore, auth

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")


class ReplicaDown(Exception):
    """Stands for the error a stopped replica gives (OperationalError in main.py)."""


class Hotel:
    """A primary and a replica that copies it only when told to (catch_up): a replica that is behind.
    The test can move the clock forward (later_ms), and the replica can be stopped (replica_stopped)."""

    def __init__(self) -> None:
        self.later_ms = 0.0  # added to the real time the router sees
        self.replica_stopped = False
        self.primary = InMemoryReservationStore()
        self.replica = InMemoryReservationStore()
        self.stats = Stats()
        email = EmailSender()
        primary_service = BookingService([R7, R8], CountingReservationStore(self.primary, self.stats), email,
                                         keys=InMemoryIdempotencyKeys(), today=lambda: TODAY)

        @contextmanager
        def primary_unit_of_work():
            yield primary_service

        @contextmanager
        def replica_unit_of_work():
            if self.replica_stopped:
                raise ReplicaDown("connection refused")
            yield BookingService([R7, R8], CountingReservationStore(self.replica, self.stats), email)

        self.reads = route_reads(primary_unit_of_work, replica_unit_of_work,
                                 replica_down=lambda error: isinstance(error, ReplicaDown),
                                 now_ms=lambda: time.time() * 1000 + self.later_ms)
        self.client = TestClient(create_app([R7, R8], primary_unit_of_work, self.stats,
                                            AvailabilityCache(InMemoryKeyValueStore()), reads=self.reads))

    def catch_up(self) -> None:
        self.replica = InMemoryReservationStore()
        for r in self.primary.all():
            self.replica.add(Reservation(r.id, r.guest, r.room, r.stay, r.status, r.access_token_hash))


class ReplicaTests(unittest.TestCase):
    def test_a_guest_sees_her_own_booking_while_the_replica_is_behind(self):
        hotel = Hotel()
        booked = hotel.client.post("/reservations", json=MAYA)
        self.assertEqual(201, booked.status_code)
        # The replica has not replayed the booking yet.
        page = hotel.client.get("/reservations/R101", headers=auth(booked))
        self.assertEqual(200, page.status_code)
        self.assertEqual("Maya", page.json()["guestName"])
        self.assertEqual("primary", page.headers["Hotel-Read-From"])

    def test_reads_go_to_the_replica_without_a_recent_write(self):
        hotel = Hotel()
        maya = auth(hotel.client.post("/reservations", json=MAYA))
        hotel.catch_up()
        # Maya on another device (her token, no cookie): the replica.
        page = TestClient(hotel.client.app).get("/reservations/R101", headers=maya)
        self.assertEqual(("replica", "Maya"), (page.headers["Hotel-Read-From"], page.json()["guestName"]))
        # Maya herself, once the 5 s window has passed: the replica too.
        hotel.later_ms = 5000
        self.assertEqual("replica", hotel.client.get("/reservations/R101", headers=maya).headers["Hotel-Read-From"])
        missing = TestClient(hotel.client.app).get("/reservations/R999", headers=maya)
        self.assertEqual((404, "There is no reservation R999."), (missing.status_code, missing.json()["detail"]))

    def test_a_write_sets_the_hotel_wrote_at_cookie(self):
        hotel = Hotel()
        booked = hotel.client.post("/reservations", json=MAYA)
        cookie = booked.headers["set-cookie"].lower()
        for part in ("hotel-wrote-at=", "max-age=5", "path=/", "samesite=lax", "httponly"):
            self.assertIn(part, cookie)
        self.assertIn("hotel-wrote-at=", hotel.client.delete("/reservations/R101", headers=auth(booked)).headers["set-cookie"])
        self.assertNotIn("set-cookie", TestClient(hotel.client.app).post("/reservations", json={**MAYA, "checkOut": "2026-11-12"}).headers)

    def test_reads_fall_back_to_the_primary_when_the_replica_is_down(self):
        hotel = Hotel()
        maya = auth(hotel.client.post("/reservations", json=MAYA))
        hotel.replica_stopped = True
        page = TestClient(hotel.client.app).get("/reservations/R101", headers=maya)  # no cookie: would go to the replica
        self.assertEqual(200, page.status_code)
        self.assertEqual("primary", page.headers["Hotel-Read-From"])


if __name__ == "__main__":
    unittest.main()
