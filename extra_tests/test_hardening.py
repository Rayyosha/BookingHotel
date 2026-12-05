"""Beyond the course (P01-P12): access tokens, input checks and the contract path.

Kept out of tests/ so the course's check counts stay as written (27 tests + 3 contracts = 30).
Run:  python -m unittest discover -s extra_tests
"""
import os
import tempfile
import unittest

from tests.test_api import MAYA, auth, new_client


class AccessTokenTests(unittest.TestCase):
    def test_only_the_token_opens_a_reservation(self):
        client = new_client()
        booked = client.post("/reservations", json=MAYA)
        self.assertEqual(404, client.get("/reservations/R101").status_code)  # no token
        wrong = client.get("/reservations/R101", headers={"Authorization": "Bearer guessed"})
        self.assertEqual(404, wrong.status_code)
        # A wrong token and a missing id give the same answer: ids cannot be probed.
        self.assertEqual("There is no reservation R101.", wrong.json()["detail"])
        page = client.get("/reservations/R101", headers=auth(booked))
        self.assertEqual((200, "Maya"), (page.status_code, page.json()["guestName"]))

    def test_only_the_token_cancels_a_reservation(self):
        client = new_client()
        booked = client.post("/reservations", json=MAYA)
        self.assertEqual(404, client.delete("/reservations/R101").status_code)
        self.assertEqual(404, client.delete("/reservations/R101",
                                            headers={"Authorization": "Bearer guessed"}).status_code)
        self.assertEqual("Confirmed", client.get("/reservations/R101", headers=auth(booked)).json()["status"])
        self.assertEqual(204, client.delete("/reservations/R101", headers=auth(booked)).status_code)

    def test_the_token_itself_is_not_stored(self):
        from hotel_booking.reservations import BookingService, Guest, DateRange
        from hotel_booking.reservations.internal import InMemoryReservationStore
        from hotel_booking.notifications.internal import EmailSender
        from hotel_booking.rooms import Room
        from datetime import date
        store = InMemoryReservationStore()
        service = BookingService([Room("R7", "Standard")], store, EmailSender(), today=lambda: date(2026, 11, 1))
        result = service.reserve(Guest("Maya", "maya@example.com"), Room("R7", "Standard"),
                                 DateRange(date(2026, 11, 12), date(2026, 11, 14)))
        saved = store.get("R101")
        self.assertNotEqual(result.access_token, saved.access_token_hash)
        self.assertNotIn(result.access_token, repr(saved))


class InputTests(unittest.TestCase):
    def post(self, **changes):
        return new_client().post("/reservations", json={**MAYA, **changes})

    def test_a_stay_in_the_past_is_refused(self):
        answer = self.post(checkIn="2026-10-30", checkOut="2026-11-02")  # "today" is 2026-11-01
        self.assertEqual((400, "InvalidDates", "checkIn must be today or later."),
                         (answer.status_code, answer.json()["title"], answer.json()["detail"]))

    def test_a_stay_longer_than_30_nights_is_refused(self):
        self.assertEqual(201, self.post(checkIn="2026-11-12", checkOut="2026-12-12").status_code)  # 30 nights
        answer = self.post(checkIn="2026-11-12", checkOut="2026-12-13")
        self.assertEqual((400, "A stay is at most 30 nights."), (answer.status_code, answer.json()["detail"]))

    def test_an_email_that_is_not_an_address_is_refused(self):
        for email in ("not-an-email", "maya@example", "maya @example.com"):
            answer = self.post(guestEmail=email)
            self.assertEqual((400, "InvalidRequest"), (answer.status_code, answer.json()["title"]), email)

    def test_fields_that_are_too_long_or_blank_are_refused(self):
        self.assertEqual("guestName must be at most 100 characters.", self.post(guestName="x" * 101).json()["detail"])
        self.assertEqual(400, self.post(guestName="   ").status_code)
        answer = new_client().post("/reservations", json=MAYA, headers={"Idempotency-Key": "k" * 256})
        self.assertEqual((400, "Idempotency-Key must be 1 to 255 characters."),
                         (answer.status_code, answer.json()["detail"]))


class QueueLimitTests(unittest.TestCase):
    def test_a_drain_with_a_timeout_stops_waiting_and_says_what_is_lost(self):
        import threading
        from hotel_booking.notifications.internal import QueuedNotificationSender

        class Hung:
            def __init__(self):
                self.release = threading.Event()

            def send_confirmation(self, confirmation):
                self.release.wait(5)  # a provider that does not answer

        provider = Hung()
        queued = QueuedNotificationSender(provider, capacity=10, workers=1)
        for n in range(3):
            queued.send_confirmation(f"confirmation {n}")
        with self.assertLogs("hotel_booking.notifications", "WARNING") as logged:
            counts = queued.drain(timeout_seconds=0.2)
        provider.release.set()
        self.assertEqual((3, 0), (counts.accepted, counts.completed))
        self.assertIn("3 confirmation(s) never sent", logged.output[0])

    def test_a_failed_and_a_rejected_confirmation_are_logged(self):
        from datetime import date
        from hotel_booking.notifications import Confirmation, ConfirmationRejected
        from hotel_booking.notifications.internal import QueuedNotificationSender

        class Down:
            def send_confirmation(self, confirmation):
                raise RuntimeError("provider is down")

        failing = QueuedNotificationSender(Down(), capacity=1, workers=1)
        r101 = Confirmation("R101", "maya@example.com", "R7", date(2026, 11, 12), date(2026, 11, 14))
        with self.assertLogs("hotel_booking.notifications", "WARNING") as logged:
            failing.send_confirmation(r101)
            failing.drain()
            with self.assertRaises(ConfirmationRejected):
                failing.send_confirmation(r101)  # after the drain: refused
        self.assertIn("Confirmation R101 for maya@example.com failed: provider is down", logged.output[0])
        self.assertIn("rejected: the app is shutting down", logged.output[1])
        self.assertEqual(1, failing.failed)


class StaleCacheTests(unittest.TestCase):
    def test_a_search_right_after_a_booking_is_not_cached_from_a_replica_that_is_behind(self):
        from fastapi.testclient import TestClient
        from tests.test_replica import Hotel
        from tests.test_api import SEARCH, ONLY_R8, BOTH_FREE
        hotel = Hotel()
        self.assertEqual(BOTH_FREE, hotel.client.get(SEARCH).text)        # cached for 30 s
        hotel.client.post("/reservations", json=MAYA)                      # the replica does not have it yet
        someone_else = TestClient(hotel.client.app)                        # no cookie
        fresh = someone_else.get(SEARCH)
        self.assertEqual((ONLY_R8, "primary"), (fresh.text, fresh.headers["Hotel-Read-From"]))
        self.assertEqual(ONLY_R8, someone_else.get(SEARCH).text)          # and that is what was cached

    def test_without_a_recent_change_a_cache_miss_still_reads_the_replica(self):
        from fastapi.testclient import TestClient
        from tests.test_replica import Hotel
        from tests.test_api import SEARCH
        hotel = Hotel()
        hotel.client.post("/reservations", json=MAYA)
        hotel.catch_up()
        hotel.later_ms = 5000  # the window after the booking has passed
        self.assertEqual("replica", TestClient(hotel.client.app).get(
            "/rooms/availability?checkIn=2026-11-20&checkOut=2026-11-22").headers["Hotel-Read-From"])


class ContractTests(unittest.TestCase):
    def test_the_contract_is_served_from_any_working_folder(self):
        client = new_client()
        here = os.getcwd()
        with tempfile.TemporaryDirectory() as elsewhere:
            os.chdir(elsewhere)
            try:
                answer = client.get("/openapi.yaml")
            finally:
                os.chdir(here)
        self.assertEqual(200, answer.status_code)
        self.assertIn("openapi: 3.1.0", answer.text)


if __name__ == "__main__":
    unittest.main()
