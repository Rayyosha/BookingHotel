"""P12: reads from a replica that is behind, and read-your-writes."""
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
from tests.test_api import MAYA, InMemoryKeyValueStore

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")


class Hotel:
    """A primary and a replica that copies it only when told to (catch_up): a replica that is behind."""

    def __init__(self) -> None:
        self.primary = InMemoryReservationStore()
        self.replica = InMemoryReservationStore()
        self.stats = Stats()
        email = EmailSender()
        primary_service = BookingService([R7, R8], CountingReservationStore(self.primary, self.stats), email,
                                         keys=InMemoryIdempotencyKeys())

        @contextmanager
        def primary_unit_of_work():
            yield primary_service

        @contextmanager
        def replica_unit_of_work():
            yield BookingService([R7, R8], CountingReservationStore(self.replica, self.stats), email)

        self.reads = route_reads(primary_unit_of_work, replica_unit_of_work)
        self.client = TestClient(create_app([R7, R8], primary_unit_of_work, self.stats,
                                            AvailabilityCache(InMemoryKeyValueStore()), reads=self.reads))

    def catch_up(self) -> None:
        self.replica = InMemoryReservationStore()
        for r in self.primary.all():
            self.replica.add(Reservation(r.id, r.guest, r.room, r.stay, r.status))


class ReplicaTests(unittest.TestCase):
    def test_a_guest_sees_her_own_booking_while_the_replica_is_behind(self):
        hotel = Hotel()
        self.assertEqual(201, hotel.client.post("/reservations", json=MAYA).status_code)
        # The replica has not replayed the booking yet.
        page = hotel.client.get("/reservations/R101")
        self.assertEqual(200, page.status_code)
        self.assertEqual("Maya", page.json()["guestName"])
        self.assertEqual("primary", page.headers["Hotel-Read-From"])


if __name__ == "__main__":
    unittest.main()
