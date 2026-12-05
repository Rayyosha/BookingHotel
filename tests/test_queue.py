"""P10: confirmations leave the request path through a bounded queue."""
import threading
import time
import unittest
from contextlib import contextmanager
from datetime import date, timedelta

from fastapi.testclient import TestClient

from hotel_booking.api import CountingReservationStore, Stats, create_app
from hotel_booking.api_cache import AvailabilityCache
from hotel_booking.notifications import NotificationCounts
from hotel_booking.notifications.internal import EmailSender, QueuedNotificationSender
from hotel_booking.reservations import BookingService
from hotel_booking.reservations.internal import InMemoryReservationStore
from hotel_booking.rooms import Room
from tests.test_api import InMemoryKeyValueStore

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")


def booking(n: int) -> dict:
    """The n-th booking of a burst: R7, one night each, never sharing a night with another one."""
    night = date(2027, 1, 1) + timedelta(days=n)
    return {"guestName": f"Guest {n}", "guestEmail": f"guest{n}@example.com", "room": "R7",
            "checkIn": night.isoformat(), "checkOut": (night + timedelta(days=1)).isoformat()}


def new_client(sender: QueuedNotificationSender) -> TestClient:
    stats = Stats()
    service = BookingService([R7, R8], CountingReservationStore(InMemoryReservationStore(), stats), sender)

    @contextmanager
    def unit_of_work():
        yield service

    return TestClient(create_app([R7, R8], unit_of_work, stats, AvailabilityCache(InMemoryKeyValueStore()),
                                 sender.counts))


class BlockedSender:
    """A provider that hangs until the test lets it go; says when the first email has started."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.sent = 0

    def send_confirmation(self, confirmation) -> None:
        self.started.set()
        self.release.wait(5)
        self.sent += 1


class QueueTests(unittest.TestCase):
    def test_a_booking_does_not_wait_for_a_slow_confirmation(self):
        email = EmailSender(seconds=1)
        queued = QueuedNotificationSender(email, capacity=10, workers=1)
        client = new_client(queued)
        started = time.perf_counter()
        response = client.post("/reservations", json=booking(0))
        elapsed = time.perf_counter() - started
        self.assertEqual(201, response.status_code)
        self.assertFalse(response.json()["notificationFailed"])
        self.assertLess(elapsed, 0.5)  # the email alone takes 1 s
        queued.drain()
        self.assertEqual(1, len(email.sent))

    def test_a_burst_larger_than_the_bound_is_refused_and_counted(self):
        provider = BlockedSender()
        queued = QueuedNotificationSender(provider, capacity=10, workers=1)
        client = new_client(queued)

        statuses = [client.post("/reservations", json=booking(0)).status_code]
        self.assertTrue(provider.started.wait(2))  # the worker holds the first email
        statuses += [client.post("/reservations", json=booking(n)).status_code for n in range(1, 30)]

        self.assertEqual([201] * 30, statuses)  # every booking is kept; only emails are refused
        stats = client.get("/stats").json()
        self.assertEqual({"notificationsAccepted": 11, "notificationsRejected": 19,
                          "notificationsCompleted": 0, "notificationsQueued": 10},
                         {k: v for k, v in stats.items() if k.startswith("notifications")})

        provider.release.set()
        self.assertEqual(NotificationCounts(accepted=11, rejected=19, completed=11, queued=0), queued.drain())
        self.assertEqual(11, provider.sent)

    def test_a_drained_shutdown_finishes_everything_it_accepted(self):
        email = EmailSender(seconds=0.05)
        queued = QueuedNotificationSender(email, capacity=10, workers=2)
        client = new_client(queued)
        for n in range(8):
            self.assertEqual(201, client.post("/reservations", json=booking(n)).status_code)

        counts = queued.drain()

        self.assertEqual(NotificationCounts(accepted=8, rejected=0, completed=8, queued=0), counts)
        self.assertEqual(8, len(email.sent))
        # After the drain nothing new is accepted, but the booking itself still succeeds (R6).
        response = client.post("/reservations", json=booking(20))
        self.assertEqual(201, response.status_code)
        self.assertTrue(response.json()["notificationFailed"])


if __name__ == "__main__":
    unittest.main()
